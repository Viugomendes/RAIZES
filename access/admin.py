"""Panel pages: site settings (one row), connected devices, accounts and invitations."""
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import capfirst, format_lazy
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from family.models import Person

from . import invitations
from .admin_site import site
from .backends import is_suspended
from .forms import MemberForm, SiteSettingsForm
from .models import Invitation, Member, SiteSettings, ViewerDevice


@admin.register(SiteSettings, site=site)
class SiteSettingsAdmin(admin.ModelAdmin):
    form = SiteSettingsForm
    autocomplete_fields = ("central_person",)
    fieldsets = (
        (None, {"fields": ("family_name", "central_person")}),
        (
            _("Family password"),
            {
                "fields": ("new_view_password", "repeat_view_password"),
                "description": format_lazy(
                    "{} {}",
                    _(
                        "Saving a new password disconnects the devices that entered with the family password. "
                        "Relatives with an account stay connected until their account is suspended "
                        "or their device is disconnected. "
                        "The site language is chosen in the installer (the .env file) and is not changed here."
                    ),
                    _(
                        "The site published on Cloudflare Pages has its own password: changing it "
                        "here only affects the site served by this program. To change that one, run "
                        "npx wrangler pages secret put SITE_PASSWORD, then publish the site again "
                        "(see manual/cloudflare-pages.md). Its devices are not listed here."
                    ),
                ),
            },
        ),
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not (self.has_view_permission(request) or self.has_change_permission(request)):
            raise PermissionDenied
        # One row only: the list is the edit page.
        row = SiteSettings.get()
        return HttpResponseRedirect(reverse("admin:access_sitesettings_change", args=[row.pk]))

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        new = form.cleaned_data.get("new_view_password")
        if new:
            obj.set_view_password(new)
            messages.success(
                request,
                _(
                    "The new password was saved. The devices that entered with the family password "
                    "were disconnected. Relatives with an account stay connected until their account "
                    "is suspended or their device is disconnected."
                ),
            )


class OnlineFilter(admin.SimpleListFilter):
    title = _("online now")
    parameter_name = "online"

    def lookups(self, request, model_admin):
        return [("yes", _("Online now"))]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            from .models import ONLINE_WINDOW

            return queryset.filter(last_seen__gte=timezone.now() - ONLINE_WINDOW)
        return queryset


@admin.register(ViewerDevice, site=site)
class ViewerDeviceAdmin(admin.ModelAdmin):
    list_display = ("status", "member", "name", "browser", "ip_prefix", "entered", "last_visit")
    list_display_links = ("name",)
    list_select_related = ("member__person",)
    list_filter = (OnlineFilter,)
    actions = ["disconnect"]
    ordering = ("-last_seen",)
    list_per_page = 50

    def get_queryset(self, request):
        # The current password number comes in the same query, not one per row.
        current = SiteSettings.objects.filter(pk=1).values("password_version")[:1]
        return super().get_queryset(request).annotate(current_version=Subquery(current))

    def changelist_view(self, request, extra_context=None):
        # Not Django's "Select ... to view": the page is the list of devices.
        title = capfirst(ViewerDevice._meta.verbose_name_plural)
        return super().changelist_view(request, {"title": title, **(extra_context or {})})

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_disconnect_permission(self, request):
        return request.user.has_perm("access.change_viewerdevice")

    @admin.display(description=_("Status"))
    def status(self, obj):
        if not obj.is_valid_for(obj.current_version):
            return format_html('<span class="raizes-status raizes-off">{}</span>', _("Disconnected"))
        if obj.is_online:
            return format_html('<span class="raizes-status raizes-on">{}</span>', _("Online"))
        return format_html('<span class="raizes-status">{}</span>', _("Offline"))

    @admin.display(description=_("Entered"), ordering="created_at")
    def entered(self, obj):
        return timezone.localtime(obj.created_at).strftime("%d/%m/%Y %H:%M")

    @admin.display(description=_("Last visit"), ordering="last_seen")
    def last_visit(self, obj):
        return timezone.localtime(obj.last_seen).strftime("%d/%m/%Y %H:%M")

    @admin.action(description=_("Disconnect the selected devices"), permissions=["disconnect"])
    def disconnect(self, request, queryset):
        count = queryset.update(revoked=True)
        self.message_user(request, _("Devices disconnected: %(count)d.") % {"count": count}, messages.SUCCESS)


class OwnerOnlyMixin:
    """For pages only the owner opens, even if a permission is given by hand."""

    def _is_owner(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    has_module_permission = _is_owner
    has_view_permission = _is_owner
    has_add_permission = _is_owner
    has_change_permission = _is_owner
    has_delete_permission = _is_owner


@admin.register(Member, site=site)
class MemberAdmin(OwnerOnlyMixin, admin.ModelAdmin):
    form = MemberForm
    list_display = ("person", "status", "created_at")
    list_select_related = ("person",)
    autocomplete_fields = ("person",)
    actions = ["suspend", "reactivate"]
    # Alphabetical. Not by the name: the database puts "Álvaro" after "Zélia".
    ordering = ("person__identifier",)

    def get_urls(self):
        invite = path(
            "<str:identifier>/invite/",
            self.admin_site.admin_view(self.invite),
            name="access_member_invite",
        )
        return [invite, *super().get_urls()]

    def invite(self, request, identifier):
        """Create an invitation (and the account, the first time) and show its link.

        Only in this answer: the link is not stored, logged or sent to another page.
        """
        if not self._is_owner(request):
            raise PermissionDenied
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        person = get_object_or_404(Person, identifier=identifier)
        back = HttpResponseRedirect(reverse("admin:family_person_change", args=[person.pk]))
        if person.is_deceased:
            self.message_user(
                request, _("This person has died: they cannot be invited."), messages.ERROR
            )
            return back
        member, _created = Member.objects.get_or_create(person=person)
        try:
            invitation, token = invitations.create(member, request.user)
        except ValueError:
            self.message_user(
                request,
                _("This account is suspended. Reactivate the account before inviting."),
                messages.ERROR,
            )
            return back
        # With no public address, the one this panel is open at: at home, the one
        # `servir --rede` shows.
        url = invitations.link(token, f"{request.scheme}://{request.get_host()}")
        messages_to_send = []
        # The panel's language first; the owner picks the one the relative reads.
        for code, name in sorted(settings.LANGUAGES, key=lambda item: item[0] != get_language()):
            text = invitations.message(member, url, code)
            messages_to_send.append(
                {
                    "code": code,
                    "name": name,
                    "text": text,
                    # No phone number: WhatsApp asks whom to send it to.
                    "whatsapp": f"https://wa.me/?text={quote(text, safe='')}",
                }
            )
        context = {
            **self.admin_site.each_context(request),
            "title": _("Invitation for %(name)s") % {"name": person.full_name},
            "person": person,
            "invitation": invitation,
            "link": url,
            "qr": invitations.qr_svg(url),
            "messages_to_send": messages_to_send,
            "reach": invitations.reach(),
            "this_computer_only": urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1"),
        }
        return render(request, "admin/access/member/invitation.html", context)

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None:
            fieldsets[0][1]["description"] = _(
                "To suspend or reactivate this account, go back to the list of accounts, tick it, "
                "choose the action and press “Run”."
            )
        return fieldsets

    def get_readonly_fields(self, request, obj=None):
        # Only the actions change the status: they say what suspending leaves open.
        if obj is None:
            return ("status",)
        # An account never changes hands: delete it and create another.
        if obj.is_active:
            return ("status", "person")
        # Without its user, a suspended account would give the panel back.
        return ("status", "person", "user")

    def get_actions(self, request):
        # Accounts are deleted one at a time, never in bulk by mistake.
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions

    def get_deleted_objects(self, objs, request):
        # An account takes its devices and invitations with it, although their
        # own pages let nobody delete them.
        to_delete, model_count, perms_needed, protected = super().get_deleted_objects(objs, request)
        for model in (ViewerDevice, Invitation):
            perms_needed.discard(model._meta.verbose_name)
        return to_delete, model_count, perms_needed, protected

    def delete_model(self, request, obj):
        # The suspension goes with the account: what it closed must stay closed.
        closed = obj.user if obj.user is not None and is_suspended(obj.user) else None
        with transaction.atomic():
            if closed is not None:
                closed.is_active = False
                closed.save(update_fields=["is_active"])
            super().delete_model(request, obj)
        if closed is not None:
            self.message_user(
                request, _("The panel login of this person was closed too."), messages.WARNING
            )

    def delete_queryset(self, request, queryset):
        for member in queryset:
            self.delete_model(request, member)

    @admin.action(description=_("Suspend the selected accounts"))
    def suspend(self, request, queryset):
        for member in queryset:
            member.suspend()
        self.message_user(
            request, _("Accounts suspended: %(count)d.") % {"count": len(queryset)}, messages.SUCCESS
        )
        self.message_user(
            request,
            _(
                "Whoever is suspended can still see the site with the family password. "
                "Change the password if they should not."
            ),
            messages.WARNING,
        )

    @admin.action(description=_("Reactivate the selected accounts"))
    def reactivate(self, request, queryset):
        for member in queryset:
            member.reactivate()
        self.message_user(
            request, _("Accounts reactivated: %(count)d.") % {"count": len(queryset)}, messages.SUCCESS
        )


@admin.register(Invitation, site=site)
class InvitationAdmin(OwnerOnlyMixin, admin.ModelAdmin):
    """Only to look: inviting is a button on the page of each person."""

    list_display = (
        "member", "status", "created_at", "created_by", "expires_at", "used_at", "used_device",
        "cancelled_at",
    )
    list_display_links = None
    list_select_related = ("member__person", "created_by", "device")
    list_per_page = 50

    def changelist_view(self, request, extra_context=None):
        # Not Django's "Select ... to view": nothing here is selected.
        title = capfirst(Invitation._meta.verbose_name_plural)
        return super().changelist_view(request, {"title": title, **(extra_context or {})})

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=_("Status"))
    def status(self, obj):
        if obj.used_at:
            mark, text = "", _("Used")
        elif obj.cancelled_at:
            mark, text = "raizes-off", _("Cancelled")
        elif obj.expires_at <= timezone.now():
            mark, text = "raizes-off", _("Expired")
        else:
            mark, text = "raizes-on", _("Valid")
        return format_html('<span class="raizes-status {}">{}</span>', mark, text)

    @admin.display(description=_("device"))
    def used_device(self, obj):
        device = obj.device
        return " · ".join(filter(None, [device.browser, device.ip_prefix])) if device else None
