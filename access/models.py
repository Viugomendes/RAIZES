"""Site settings (one row), the devices that unlocked the family view, and the
accounts of relatives."""
import datetime
import uuid

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models, transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

ONLINE_WINDOW = datetime.timedelta(minutes=5)
# Counted here, on the server: the browser's cookie is not trusted for it.
MEMBER_DEVICE_AGE = datetime.timedelta(days=365)


class SiteSettings(models.Model):
    """Settings the owner edits in the panel. There is only ever one row (pk=1)."""

    family_name = models.CharField(_("family name"), max_length=120, blank=True)
    central_person = models.ForeignKey(
        "family.Person",
        verbose_name=_("central person"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # Only the hash is stored, never the password itself.
    view_password_hash = models.CharField(_("view password (hash)"), max_length=200, blank=True)
    # Raised on every password change: visitors' devices with an older number are
    # locked out (not the devices of relatives, see ViewerDevice.is_valid_for).
    password_version = models.PositiveIntegerField(_("password number"), default=1)

    class Meta:
        verbose_name = _("site settings")
        verbose_name_plural = _("site settings")

    def __str__(self) -> str:
        return str(self.family_name or self._meta.verbose_name)

    @classmethod
    def get(cls) -> "SiteSettings":
        # Read on every request (view password, header): one query with the person.
        settings_row, _created = cls.objects.select_related("central_person").get_or_create(pk=1)
        return settings_row

    def set_view_password(self, raw: str) -> None:
        if not raw or not raw.strip():
            raise ValueError("The view password cannot be empty.")
        if self.pk is None:
            self.save()
        # In the database, so a stale instance loses no bump and overwrites no other field.
        type(self).objects.filter(pk=self.pk).update(
            view_password_hash=make_password(raw), password_version=F("password_version") + 1
        )
        self.refresh_from_db(fields=["view_password_hash", "password_version"])

    def check_view_password(self, raw: str) -> bool:
        return bool(self.view_password_hash) and check_password(raw, self.view_password_hash)

    @property
    def has_view_password(self) -> bool:
        return bool(self.view_password_hash)


class ViewerDevice(models.Model):
    """A browser that typed the family password, or that belongs to a relative."""

    id = models.UUIDField(_("device code"), primary_key=True, default=uuid.uuid4, editable=False)
    member = models.ForeignKey(
        "Member",
        verbose_name=_("account"),
        null=True,
        blank=True,
        # Never SET_NULL: it would turn the device into a visitor's.
        on_delete=models.CASCADE,
        related_name="devices",
    )
    name = models.CharField(_("name"), max_length=80, blank=True)
    browser = models.CharField(_("browser"), max_length=80, blank=True)
    # Only the start of the address, to respect privacy.
    ip_prefix = models.CharField(_("Network (start of the IP)"), max_length=40, blank=True)
    password_version = models.PositiveIntegerField(_("password number"))
    created_at = models.DateTimeField(_("Entered"), auto_now_add=True)
    last_seen = models.DateTimeField(_("Last visit"), default=timezone.now)
    revoked = models.BooleanField(_("revoked"), default=False)

    class Meta:
        verbose_name = _("viewer device")
        verbose_name_plural = _("viewer devices")
        ordering = ["-last_seen"]

    def __str__(self) -> str:
        return " · ".join(filter(None, [self.name, self.browser])) or str(self._meta.verbose_name)

    @property
    def is_online(self) -> bool:
        return timezone.now() - self.last_seen <= ONLINE_WINDOW

    def is_valid_for(self, password_version: int) -> bool:
        """The one rule: not revoked, and typed with the current password.

        A relative's device depends on the account and on its age instead,
        whatever the family password is.
        """
        if self.revoked:
            return False
        if self.member is None:
            return self.password_version == password_version
        return self.member.is_active and timezone.now() - self.created_at < MEMBER_DEVICE_AGE

    def is_valid(self, site: SiteSettings) -> bool:
        return self.is_valid_for(site.password_version)


class Member(models.Model):
    """The account of a relative: one for one person of the tree."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        SUSPENDED = "suspended", _("Suspended")

    person = models.OneToOneField(
        "family.Person",
        verbose_name=_("person"),
        # Deleting the person must not silently close their account.
        on_delete=models.PROTECT,
        related_name="member",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name=_("panel user"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="member",
    )
    status = models.CharField(
        _("status"), max_length=10, choices=Status.choices, default=Status.ACTIVE
    )
    created_at = models.DateTimeField(_("created on"), auto_now_add=True)

    class Meta:
        verbose_name = _("account")
        verbose_name_plural = _("accounts")

    def __str__(self) -> str:
        return self.person.full_name

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.ACTIVE

    def suspend(self) -> None:
        from .invitations import cancel_unused  # it imports this module

        with transaction.atomic():
            self._set_status(self.Status.SUSPENDED)
            cancel_unused(self)

    def reactivate(self) -> None:
        self._set_status(self.Status.ACTIVE)

    def _set_status(self, status: str) -> None:
        self.status = status
        self.save(update_fields=["status"])


class Invitation(models.Model):
    """A personal link that connects one device of a relative (access/invitations.py)."""

    member = models.ForeignKey(
        Member, verbose_name=_("account"), on_delete=models.CASCADE, related_name="invitations"
    )
    # Never the token itself: whoever reads the database cannot use it.
    token_hash = models.CharField(_("token (hash)"), max_length=64, unique=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("invited by"),
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(_("created on"), auto_now_add=True)
    expires_at = models.DateTimeField(_("valid until"))
    used_at = models.DateTimeField(_("used on"), null=True)
    cancelled_at = models.DateTimeField(_("cancelled on"), null=True)
    device = models.ForeignKey(
        ViewerDevice,
        verbose_name=_("device"),
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = _("invitation")
        verbose_name_plural = _("invitations")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return str(self.member)
