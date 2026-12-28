"""Personal invitations: a link that makes one phone the phone of a relative.

Only the hash of the token is stored, so the link can be shown a single time.
"""
import datetime
import hashlib
import secrets

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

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


def link(token: str) -> str:
    base = settings.RAIZES_PUBLIC_URL or "http://localhost:8000"
    return base + reverse("access:invite", args=[token])
