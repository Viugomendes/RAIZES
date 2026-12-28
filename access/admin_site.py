"""The admin panel at /painel/: entered with e-mail and password.

Logins have their own attempt limit ("admin-login" in access/ratelimit.py,
separate from the view password): more than 10 from one address in 15 minutes
and the form refuses, even the right password, until the time is over. A good
login does not reset the count, so no other account can reset it for a guesser.

A login lasts 12 hours (access/middleware.py ends it). On the device of a
relative only the login ends, then or by logging out: the device stays theirs.

The password reset sends at most 10 e-mails per address of the sender and one
per e-mail address every 15 minutes.
"""
import hashlib
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import views as auth_views
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.forms import (
    AdminPasswordChangeForm,
    AdminUserCreationForm,
    PasswordResetForm,
    SetUnusablePasswordMixin,
    UserChangeForm,
)
from django.contrib.auth.models import Group, User
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.http import HttpResponseRedirect
from django.utils import timezone
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop, ngettext_lazy

from . import ratelimit
from .backends import is_suspended
from .middleware import PANEL_LOGIN_KEY, STAFF_SESSION_AGE, keeping_member_device

# Django's own texts said in another way in locale/, which wins over Django's catalogs.
DJANGO_TEXTS = (
    # Missing in Django's Spanish (the panel would mix in the other language) or in both.
    gettext_noop("- Select an option -"),
    gettext_noop("Run"),
    gettext_noop("The %(name)s “%(obj)s” was deleted successfully."),
    gettext_noop("Search %(name)s"),
    gettext_noop("Pagination %(name)s"),
    gettext_noop("Pagination %(name)s entries"),
    gettext_noop(
        "Are you sure you want to delete the %(object_name)s “%(escaped_object)s”? All of the "
        "following related items will be deleted:"
    ),
    gettext_noop(
        "Deleting the %(object_name)s “%(escaped_object)s” would require deleting the following "
        "protected related objects:"
    ),
    gettext_noop("Yes, I’m sure"),
    # Django's say "usted" in Spanish, and give every name the same gender.
    gettext_noop("Select %s to change"),
    gettext_noop("The {name} “{obj}” was added successfully."),
    gettext_noop("You may edit it again below."),
    gettext_noop("The {name} “{obj}” was added successfully. You may add another {name} below."),
    gettext_noop("The {name} “{obj}” was changed successfully."),
    gettext_noop("The {name} “{obj}” was changed successfully. You may edit it again below."),
    gettext_noop("The {name} “{obj}” was changed successfully. You may add another {name} below."),
    # The pages of a forgotten password: in Spanish Django mixes "tú" and "usted".
    gettext_noop(
        "Forgotten your password? Enter your email address below, and we’ll email "
        "instructions for setting a new one."
    ),
    gettext_noop("Email address:"),
    gettext_noop("Reset my password"),
    gettext_noop("Enter a valid email address."),
    gettext_noop(
        "We’ve emailed you instructions for setting your password, if an account exists with "
        "the email you entered. You should receive them shortly."
    ),
    gettext_noop(
        "If you don’t receive an email, please make sure you’ve entered the address you "
        "registered with, and check your spam folder."
    ),
    gettext_noop("Enter new password"),
    gettext_noop(
        "Please enter your new password twice so we can verify you typed it in correctly."
    ),
    gettext_noop("Confirm password:"),
    gettext_noop(
        "The password reset link was invalid, possibly because it has already been used.  "
        "Please request a new password reset."
    ),
    gettext_noop("Your password has been set.  You may go ahead and log in now."),
    # The pages to change a password.
    gettext_noop(
        "Please enter your old password, for security’s sake, and then enter your new "
        "password twice so we can verify you typed it in correctly."
    ),
    gettext_noop("Your old password was entered incorrectly. Please enter it again."),
    gettext_noop("Your password was changed."),
    gettext_noop("Enter a new password for the user <strong>%(username)s</strong>."),
    gettext_noop("Enter the same password as before, for verification."),
    gettext_noop("Your password can’t be a commonly used password."),
    ngettext_lazy(
        "Your password must contain at least %(min_length)d character.",
        "Your password must contain at least %(min_length)d characters.",
        "min_length",
    ),
    ngettext_lazy("Please correct the error below.", "Please correct the errors below.", "counter"),
)

SCOPE = "admin-login"
RESET_SCOPE = "password-reset"


class EmailLoginForm(AdminAuthenticationForm):
    username = forms.CharField(
        label=_("E-mail"),
        max_length=254,
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )
    error_messages = {
        **AdminAuthenticationForm.error_messages,
        "invalid_login": _("Wrong e-mail or password. Check them and try again."),
        "blocked": _("Too many wrong attempts. Wait 15 minutes and try again."),
    }

    def clean(self):
        # Counted before the check, so parallel guesses cannot slip past the limit.
        if ratelimit.attempt(SCOPE, ratelimit.client_ip(self.request)):
            raise ValidationError(self.error_messages["blocked"], code="blocked")
        return super().clean()


class RaizesAdminSite(admin.AdminSite):
    login_form = EmailLoginForm
    login_template = "access/admin_login.html"

    def login(self, request, extra_context=None):
        with keeping_member_device(request):
            response = super().login(request, extra_context)
            if request.method != "POST":
                return response
            logged_in = response.status_code == 302 and request.user.is_authenticated
            if logged_in:
                request.session[PANEL_LOGIN_KEY] = timezone.now().timestamp()
                # The session may come from the view password, which lasts a year.
                request.session.set_expiry(STAFF_SESSION_AGE)
        if not logged_in:
            form = getattr(response, "context_data", {}).get("form")
            if form is not None and form.has_error(NON_FIELD_ERRORS, "blocked"):
                response.status_code = 429
        return response

    def logout(self, request, extra_context=None):
        with keeping_member_device(request):
            return super().logout(request, extra_context)


site = RaizesAdminSite(name="admin")


class PanelPasswordResetForm(PasswordResetForm):
    """Only accounts that can use the panel get the e-mail."""

    def get_users(self, email):
        return (
            user
            for user in super().get_users(email)
            if user.is_staff and not is_suspended(user)
        )


class PasswordResetView(auth_views.PasswordResetView):
    """Django's reset; over a limit it shows the same "sent" page and sends nothing."""

    form_class = PanelPasswordResetForm
    # Our own e-mail: no "your username" line (the account logs in by e-mail).
    email_template_name = "access/password_reset_email.html"
    subject_template_name = "access/password_reset_subject.txt"

    def form_valid(self, form):
        email = form.cleaned_data["email"].strip().lower()
        address_key = "reset-sent:" + hashlib.sha256(email.encode()).hexdigest()
        if ratelimit.attempt(
            RESET_SCOPE, ratelimit.client_ip(self.request)
        ) or not ratelimit.first_time(address_key):
            return HttpResponseRedirect(self.get_success_url())
        if not settings.RAIZES_PUBLIC_URL:
            return super().form_valid(form)
        # Behind a tunnel the request is plain http to localhost: the link must
        # point at the address the family opens.
        public = urlsplit(settings.RAIZES_PUBLIC_URL)
        form.save(
            domain_override=public.netloc,
            use_https=public.scheme == "https",
            token_generator=self.token_generator,
            from_email=self.from_email,
            email_template_name=self.email_template_name,
            subject_template_name=self.subject_template_name,
            request=self.request,
            html_email_template_name=self.html_email_template_name,
            extra_email_context=self.extra_email_context,
        )
        return HttpResponseRedirect(self.get_success_url())


class UniqueEmailMixin:
    """Every account needs its own e-mail: it is what logs in to the panel."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        others = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if others.exists():
            raise ValidationError(_("Another account already uses this e-mail."), code="unique")
        return email


class AccountCreationForm(UniqueEmailMixin, AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        fields = ("username", "email")


class AccountChangeForm(UniqueEmailMixin, UserChangeForm):
    pass


class AccountPasswordForm(AdminPasswordChangeForm):
    # Django joins this text when it starts, and its last sentence is only in English.
    usable_password_help_text = format_lazy(
        '{}<ul id="id_unusable_warning" class="messagelist"><li class="warning">{}</li></ul>',
        SetUnusablePasswordMixin.usable_password_help_text,
        _("If disabled, the current password for this user will be lost."),
    )


class AccountAdmin(UserAdmin):
    add_form = AccountCreationForm
    form = AccountChangeForm
    change_password_form = AccountPasswordForm
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "email", "usable_password", "password1", "password2"),
            },
        ),
    )


# Accounts and roles: only the owner (a superuser) has these permissions.
site.register(User, AccountAdmin)
site.register(Group, GroupAdmin)
