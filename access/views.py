"""The password page (/entrar/), leaving (/sair/), invitations (/convite/) and robots.txt."""
import re
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.http import require_http_methods, require_POST

from . import invitations, ratelimit
from .devices import connect
from .middleware import (
    SESSION_KEY,
    current_device,
    is_device_id,
    private,
    set_language_cookie,
    site_closed,
)
from .models import SiteSettings, ViewerDevice

# One "/" and then visible ASCII; never "//" or "/\" (another site for the browser).
_SAFE_NEXT = re.compile(r"/(?![/\\])[\x21-\x7e]*")
NAME_MAX = 80
SCOPE = "enter"
INVITE_SCOPE = "invite"


def safe_next(value: str) -> str:
    return value if _SAFE_NEXT.fullmatch(value or "") else "/"


def _choose_language(request) -> str | None:
    """Use the language of `?lang=` for this answer; None without a known one."""
    chosen = request.GET.get("lang")
    if chosen not in dict(settings.LANGUAGES):
        return None
    translation.activate(chosen)
    request.LANGUAGE_CODE = chosen
    return chosen


def _languages(path="", **query) -> list[dict]:
    """The choice of language of a page (access/_languages.html); no path: the same page."""
    current = translation.get_language()
    return [
        {
            "code": code,
            "name": name,
            "url": f"{path}?{urlencode({'lang': code, **query})}",
            "is_current": code == current,
        }
        for code, name in settings.LANGUAGES
    ]


def enter(request):
    site = SiteSettings.get()
    next_url = safe_next(request.POST.get("next") or request.GET.get("next", ""))
    device = current_device(request, site)
    # A relative's device stays theirs: the password would make it a visitor's.
    if (
        device is not None
        and device.member is not None
        and (request.method == "POST" or not site.has_view_password)
    ):
        return private(redirect(next_url))
    if not site.has_view_password:
        return site_closed(request)

    chosen = _choose_language(request)
    name = request.POST.get("name", "").strip()[:NAME_MAX]
    error = ""
    status = 200

    if request.method == "POST":
        ip = ratelimit.client_ip(request)
        # Counted before the check, so parallel guesses cannot slip past the limit.
        if ratelimit.attempt(SCOPE, ip):
            error = _("Too many wrong attempts. Wait 15 minutes and try again.")
            status = 429
        elif site.check_view_password(request.POST.get("password", "")):
            ratelimit.clear(SCOPE, ip)
            connect(request, name=name, site=site)
            return private(redirect(next_url))
        else:
            error = _("Wrong password. Check it and try again.")

    response = render(
        request,
        "access/enter.html",
        {
            "next": next_url,
            "name": name,
            "error": error,
            "enter_languages": _languages(reverse("access:enter"), next=next_url),
            "already_in": device is not None,
        },
        status=status,
    )
    if chosen:
        set_language_cookie(response, chosen)
    return private(response)


@require_POST
def leave(request):
    # What comes next speaks the language of the page the visitor left.
    language = request.POST.get("lang")
    if language not in dict(settings.LANGUAGES):
        language = translation.get_language()
    device_id = request.session.get(SESSION_KEY)
    devices = ViewerDevice.objects.filter(pk=device_id if is_device_id(device_id) else None)
    # Only a new invitation brings a relative back: ask first. Also while the
    # account is suspended, because leaving would outlast the suspension.
    if (
        request.POST.get("confirm") != "1"
        and devices.filter(member__isnull=False, revoked=False).exists()
    ):
        translation.activate(language)
        request.LANGUAGE_CODE = language
        return private(
            render(request, "access/leave_confirm.html", {"enter_languages": _languages()})
        )
    request.session.pop(SESSION_KEY, None)
    devices.update(revoked=True)
    return redirect(f"{reverse('access:enter')}?{urlencode({'lang': language})}")


@csrf_exempt  # _answer_invitation checks it
@require_http_methods(["GET", "HEAD", "POST"])
def invite(request, token):
    """A personal invitation. Opening it shows a button; only the button spends it."""
    chosen = _choose_language(request)
    device = current_device(request)
    # The second tap of whoever just entered. Before the CSRF check, because the
    # first tap changed the token of the form; it changes nothing.
    if device is not None and invitations.was_used_by(token, device):
        response = redirect("/")
    else:
        response = _answer_invitation(request, token)
    # The site then opens in that language. Not the panel, if the owner opens the link.
    if chosen and not request.user.is_staff:
        set_language_cookie(response, chosen)
    # The address holds the token: no other site may learn it.
    response.headers["Referrer-Policy"] = "same-origin"
    return private(response)


@csrf_protect
def _answer_invitation(request, token):
    invitation = invitations.find(token)
    if invitation is None:
        # Only what is refused counts: a whole family may enter from one Wi-Fi.
        if request.method == "POST" and ratelimit.attempt(
            INVITE_SCOPE, ratelimit.client_ip(request)
        ):
            return _invite_page(request, "wait", status=429)
        return _invite_page(request, "refused", status=404)
    names = {"name": invitation.member.person.given_name, "full_name": str(invitation.member)}
    # The panel's login would give the relative 12 hours instead of a year.
    if request.user.is_active and request.user.is_staff:
        return _invite_page(request, "panel", names)
    current = _member_of_this_browser(request)
    must_ask = current is not None and current != invitation.member
    if request.method == "POST" and (not must_ask or request.POST.get("switch") == "1"):
        if invitations.accept(request, invitation):
            return redirect("/")
        return _invite_page(request, "refused", status=404)
    if must_ask:
        return _invite_page(request, "switch", {**names, "current": str(current)})
    return _invite_page(request, "ready", names)


def _invite_page(request, state, context=None, status=200):
    context = {"state": state, "enter_languages": _languages(), **(context or {})}
    return render(request, "access/invite.html", context, status=status)


def _member_of_this_browser(request):
    """Also while suspended: the device comes back when the account does."""
    device_id = request.session.get(SESSION_KEY)
    if not is_device_id(device_id):
        return None
    devices = ViewerDevice.objects.select_related("member__person")
    device = devices.filter(pk=device_id, revoked=False).first()
    return device.member if device is not None else None


def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")
