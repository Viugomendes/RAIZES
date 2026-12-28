"""Personal invitations: a link that makes one phone the phone of a relative.

Only the hash of the token is stored, so the link can be shown a single time.
"""
import datetime
import hashlib
import secrets

import segno
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext as _

from .devices import connect
from .middleware import SESSION_KEY, is_device_id
from .models import Invitation, Member, ViewerDevice

LIFE = datetime.timedelta(days=7)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _usable():
    return Invitation.objects.filter(
        used_at=None,
        cancelled_at=None,
        expires_at__gt=timezone.now(),
        member__status=Member.Status.ACTIVE,
    )


def create(member: Member, created_by) -> tuple[Invitation, str]:
    """A new invitation and its token; the member's unused ones stop working."""
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        # Writing first makes SQLite run two of these one after the other.
        cancel_unused(member)
        if not Member.objects.filter(pk=member.pk, status=Member.Status.ACTIVE).exists():
            raise ValueError("A suspended account cannot be invited.")
        invitation = Invitation.objects.create(
            member=member,
            token_hash=_hash(token),
            created_by=created_by,
            expires_at=timezone.now() + LIFE,
        )
    return invitation, token


def find(token: str) -> Invitation | None:
    """The invitation of this token, only if it can still be used."""
    return _usable().select_related("member__person").filter(token_hash=_hash(token)).first()


def was_used_by(token: str, device: ViewerDevice) -> bool:
    return Invitation.objects.filter(token_hash=_hash(token), device=device).exists()


def spend(invitation: Invitation) -> bool:
    """Mark it as used. One single UPDATE: of two taps at once, only one gets True."""
    return _usable().filter(pk=invitation.pk).update(used_at=timezone.now()) == 1


def accept(request, invitation: Invitation) -> bool:
    """Spend the invitation and make this browser the member's: both, or neither."""
    session = request.session
    session_key, old_device = session.session_key, session.get(SESSION_KEY)
    try:
        with transaction.atomic():
            if not spend(invitation):
                return False
            device = connect(request, member=invitation.member)
            Invitation.objects.filter(pk=invitation.pk).update(device=device)
            if is_device_id(old_device):
                ViewerDevice.objects.filter(pk=old_device).update(revoked=True)
            # Now, not when the answer leaves: a failure must undo the rest too.
            request.session.save()
    except Exception:
        # The database has the old session again: the request must not keep the new one.
        request.session = type(session)(session_key)
        raise
    return True


def cancel_unused(member: Member) -> int:
    return member.invitations.filter(used_at=None, cancelled_at=None).update(
        cancelled_at=timezone.now()
    )


def link(token: str, base: str = "") -> str:
    """The address of the invitation: the public one, or else `base` (scheme and host)."""
    base = settings.RAIZES_PUBLIC_URL or base or "http://localhost:8000"
    return base + reverse("access:invite", args=[token])


def reach() -> str:
    """Where the links work: "public", "home" (no public address) or "insecure" (http)."""
    if settings.RAIZES_PUBLIC_HTTPS:
        return "public"
    return "insecure" if settings.RAIZES_PUBLIC_URL else "home"


def qr_svg(url: str) -> SafeString:
    """The QR code of the address, as inline SVG: black on white, in any theme."""
    # make_qr: never a "micro" code, which phone cameras do not read.
    # No size of its own (the style sheet gives it); 4 white modules around.
    return mark_safe(
        segno.make_qr(url).svg_inline(border=4, dark="#000", light="#fff", omitsize=True)
    )


def message(member: Member, url: str, language: str) -> str:
    """What the owner sends with the link, in the language of the relative."""
    with translation.override(language):
        return _(
            "Hi, %(name)s! This is your invitation to our family site. "
            "Open this link on your phone and tap the button:\n"
            "%(url)s\n"
            "It works only once, for %(days)d days. It is only for you: please do not forward it."
        ) % {"name": member.person.given_name, "url": f"{url}?lang={language}", "days": LIFE.days}
