"""The password page (/entrar/), leaving (/sair/) and robots.txt."""
import re
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import ratelimit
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


def safe_next(value: str) -> str:
    return value if _SAFE_NEXT.fullmatch(value or "") else "/"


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

    chosen = request.GET.get("lang")
    if chosen not in dict(settings.LANGUAGES):
        chosen = None
    if chosen:
        translation.activate(chosen)
        request.LANGUAGE_CODE = chosen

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

    current = translation.get_language()
    languages = [
        {
            "code": code,
            "name": language_name,
            "url": f"{reverse('access:enter')}?{urlencode({'lang': code, 'next': next_url})}",
            "is_current": code == current,
        }
        for code, language_name in settings.LANGUAGES
    ]
    response = render(
        request,
        "access/enter.html",
        {
            "next": next_url,
            "name": name,
            "error": error,
            "enter_languages": languages,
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
        return private(render(request, "access/leave_confirm.html"))
    request.session.pop(SESSION_KEY, None)
    devices.update(revoked=True)
    return redirect(f"{reverse('access:enter')}?{urlencode({'lang': language})}")


def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")
