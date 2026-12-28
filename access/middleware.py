"""The view password: every page, photo and data file of the family needs it.

The admin panel, the password page itself, the invitations, the static files and
robots.txt are public. Logged-in staff and the export (which asks Django for each page
from inside the program) pass without a password. So does the device of a
relative: every view finds who it is in `request.member` (None for a visitor).
"""
import datetime
import threading
import uuid
from contextlib import contextmanager
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import SESSION_KEY as AUTH_SESSION_KEY
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from .models import Member, SiteSettings, ViewerDevice

# The session key holding the id of this browser's ViewerDevice.
SESSION_KEY = "raizes_device"
VIEWER_SESSION_AGE = 365 * 24 * 60 * 60
# When the panel login of this session started, in seconds.
PANEL_LOGIN_KEY = "raizes_panel_login"
# Shorter than the year of a viewer: the panel can change everything.
STAFF_SESSION_AGE = 12 * 60 * 60
TOUCH_EVERY = datetime.timedelta(seconds=60)
LANGUAGE_COOKIE_AGE = 365 * 24 * 60 * 60

# Thread-local, so an export never opens the site to requests served by other threads.
_state = threading.local()


@contextmanager
def exporting():
    """Inside this block, the requests made by this thread are not gated."""
    previous = getattr(_state, "exporting", False)
    _state.exporting = True
    try:
        yield
    finally:
        _state.exporting = previous


def is_exporting() -> bool:
    """True when this thread is rendering the pages of a static export."""
    return getattr(_state, "exporting", False)


def _public_prefixes() -> tuple[str, ...]:
    return (
        reverse("access:enter"),
        reverse("access:leave"),
        "/convite/",
        reverse("admin:index"),
        settings.STATIC_URL,
        "/robots.txt",
        "/favicon.ico",
    )


def current_device(request, site: SiteSettings | None = None) -> ViewerDevice | None:
    """The device of this session, if it is still allowed in."""
    device_id = request.session.get(SESSION_KEY)
    if device_id is None:
        return None
    devices = ViewerDevice.objects.select_related("member__person")
    device = devices.filter(pk=device_id).first() if is_device_id(device_id) else None
    if device is not None and device.is_valid(site or SiteSettings.get()):
        return device
    # A suspended account can be reactivated: its device is not forgotten.
    if device is None or device.member is None or device.member.is_active:
        request.session.pop(SESSION_KEY, None)
    return None


@contextmanager
def keeping_member_device(request):
    """A panel login that starts or ends inside this block does not touch the
    stay of a relative's device: it keeps its place in the session and its year.
    """
    device = current_device(request)
    yield
    session = request.session
    # The year must never reach a login that PANEL_LOGIN_KEY does not limit
    # (one from before that key existed).
    limited = AUTH_SESSION_KEY not in session or PANEL_LOGIN_KEY in session
    if device is not None and device.member is not None and limited:
        session[SESSION_KEY] = str(device.pk)
        session.set_expiry(VIEWER_SESSION_AGE)


def staff_member(user) -> Member | None:
    """The relative a logged-in panel user is, unless that account is suspended."""
    member = getattr(user, "member", None)
    return member if member is not None and member.is_active else None


def is_device_id(value) -> bool:
    """A malformed value in the session counts as no device, never an error."""
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


def enter_url(next_path: str) -> str:
    return f"{reverse('access:enter')}?{urlencode({'next': next_path})}"


def site_closed(request):
    """No view password yet: send to the panel with a notice."""
    messages.warning(
        request, _("The family site is closed until a view password is set in the panel.")
    )
    return private(redirect(reverse("admin:index")))


class ViewPasswordMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.member = None
        if is_exporting():
            return self.get_response(request)
        # Before anything reads request.user, which is only loaded when asked for.
        login = request.session.get(PANEL_LOGIN_KEY)
        if login is not None and timezone.now().timestamp() - login >= STAFF_SESSION_AGE:
            with keeping_member_device(request):
                request.session.flush()
        user = request.user
        is_staff = user.is_active and user.is_staff
        device = None if is_staff else current_device(request)
        if is_staff:
            request.member = staff_member(user)
        elif device is not None:
            request.member = device.member
        if not settings.RAIZES_VIEW_GATE:
            return self.get_response(request)
        if request.path_info.startswith(_public_prefixes()):
            response = self.get_response(request)
            # A page not found has the header of the site, with "My page" of the
            # relative. 200 and 304 (a file that did not change) keep their own cache.
            return response if response.status_code in (200, 304) else private(response)
        if is_staff:
            return private(self.get_response(request))
        # Relatives do not depend on the family password.
        if request.member is None and not SiteSettings.get().has_view_password:
            return site_closed(request)
        if device is None:
            return private(redirect(enter_url(request.get_full_path())))
        now = timezone.now()
        if now - device.last_seen > TOUCH_EVERY:
            ViewerDevice.objects.filter(pk=device.pk).update(last_seen=now)
        return private(self.get_response(request))


def private(response):
    """What passed the gate, and the gate's own answers (its redirects, /entrar/):
    no cache on the way (tunnel, proxy) may keep a copy.

    The same value as the Cloudflare function (functions/_middleware.js).
    """
    response.headers["Cache-Control"] = "private, no-store"
    return response


class LanguageCookieMiddleware:
    """Remember the language of the last page seen, so "/" opens in it."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        language = translation.get_language_from_path(request.path_info)
        if (
            language
            and response.status_code == 200
            and request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME) != language
        ):
            set_language_cookie(response, language)
        return response


def set_language_cookie(response, language: str) -> None:
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        language,
        max_age=LANGUAGE_COOKIE_AGE,
        samesite="Lax",
        secure=settings.LANGUAGE_COOKIE_SECURE,
    )
