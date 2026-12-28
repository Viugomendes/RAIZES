"""The admin panel: the forms where the owner fills in the family.

Registered on the panel at /painel/ (access/admin_site.py); never exported with the site.
"""
from typing import NamedTuple

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected
from django.db.models import F, Value
from django.db.models.functions import NullIf
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from access.admin_site import site
from access.models import Member

from .datecheck import person_date_warnings, union_date_warnings
from .images import VariantError, make_clean_copy, media_fields
from .markup import LinkTargets
from .models import TEXT_SECTIONS, ChildLink, Clip, Person, Photo, Place, Recipe, Union
from .textcheck import person_problems, texts_mentioning, union_problems

# The header always says which family is loaded, so that real data is never
# typed into the invented family by mistake (or the other way round).
if settings.RAIZES_DATASET == "demo":
    site.site_header = _("Raízes · invented family (demo)")
else:
    site.site_header = _("Raízes · REAL family data")
site.site_title = "Raízes"
site.index_title = _("Family data")


def show_warnings(request, problems: list[str]) -> None:
    """Show a warning for each link in a text that points nowhere, or each
    unlikely date.

    The record is saved anyway: it is normal to mention someone who will only
    be added later, and old dates are odd. The export, however, refuses to run
    while there are broken links.
    """
    for problem in problems:
        messages.warning(request, problem)


class Mention(NamedTuple):
    """A text with a link to a person who is about to be deleted."""

    name: str
    where: str
    url: str  # where to edit it


def mentions_of(people) -> list[Mention]:
    return [
        Mention(str(record), where, reverse(f"admin:family_{record._meta.model_name}_change", args=[record.pk]))
        for record, where in texts_mentioning(people)
    ]


class LeftoverFilesMixin:
    """Tells the owner that the file of a deleted or replaced photo is still there."""

    def file_fields(self):
        return [name for model, name in media_fields() if model is self.model]

    def has_file(self, obj):
        return any(getattr(obj, name) for name in self.file_fields())

    def tell_about_files(self, request):
        messages.info(
            request,
            _(
                "The old file is no longer on the site, but it is still in the media folder "
                "and goes into the backups. To see and erase the files that nothing uses: "
                "python manage.py limpar"
            ),
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if any(form.initial.get(name) for name in form.changed_data if name in self.file_fields()):
            self.tell_about_files(request)

    def delete_model(self, request, obj):
        had_file = self.has_file(obj)
        super().delete_model(request, obj)
        if had_file:
            self.tell_about_files(request)

    def delete_queryset(self, request, queryset):
        had_file = any(self.has_file(obj) for obj in queryset)
        super().delete_queryset(request, queryset)
        if had_file:
            self.tell_about_files(request)


@admin.register(Place, site=site)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "latitude", "longitude")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Person, site=site)
class PersonAdmin(LeftoverFilesMixin, admin.ModelAdmin):
    list_display = ("full_name", "identifier", "years_display", "deceased", "confirmed")
    list_filter = ("confirmed", "deceased", "sex")
    actions = ("delete_selected",)
    search_fields = ("given_name", "surname", "nickname", "other_names", "identifier")
    autocomplete_fields = (
        "birth_place",
        "death_place",
        "resting_place",
        "lives_in",
        "lived_in",
    )
    fieldsets = (
        (
            _("Who"),
            {"fields": ("given_name", "surname", "nickname", "other_names", "sex", "identifier")},
        ),
        (
            _("Birth"),
            {"fields": ("birth_date", "birth_date_approximate", "birth_place", "hide_birth_details")},
        ),
        (
            _("Death"),
            {
                "fields": (
                    "deceased",
                    "death_date",
                    "death_date_approximate",
                    "death_place",
                    "resting_place",
                )
            },
        ),
        (_("Life"), {"fields": ("lives_in", "lived_in", "occupation", "tags")}),
        (_("Photo and interview"), {"fields": ("photo", "interview_url")}),
        (_("Reliability"), {"fields": ("confirmed", "source")}),
        (
            _("Texts of the page (all optional)"),
            {"fields": tuple(name for name, _title in TEXT_SECTIONS)},
        ),
    )

    @admin.display(description=_("name"), ordering="given_name")
    def full_name(self, person):
        return person.full_name

    @admin.display(description=_("years"))
    def years_display(self, person):
        return person.years_display

    def get_readonly_fields(self, request, obj=None):
        # The identifier can be typed when creating a person, never afterwards.
        return ("identifier",) if obj else ()

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        show_warnings(request, person_problems(obj, LinkTargets.from_database()))
        show_warnings(request, person_date_warnings(obj))

    def lookup_allowed(self, lookup, value, request):
        # Who has an account is only for the owner, also in a typed address.
        if lookup.startswith("member") and not request.user.is_superuser:
            return False
        return super().lookup_allowed(lookup, value, request)

    # Both confirmations of deleting list the texts that would keep a broken
    # link (templates/admin/family/person/). It is a warning: nothing is blocked.
    # An account does block (Member.person is protected): the page says so.

    def get_deleted_objects(self, objs, request):
        to_delete, model_count, perms_needed, protected = super().get_deleted_objects(objs, request)
        # Not Django's "no permission to delete accounts", which does not say what to do.
        perms_needed.discard(Member._meta.verbose_name)
        return to_delete, model_count, perms_needed, protected

    def render_delete_form(self, request, context):
        context["mentions"] = mentions_of([context["object"]])
        context["has_account"] = Member.objects.filter(person=context["object"]).exists()
        return super().render_delete_form(request, context)

    @admin.action(permissions=["delete"], description=delete_selected.short_description)
    def delete_selected(self, request, queryset):
        response = delete_selected(self, request, queryset)
        if response is not None:  # None: already confirmed and deleted
            response.context_data["mentions"] = mentions_of(queryset)
            response.context_data["has_account"] = Member.objects.filter(person__in=queryset).exists()
        return response


class ChildLinkInline(admin.TabularInline):
    model = ChildLink
    extra = 1
    # As on the site: without a birth date (stored as an empty text), last.
    ordering = (NullIf(F("child__birth_date"), Value("")).asc(nulls_last=True), "id")
    autocomplete_fields = ("child",)


@admin.register(Union, site=site)
class UnionAdmin(admin.ModelAdmin):
    list_display = ("__str__", "kind", "start_date", "end_date", "ended")
    list_select_related = ("partner1", "partner2")  # each row shows both names
    list_filter = ("kind", "ended")
    search_fields = (
        "partner1__given_name",
        "partner1__surname",
        "partner2__given_name",
        "partner2__surname",
    )
    autocomplete_fields = ("partner1", "partner2")
    fields = ("partner1", "partner2", "kind", "start_date", "end_date", "ended", "story")
    inlines = (ChildLinkInline,)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        show_warnings(request, union_problems(obj, LinkTargets.from_database()))

    def save_related(self, request, form, formsets, change):
        # The children are saved here, after the union itself.
        super().save_related(request, form, formsets, change)
        show_warnings(request, union_date_warnings(form.instance))


@admin.register(Photo, site=site)
class PhotoAdmin(LeftoverFilesMixin, admin.ModelAdmin):
    list_display = ("__str__", "date", "place", "has_unidentified_people")
    list_filter = ("has_unidentified_people",)
    search_fields = ("caption", "people__given_name", "people__surname")
    autocomplete_fields = ("place", "people")
    fields = ("image", "date", "place", "caption", "people", "has_unidentified_people")


@admin.register(Clip, site=site)
class ClipAdmin(LeftoverFilesMixin, admin.ModelAdmin):
    list_display = ("__str__", "date")
    search_fields = ("caption", "people__given_name", "people__surname")
    autocomplete_fields = ("people",)
    fields = ("file", "caption", "date", "people")

    def changelist_view(self, request, extra_context=None):
        if request.method == "GET" and self.has_view_or_change_permission(request):
            self.warn_about_recordings(request)
        return super().changelist_view(request, extra_context)

    def warn_about_recordings(self, request):
        """Point out the recordings from before the check at upload, or damaged on
        the disk. A copy already made is only looked up, so this is quick."""
        for clip in self.get_queryset(request):
            try:
                make_clean_copy(clip.file.name)
            except VariantError:
                messages.warning(
                    request,
                    _(
                        "The recording “%(clip)s” is not shown on the site: the file is "
                        "missing, or its hidden data (GPS, phone model) cannot be removed. "
                        "Convert it to mp3 or mp4 and upload it again."
                    )
                    % {"clip": clip},
                )


@admin.register(Recipe, site=site)
class RecipeAdmin(LeftoverFilesMixin, admin.ModelAdmin):
    list_display = ("title", "author")
    search_fields = ("title",)
    prepopulated_fields = {"slug": ("title",)}
    autocomplete_fields = ("author",)
