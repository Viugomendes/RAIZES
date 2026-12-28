"""Connecting a device, and describing it without storing sensitive details."""
from django.contrib.auth import SESSION_KEY as AUTH_SESSION_KEY
from django.middleware.csrf import rotate_token

from . import ratelimit
from .middleware import SESSION_KEY, VIEWER_SESSION_AGE
from .models import SiteSettings, ViewerDevice

# Order matters: Edge and Samsung also say "Chrome", Chrome also says "Safari".
BROWSERS = (("Edg", "Edge"), ("SamsungBrowser", "Samsung"), ("Firefox", "Firefox"),
            ("Chrome", "Chrome"), ("Safari", "Safari"))
SYSTEMS = (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
           ("Windows", "Windows"), ("Mac", "Mac"), ("Linux", "Linux"))


def describe_browser(user_agent: str) -> str:
    """Short text such as "Chrome · Android"; "?" when nothing is recognised."""
    browser = next((name for key, name in BROWSERS if key in user_agent), None)
    system = next((name for key, name in SYSTEMS if key in user_agent), None)
    parts = [part for part in (browser, system) if part]
    return " · ".join(parts) or "?"


def ip_prefix(ip: str) -> str:
    """Hide the end of the address: 192.168.1.37 -> 192.168.1.x."""
    if ":" in ip:
        return ":".join(ip.split(":")[:2]) + ":…"
    if ip.count(".") == 3:
        return ip.rsplit(".", 1)[0] + ".x"
    return ""


def connect(request, *, member=None, name="", site=None) -> ViewerDevice:
    """Let this browser in for a year, as a relative or as a visitor.

    Whoever checked the family password passes the `site` it was checked
    against: a password changed meanwhile must not let the old one in.
    """
    site = site or SiteSettings.get()
    device = ViewerDevice.objects.create(
        member=member,
        name=name,
        browser=describe_browser(request.META.get("HTTP_USER_AGENT", ""))[:80],
        ip_prefix=ip_prefix(ratelimit.client_ip(request)),
        password_version=site.password_version,
    )
    is_staff = request.user.is_active and request.user.is_staff
    if not is_staff and AUTH_SESSION_KEY in request.session:
        # A panel login that is refused now (suspended account, no longer
        # staff) must not come back later with the year of a viewer.
        request.session.flush()
    # A new session key, so a key known before connecting is useless.
    request.session.cycle_key()
    rotate_token(request)
    request.session[SESSION_KEY] = str(device.pk)
    # A viewer stays in for a year; a staff session keeps its own, shorter life.
    if not is_staff:
        request.session.set_expiry(VIEWER_SESSION_AGE)
    return device
