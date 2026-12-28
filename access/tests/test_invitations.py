"""Personal invitations: the link that makes a relative's phone theirs."""
import datetime
import hashlib
import re
import sqlite3
import zipfile
from contextlib import closing
from html import unescape
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import segno
from django.conf import settings
from django.contrib.auth import SESSION_KEY as AUTH_SESSION_KEY
from django.contrib.auth.models import Permission
from django.core.management import CommandError, call_command
from django.db import OperationalError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.dateparse import parse_datetime

from access import invitations, ratelimit
from access.devices import connect
from access.management.commands import restaurar
from access.middleware import SESSION_KEY
from access.models import Invitation, Member, SiteSettings, ViewerDevice
from access.roles import ADMINISTRATORS, REVIEWERS
from access.tests import clear_caches
from access.tests.test_admin_login import make_staff
from access.tests.test_commands import TempProject, run
from access.tests.test_members import make_member
from family.models import Person

YEAR = 365 * 24 * 60 * 60
ENTER = "Entrar"
REFUSED = "Este convite não funciona mais"


def path(token):
    return f"/convite/{token}/"


def dark_modules(svg):
    """The (column, row) of every black module, read back from the drawn path."""
    drawn = re.search(r'stroke="#000" d="([^"]+)"', svg)[1]
    dark, x, y = set(), 0.0, 0.0
    for command, numbers in re.findall(r"([Mmh])([^Mmh]+)", drawn):
        values = [float(value) for value in re.findall(r"-?[\d.]+", numbers)]
        if command == "M":
            x, y = values
        elif command == "m":
            x, y = x + values[0], y + values[1]
        else:
            dark.update((column, int(y)) for column in range(int(x), int(x + values[0])))
            x += values[0]
    return dark


class TokenTests(TestCase):
    def setUp(self):
        self.member = make_member()

    def test_only_the_hash_is_stored(self):
        owner = make_staff(superuser=True)

        invitation, token = invitations.create(self.member, owner)

        invitation.refresh_from_db()
        self.assertGreaterEqual(len(token), 43)  # 256 bits in base64
        self.assertEqual(invitation.token_hash, hashlib.sha256(token.encode()).hexdigest())
        self.assertNotIn(token, [str(value) for value in vars(invitation).values()])
        self.assertEqual(invitation.created_by, owner)
        self.assertEqual(invitations.find(token), invitation)
        self.assertAlmostEqual(
            invitation.expires_at,
            timezone.now() + datetime.timedelta(days=7),
            delta=datetime.timedelta(minutes=1),
        )

    def test_a_new_invitation_cancels_the_previous(self):
        other, others_token = invitations.create(make_member("Bento"), None)
        _first, first_token = invitations.create(self.member, None)
        second, second_token = invitations.create(self.member, None)

        self.assertIsNone(invitations.find(first_token))
        self.assertEqual(invitations.find(second_token), second)
        self.assertEqual(invitations.find(others_token), other)

    def test_suspending_cancels_unused_invitations(self):
        invitation, token = invitations.create(self.member, None)

        self.member.suspend()
        self.member.reactivate()

        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.cancelled_at)
        self.assertIsNone(invitations.find(token))

    def test_a_used_invitation_is_not_marked_as_cancelled(self):
        invitation, _token = invitations.create(self.member, None)
        invitations.spend(invitation)

        self.assertEqual(invitations.cancel_unused(self.member), 0)

    def test_a_suspended_member_cannot_be_invited(self):
        stale = Member.objects.get(pk=self.member.pk)
        self.member.suspend()

        # Also with a copy of the account read before the suspension.
        for member in (self.member, stale):
            with self.assertRaises(ValueError):
                invitations.create(member, None)
        self.assertFalse(Invitation.objects.exists())

    def test_two_taps_at_once_create_one_device(self):
        _invitation, token = invitations.create(self.member, None)
        # Both taps found it usable before either one spent it.
        first, second = invitations.find(token), invitations.find(token)

        self.assertIs(invitations.spend(first), True)
        self.assertIs(invitations.spend(second), False)

    def test_what_closed_meanwhile_is_not_spent(self):
        now = timezone.now()
        for change in ("cancelled", "expired", "suspended"):
            with self.subTest(change=change):
                invitation, _token = invitations.create(self.member, None)
                row = Invitation.objects.filter(pk=invitation.pk)
                if change == "cancelled":
                    row.update(cancelled_at=now)
                elif change == "expired":
                    row.update(expires_at=now)
                else:
                    # Only the status, so that nothing but it refuses.
                    Member.objects.update(status=Member.Status.SUSPENDED)

                self.assertIs(invitations.spend(invitation), False)
                invitation.refresh_from_db()
                self.assertIsNone(invitation.used_at)

    def test_the_link_uses_the_public_address(self):
        home = "http://192.168.0.7:8000"
        with override_settings(RAIZES_PUBLIC_URL="https://familia.example.org"):
            self.assertEqual(
                invitations.link("abc", home), "https://familia.example.org/convite/abc/"
            )
        with override_settings(RAIZES_PUBLIC_URL=""):
            self.assertEqual(invitations.link("abc", home), f"{home}/convite/abc/")
            self.assertEqual(invitations.link("abc"), "http://localhost:8000/convite/abc/")


class HandOverTests(TestCase):
    """The QR code and the ready message of an invitation."""

    URL = "http://192.168.0.9:8000/convite/abcdef/"

    def test_the_qr_holds_the_link(self):
        svg = invitations.qr_svg(self.URL)

        expected = {
            (x, y)
            for y, row in enumerate(segno.make(self.URL).matrix_iter(border=4))
            for x, module in enumerate(row)
            if module
        }
        self.assertEqual(dark_modules(svg), expected)
        # White behind the code and in the margin of 4 modules, in any theme.
        side = segno.make(self.URL).symbol_size(border=4)[0]
        self.assertIn(f'viewBox="0 0 {side} {side}"', svg)
        self.assertIn(f'fill="#fff" d="M0 0h{side}v{side}h-{side}z"', svg)

    def test_the_qr_loads_nothing_from_outside(self):
        svg = invitations.qr_svg(self.URL)

        self.assertTrue(svg.startswith("<svg "))
        # The last one: the strict CSP of the site allows neither.
        for forbidden in ("href", "url(", "http", "<image", "<script", "style"):
            self.assertNotIn(forbidden, svg)

    def test_the_message_in_both_languages(self):
        member = make_member()

        portuguese = invitations.message(member, self.URL, "pt-br")
        spanish = invitations.message(member, self.URL, "es")

        for text, words in (
            (portuguese, "vale por 7 dias e só funciona uma vez"),
            (spanish, "Vale durante 7 días y funciona una sola vez"),
        ):
            self.assertIn("Lia", text)
            self.assertNotIn("Figueira", text)
            self.assertIn(words, text)
        # Alone on its line, to be tappable, and in the language of the message.
        self.assertIn(f"\n{self.URL}?lang=pt-br\n", portuguese)
        self.assertIn(f"\n{self.URL}?lang=es\n", spanish)
        self.assertNotEqual(portuguese, spanish)
        with mock.patch("access.invitations.LIFE", datetime.timedelta(days=3)):
            self.assertIn("3 dias", invitations.message(member, self.URL, "pt-br"))


@override_settings(RAIZES_VIEW_GATE=True)
class InvitePageTests(TestCase):
    """No family password is set in these tests: an invitation does not need one."""

    def setUp(self):
        clear_caches()
        self.addCleanup(clear_caches)
        self.member = make_member()
        self.invitation, self.token = invitations.create(self.member, None)
        self.url = path(self.token)

    def assert_not_spent(self):
        self.invitation.refresh_from_db()
        self.assertIsNone(self.invitation.used_at)
        self.assertEqual(invitations.find(self.token), self.invitation)

    def connect_as(self, member):
        """This browser becomes the member's, by an invitation of their own."""
        _invitation, token = invitations.create(member, None)
        self.assertRedirects(
            self.client.post(path(token), {"switch": "1"}), "/", fetch_redirect_response=False
        )
        return ViewerDevice.objects.get(pk=self.client.session[SESSION_KEY])

    def test_opening_the_link_does_not_spend_it(self):
        for _time in range(2):
            response = self.client.get(self.url)
            self.assertContains(response, ENTER)
            self.assertContains(response, "csrfmiddlewaretoken")
        self.client.head(self.url)
        self.assert_not_spent()

        self.assertEqual(self.client.post(self.url).status_code, 302)

    def test_the_title_has_no_name(self):
        html = self.client.get(self.url).content.decode()

        head, body = html.split("</head>")
        self.assertRegex(head, r"<title>[^<]+</title>")
        self.assertNotIn("Lia", head)
        self.assertIn("Lia", body)

    def test_the_button_connects_the_device_for_a_year(self):
        session = self.client.session
        session["before"] = "kept"
        session.save()
        self.client.cookies["sessionid"] = session.session_key

        response = self.client.post(self.url, HTTP_USER_AGENT="Firefox Android")

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        device = ViewerDevice.objects.get()
        self.assertEqual(device.member, self.member)
        self.assertEqual(device.browser, "Firefox · Android")
        self.assertNotEqual(self.client.session.session_key, session.session_key)
        self.assertEqual(self.client.session[SESSION_KEY], str(device.pk))
        self.assertEqual(self.client.session.get_expiry_age(), YEAR)
        self.assertNotIn(AUTH_SESSION_KEY, self.client.session)
        self.invitation.refresh_from_db()
        self.assertEqual(self.invitation.device, device)
        self.assertIsNotNone(self.invitation.used_at)
        self.assertEqual(self.client.get("/pt-br/").wsgi_request.member, self.member)

    def test_a_second_use_is_refused(self):
        self.client.post(self.url)
        stranger = self.client_class()

        self.assertContains(stranger.get(self.url), REFUSED, status_code=404)
        self.assertContains(stranger.post(self.url), REFUSED, status_code=404)

        self.assertEqual(ViewerDevice.objects.count(), 1)
        self.assertNotIn(SESSION_KEY, stranger.session)

    def test_the_used_link_of_somebody_else_opens_nothing(self):
        self.client_class().post(self.url)
        self.connect_as(make_member("Bento"))

        for method in ("get", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(self.url)
                self.assertContains(response, REFUSED, status_code=404)

    def test_expired_cancelled_unknown_and_suspended_look_the_same(self):
        now = timezone.now()
        tokens = {"unknown": "x" * 43}
        for name, change in (
            ("used", {"used_at": now}),
            ("expired", {"expires_at": now}),
            ("cancelled", {"cancelled_at": now}),
            ("suspended", {}),
        ):
            member = make_member(name)
            invitation, tokens[name] = invitations.create(member, None)
            if change:
                Invitation.objects.filter(pk=invitation.pk).update(**change)
            else:
                Member.objects.filter(pk=member.pk).update(status=Member.Status.SUSPENDED)

        answers = set()
        for name, token in tokens.items():
            for method in ("get", "post"):
                with self.subTest(name=name, method=method):
                    response = getattr(self.client_class(), method)(path(token))
                    self.assertEqual(response.status_code, 404)
                    answers.add(response.content)
        self.assertEqual(len(answers), 1)
        self.assertIn(REFUSED, answers.pop().decode())
        self.assertFalse(ViewerDevice.objects.exists())

    def test_a_suspension_between_opening_and_tapping_wins(self):
        self.client.get(self.url)
        self.member.suspend()

        self.assertEqual(self.client.post(self.url).status_code, 404)

        self.assertFalse(ViewerDevice.objects.exists())

    def test_a_second_tap_on_the_same_phone_opens_the_site(self):
        # With the real CSRF check: the first tap has already changed the token.
        phone = self.client_class(enforce_csrf_checks=True)
        html = phone.get(self.url).content.decode()
        form = {"csrfmiddlewaretoken": re.search(r'csrfmiddlewaretoken" value="(\w+)"', html)[1]}

        for _tap in range(2):
            response = phone.post(self.url, form)
            self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertRedirects(phone.get(self.url), "/", fetch_redirect_response=False)

        self.assertEqual(ViewerDevice.objects.count(), 1)

    def test_another_member_on_this_phone_is_asked_first(self):
        old = self.connect_as(make_member("Bento"))

        for method in ("get", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(self.url)
                self.assertContains(response, "Neste aparelho, você é Bento Figueira Carvalho.")
                self.assertContains(response, "Mudar para Lia Figueira Carvalho?")
                self.assertContains(response, 'name="switch" value="1"')
                self.assert_not_spent()
                self.assertEqual(self.client.session[SESSION_KEY], str(old.pk))

        response = self.client.post(self.url, {"switch": "1"})

        self.assertRedirects(response, "/", fetch_redirect_response=False)
        old.refresh_from_db()
        self.assertTrue(old.revoked)
        self.assertEqual(self.client.get("/pt-br/").wsgi_request.member, self.member)

    def test_the_phone_of_a_suspended_member_is_asked_too(self):
        # Its device comes back with the account: it is not replaced in silence.
        bento = make_member("Bento")
        self.connect_as(bento)
        bento.suspend()

        self.assertContains(self.client.post(self.url), 'name="switch" value="1"')

        self.assert_not_spent()

    def test_a_disconnected_device_belongs_to_nobody(self):
        bento = make_member("Bento")
        self.connect_as(bento)
        ViewerDevice.objects.update(revoked=True)
        # The device of a suspended account is not forgotten: the page has to look.
        bento.suspend()
        self.assertNotContains(self.client.get(self.url), 'name="switch"')

        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertEqual(self.client.get("/pt-br/").wsgi_request.member, self.member)

    def test_a_second_tap_is_stopped_on_both_buttons(self):
        ready = self.client.get(self.url)
        self.connect_as(make_member("Bento"))
        switch = self.client.get(self.url)

        self.assertContains(switch, 'name="switch"')
        for name, page in (("ready", ready), ("switch", switch)):
            with self.subTest(page=name):
                self.assertContains(page, '<form class="invite-form" method="post" data-one-tap>')
                self.assertContains(page, '<script src="/static/js/one-tap.js" defer></script>')

    def test_the_same_member_is_not_asked(self):
        old = self.connect_as(self.member)
        _invitation, token = invitations.create(self.member, None)

        self.assertNotContains(self.client.get(path(token)), 'name="switch"')
        self.assertEqual(self.client.post(path(token)).status_code, 302)

        old.refresh_from_db()
        self.assertTrue(old.revoked)

    def test_a_visitor_becomes_the_member(self):
        SiteSettings.get().set_view_password("bolo-de-fuba")
        self.client.post("/entrar/", {"password": "bolo-de-fuba", "next": "/"})
        visitor = ViewerDevice.objects.get()

        self.assertEqual(self.client.post(self.url).status_code, 302)

        visitor.refresh_from_db()
        self.assertTrue(visitor.revoked)
        self.assertEqual(self.client.get("/pt-br/").wsgi_request.member, self.member)

    def test_the_panel_session_does_not_spend_it(self):
        for number, superuser in enumerate((True, False)):
            with self.subTest(superuser=superuser):
                self.client.force_login(
                    make_staff(f"tia{number}@example.com", f"tia{number}", superuser=superuser)
                )
                for method, data in (("get", {}), ("post", {}), ("post", {"switch": "1"})):
                    response = getattr(self.client, method)(self.url, data)
                    self.assertContains(response, "O painel está aberto neste navegador")
                    self.assertNotContains(response, "<form")
                    self.assertNotContains(response, "<button type=\"submit\"")
                self.assert_not_spent()
                self.assertFalse(ViewerDevice.objects.exists())

    def test_a_failure_leaves_neither_a_spent_invitation_nor_a_device(self):
        old = self.connect_as(make_member("Bento"))
        cookie = self.client.cookies["sessionid"].value
        before = dict(self.client.session)
        self.client.raise_request_exception = False

        def connect_and_fail(*args, **kwargs):
            connect(*args, **kwargs)  # the session is already renewed
            raise OperationalError

        for name, failure in (("before", OperationalError), ("after", connect_and_fail)):
            with (
                self.subTest(fails=name),
                mock.patch("access.invitations.connect", side_effect=failure),
                self.assertLogs("django.request", "ERROR"),
            ):
                response = self.client.post(self.url, {"switch": "1"})
                self.assertEqual(response.status_code, 500)
            with self.subTest(after=name):
                # What the request holds, not only what the browser got.
                self.assertEqual(dict(response.wsgi_request.session), before)
                self.assertEqual(self.client.cookies["sessionid"].value, cookie)
                self.assertEqual(dict(self.client.session), before)
                self.assertEqual(ViewerDevice.objects.get(), old)
                self.assertFalse(ViewerDevice.objects.get().revoked)
                self.assert_not_spent()

        self.assertEqual(self.client.post(self.url, {"switch": "1"}).status_code, 302)

    def test_csrf_is_required(self):
        phone = self.client_class(enforce_csrf_checks=True)
        phone.get(self.url)

        with self.assertLogs("django.security.csrf", "WARNING"):
            self.assertEqual(phone.post(self.url).status_code, 403)

        self.assert_not_spent()
        self.assertFalse(ViewerDevice.objects.exists())

    def test_too_many_wrong_tokens_wait(self):
        for _attempt in range(ratelimit.LIMIT):
            self.assertEqual(self.client.post(path("wrong")).status_code, 404)

        response = self.client.post(path("wrong"))

        self.assertContains(response, "Espere 15 minutos", status_code=429)
        # Another address is not affected, nor is the family password.
        other = self.client.post(path("wrong"), REMOTE_ADDR="10.0.0.9")
        self.assertEqual(other.status_code, 404)
        self.assertFalse(ratelimit.attempt("enter", "127.0.0.1"))
        # A good invitation still works, also from the address that waits.
        self.assertEqual(self.client.post(self.url).status_code, 302)

    def test_a_whole_family_enters_from_one_address(self):
        # A party at home: every phone comes from the same Wi-Fi.
        for number in range(ratelimit.LIMIT + 1):
            _invitation, token = invitations.create(make_member(f"Parente {number}"), None)
            with self.subTest(number=number):
                self.assertEqual(self.client_class().post(path(token)).status_code, 302)

    def test_a_good_tap_does_not_forget_the_wrong_ones(self):
        with mock.patch("access.ratelimit.clear") as clear:
            self.assertEqual(self.client.post(self.url).status_code, 302)

        clear.assert_not_called()

    def test_the_page_works_without_a_family_password(self):
        self.assertFalse(SiteSettings.get().has_view_password)

        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertEqual(self.client.get("/pt-br/").status_code, 200)

    def test_the_headers_of_every_answer(self):
        for name, response in (
            ("ready", self.client.get(self.url)),
            ("refused", self.client.get(path("wrong"))),
            ("spent", self.client.post(self.url)),
        ):
            with self.subTest(answer=name):
                self.assertEqual(response["Cache-Control"], "private, no-store")
                self.assertEqual(response["Referrer-Policy"], "same-origin")
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
                self.assertIn("default-src 'self'", response["Content-Security-Policy"])

    def test_referrer_policy_is_same_origin(self):
        self.assertEqual(self.client.get(self.url)["Referrer-Policy"], "same-origin")
        for other in ("/entrar/", "/painel/login/", "/robots.txt"):
            with self.subTest(path=other):
                self.assertEqual(
                    self.client.get(other)["Referrer-Policy"], "strict-origin-when-cross-origin"
                )

    def test_the_page_speaks_spanish(self):
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE="es")

        self.assertContains(response, '<html lang="es">')
        self.assertContains(response, "¡Hola, Lia!")

    def test_every_answer_speaks_spanish(self):
        spanish = {"HTTP_ACCEPT_LANGUAGE": "es"}
        owner = self.client_class()
        owner.force_login(make_staff(superuser=True))
        self.connect_as(make_member("Bento"))
        answers = {
            "switch": (self.client.get(self.url, **spanish), "En este dispositivo eres Bento Figueira Carvalho."),
            "panel": (owner.get(self.url, **spanish), "El panel está abierto en este navegador"),
            "refused": (self.client.get(path("wrong"), **spanish), "Esta invitación ya no funciona"),
        }
        for _attempt in range(ratelimit.LIMIT):
            self.client.post(path("wrong"))
        answers["wait"] = (self.client.post(path("wrong"), **spanish), "Espera 15 minutos")

        for name, (response, words) in answers.items():
            with self.subTest(answer=name):
                html = response.content.decode()
                self.assertIn('<html lang="es">', html)
                self.assertIn(words, html)

    def test_the_language_can_be_chosen_and_stays(self):
        page = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE="pt-br")
        self.assertContains(page, "Olá, Lia!")
        self.assertContains(page, 'href="?lang=es"')

        # As the link of a message in Spanish opens it.
        response = self.client.get(f"{self.url}?lang=es", HTTP_ACCEPT_LANGUAGE="pt-br")
        self.assertContains(response, "¡Hola, Lia!")
        self.assertRegex(response.content.decode(), r'<a [^>]*lang="es"[^>]* aria-current="true"')
        self.assert_not_spent()

        # The button sends the form to the same address, and the site opens in Spanish.
        self.assertRedirects(
            self.client.post(f"{self.url}?lang=es", HTTP_ACCEPT_LANGUAGE="pt-br"),
            "/",
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get("/", HTTP_ACCEPT_LANGUAGE="pt-br"), "/es/", fetch_redirect_response=False
        )

    def test_an_unknown_language_changes_nothing(self):
        response = self.client.get(f"{self.url}?lang=xx", HTTP_ACCEPT_LANGUAGE="es")

        self.assertContains(response, "¡Hola, Lia!")
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)

    def test_the_link_of_a_relative_leaves_the_language_of_the_panel_alone(self):
        self.client.force_login(make_staff(superuser=True))

        response = self.client.get(f"{self.url}?lang=es")

        self.assertContains(response, "El panel está abierto en este navegador")
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)


class InvitePanelTests(TestCase):
    def setUp(self):
        self.person = Person.objects.create(given_name="Dalva", surname="Oliveira")
        self.url = f"/painel/access/member/{self.person.identifier}/invite/"
        self.page = reverse("admin:family_person_change", args=[self.person.pk])

    def test_only_the_owner_can_invite(self):
        self.assertEqual(self.client.post(self.url).status_code, 302)  # to the login
        for number, name in enumerate((ADMINISTRATORS, REVIEWERS)):
            with self.subTest(group=name):
                self.client.force_login(
                    make_staff(f"tia{number}@example.com", f"tia{number}", group=name)
                )
                self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertFalse(Member.objects.exists())

    def test_inviting_from_the_person_page(self):
        owner = make_staff(superuser=True)
        self.client.force_login(owner)
        self.assertContains(self.client.get(self.page), f'action="{self.url}"')

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        member = Member.objects.get()
        self.assertEqual(member.person, self.person)
        token = re.search(r'value="http://testserver/convite/([\w-]+)/"', response.content.decode())[1]
        self.assertContains(response, "readonly")
        self.assertEqual(invitations.find(token).member, member)
        self.assertEqual(invitations.find(token).created_by, owner)
        # Shown once: nowhere else in the panel, and not kept in the session.
        for url in (
            self.page,
            reverse("admin:access_member_change", args=[member.pk]),
            reverse("admin:access_invitation_changelist"),
        ):
            self.assertNotContains(self.client.get(url), token)
        self.assertNotIn(token, str(dict(self.client.session)))

        self.client.post(self.url)
        self.assertEqual(Member.objects.count(), 1)
        self.assertIsNone(invitations.find(token))

    def invite(self, **headers):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.post(self.url, **headers)
        return response.content.decode()

    @override_settings(ALLOWED_HOSTS=["192.168.0.7"])
    def test_the_page_shows_the_qr_and_both_messages(self):
        self.addCleanup(translation.deactivate)  # the Spanish request leaves it active
        html = self.invite(HTTP_HOST="192.168.0.7:8000", HTTP_ACCEPT_LANGUAGE="es")

        link = re.search(r'value="(http://192\.168\.0\.7:8000/convite/[\w-]+/)"', html)[1]
        self.assertIn('role="img" aria-label=', html)
        self.assertIn(invitations.qr_svg(link), html)
        # The panel's own language first.
        boxes = re.findall(r'<textarea[^>]* lang="([\w-]+)"[^>]*>([^<]*)</textarea>', html)
        self.assertEqual([language for language, _text in boxes], ["es", "pt-br"])
        member = Member.objects.get()
        for language, text in boxes:
            self.assertEqual(unescape(text), invitations.message(member, link, language))
        # WhatsApp gets the text and nothing else: no number, no page it came from.
        anchors = re.findall(r'<a [^>]*href="(https://wa\.me/[^"]*)"([^>]*)>', html)
        self.assertEqual(len(anchors), 2)
        for (address, attributes), (language, _text) in zip(anchors, boxes):
            parts = urlsplit(unescape(address))
            self.assertEqual(parts.path, "/")
            self.assertEqual(
                parse_qs(parts.query),
                {"text": [invitations.message(member, link, language)]},
            )
            self.assertIn('rel="noopener noreferrer"', attributes)
            self.assertIn('target="_blank"', attributes)  # this page cannot be shown again
        # Hidden until the script says it can do something.
        self.assertEqual(len(re.findall(r"<button[^>]* data-copy=[^>]* hidden>", html)), 2)

    def test_warning_when_the_link_only_works_at_home(self):
        cases = (
            # public address, https, host of the panel, reach, warning
            ("https://familia.example.org", True, "localhost:8000", "public", None),
            ("", False, "192.168.0.7:8000", "home", "só abre no Wi-Fi de casa"),
            ("", False, "localhost:8000", "home", "só abre neste computador"),
            ("", False, "127.0.0.1:8000", "home", "servir --rede"),
            ("", False, "[::1]:8000", "home", "só abre neste computador"),
            ("http://familia.example.org", False, "localhost:8000", "insecure", "não é protegida"),
        )
        self.client.force_login(make_staff(superuser=True))
        for public, https, host, reach, warning in cases:
            with (
                self.subTest(public=public, host=host),
                override_settings(
                    RAIZES_PUBLIC_URL=public,
                    RAIZES_PUBLIC_HTTPS=https,
                    ALLOWED_HOSTS=["localhost", "127.0.0.1", "[::1]", "192.168.0.7"],
                ),
            ):
                self.assertEqual(invitations.reach(), reach)
                html = self.client.post(self.url, HTTP_HOST=host).content.decode()
                if warning is None:
                    self.assertNotIn("raizes-warning", html)
                else:
                    box = re.search(r'<p class="raizes-warning">(.*?)</p>', html, re.S)[1]
                    self.assertIn(warning, box)
                # What cannot work on a phone is not offered: only the link, to try it here.
                only_here = warning in ("só abre neste computador", "servir --rede")
                for offer in ('class="raizes-qr"', "https://wa.me/", "data-copy="):
                    self.assertEqual(offer in html, not only_here, offer)
                self.assertEqual("em uma janela anônima" in html, only_here)
                self.assertIn('id="invitation-link"', html)
                # Said once, after the warning and before what is lost.
                once = "não vai mostrá-lo de novo" if only_here else "não vai mostrar de novo nem o código nem o link"
                self.assertEqual(html.count(once), 1)
                self.assertLess(html.index(once), html.index("https://wa.me/" if not only_here else "invitation-link"))
                if warning:
                    self.assertLess(html.index("raizes-warning"), html.index(once))

    def test_a_get_invites_nobody(self):
        self.client.force_login(make_staff(superuser=True))

        self.assertEqual(self.client.get(self.url).status_code, 405)
        unknown = self.client.post("/painel/access/member/ninguem-1900/invite/")
        self.assertEqual(unknown.status_code, 404)

        self.assertFalse(Member.objects.exists())

    def test_a_suspended_account_is_not_invited(self):
        self.client.force_login(make_staff(superuser=True))
        Member.objects.create(person=self.person).suspend()

        response = self.client.post(self.url, follow=True)

        self.assertRedirects(response, self.page)
        self.assertContains(response, "Reative a conta antes de convidar")
        self.assertFalse(Invitation.objects.exists())

    def test_somebody_who_died_is_not_invited(self):
        self.client.force_login(make_staff(superuser=True))
        # Also without a date of death.
        Person.objects.filter(pk=self.person.pk).update(deceased=True)

        self.assertNotContains(self.client.get(self.page), "/invite/")
        response = self.client.post(self.url, follow=True)

        self.assertRedirects(response, self.page)
        self.assertContains(response, "Esta pessoa já faleceu: não dá para convidar.")
        self.assertFalse(Member.objects.exists())

    def test_the_invite_button_is_hidden_from_the_roles(self):
        for number, name in enumerate((ADMINISTRATORS, REVIEWERS)):
            with self.subTest(group=name):
                self.client.force_login(
                    make_staff(f"tia{number}@example.com", f"tia{number}", group=name)
                )
                response = self.client.get(self.page)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "/invite/")

    def test_a_permission_given_by_hand_opens_no_list_of_invitations(self):
        permission = Permission.objects.get(codename="view_invitation")
        for number, name in enumerate((ADMINISTRATORS, REVIEWERS)):
            with self.subTest(group=name):
                user = make_staff(f"tia{number}@example.com", f"tia{number}", group=name)
                user.user_permissions.add(permission)
                self.client.force_login(user)
                self.assertEqual(
                    self.client.get(reverse("admin:access_invitation_changelist")).status_code, 403
                )

    def test_the_owner_sees_who_made_each_invitation(self):
        invitations.create(Member.objects.create(person=self.person), None)
        self.client.force_login(make_staff(superuser=True))

        for language, words in (("pt-br", "Convite feito por"), ("es", "Invitación creada por")):
            with self.subTest(language=language):
                response = self.client.get(
                    reverse("admin:access_invitation_changelist"), HTTP_ACCEPT_LANGUAGE=language
                )
                self.assertContains(response, words)

    def test_the_owner_sees_which_device_used_each_invitation(self):
        member = Member.objects.create(person=self.person)
        _invitation, token = invitations.create(member, None)
        self.client_class().post(path(token), HTTP_USER_AGENT="Firefox Android")
        listing = reverse("admin:access_invitation_changelist")
        self.client.force_login(make_staff(superuser=True))

        response = self.client.get(listing)

        self.assertContains(response, "Dalva Oliveira")
        self.assertContains(response, "Firefox · Android · 127.0.0.x")

        self.client.force_login(make_staff("tia@example.com", "tia", group=ADMINISTRATORS))
        self.assertEqual(self.client.get(listing).status_code, 403)

    def test_the_list_says_which_invitations_still_work(self):
        now = timezone.now()
        cases = {  # name: (what happened to the invitation, in Portuguese, in Spanish)
            "Lia": ({}, "Válido", "Válida"),
            "Bento": ({"used_at": now}, "Usado", "Usada"),
            "Nina": ({"cancelled_at": now}, "Anulado", "Anulada"),
            "Theo": ({"expires_at": now}, "Vencido", "Vencida"),
            # Used in time: that it expired later says nothing.
            "Olga": ({"used_at": now, "expires_at": now}, "Usado", "Usada"),
        }
        for name, (change, *_words) in cases.items():
            invitation, _token = invitations.create(make_member(name), None)
            if change:
                Invitation.objects.filter(pk=invitation.pk).update(**change)
        self.client.force_login(make_staff(superuser=True))

        for position, language in enumerate(("pt-br", "es"), start=1):
            html = self.client.get(
                reverse("admin:access_invitation_changelist"), HTTP_ACCEPT_LANGUAGE=language
            ).content.decode()
            for name, case in cases.items():
                with self.subTest(language=language, name=name):
                    # Right after the name, to be seen on a phone.
                    self.assertRegex(
                        html,
                        rf'>{name} Figueira Carvalho</t[dh]><td class="field-status[^>]*>'
                        rf'<span class="raizes-status[^>]*>{case[position]}</span>',
                    )

    def test_the_owner_deletes_an_account_with_invitations(self):
        self.client.force_login(make_staff(superuser=True))
        member = Member.objects.create(person=self.person)
        invitations.create(member, None)

        self.client.post(
            reverse("admin:access_member_delete", args=[member.pk]), {"post": "yes"}
        )

        self.assertFalse(Member.objects.exists())
        self.assertFalse(Invitation.objects.exists())


class RestoreTests(TempProject, SimpleTestCase):
    """The copy inside the backup is edited, before it takes the place of what is here."""

    NOTICE = "uma conta suspensa depois desta cópia está ativa de novo"
    CONNECTED = "Os aparelhos desconectados depois desta cópia estão conectados de novo"
    PASSWORD = "A senha da família é a que estava em uso quando a cópia foi feita"
    NOTHING_DISCONNECTED = "Nenhum aparelho foi desconectado"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The tests refuse a database they do not know: the one inside a backup.
        cls.databases = cls.databases | {restaurar.ALIAS}

    def setUp(self):
        super().setUp()
        # The pages in Spanish of other tests leave Spanish active.
        translation.deactivate()

    def backup(self, access=None):
        """A backup as `migrate` leaves it, or with `access` back at that migration."""
        source = self.root / "source.sqlite3"
        with restaurar.connected(source) as alias:
            for args in [(), *([("access", access)] if access else [])]:
                call_command("migrate", *args, database=alias, interactive=False, verbosity=0)
        with closing(sqlite3.connect(source)) as database:
            if not access:
                for name, used_at in (("waiting", None), ("used", "2026-12-01 10:00:00")):
                    database.execute(
                        "insert into access_invitation"
                        " (token_hash, created_at, expires_at, used_at, member_id)"
                        " values (?, '2026-12-01 09:00:00', '2099-01-01 00:00:00', ?, 1)",
                        (name, used_at),
                    )
            for number in range(2):
                database.execute(
                    "insert into access_viewerdevice"
                    " (id, name, browser, ip_prefix, password_version, created_at, last_seen, revoked)"
                    " values (?, '', '', '', 1, '2026-12-01', '2026-12-01', 0)",
                    (str(number),),
                )
            database.commit()
        archive = self.root / "raizes-2026-12-01-000000.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.write(source, "data/raizes.sqlite3")
        return str(archive)

    def rows(self, query):
        with closing(sqlite3.connect(self.data / "raizes.sqlite3")) as database:
            return database.execute(query).fetchall()

    def test_restoring_cancels_unused_invitations(self):
        output = run("restaurar", self.backup())

        cancelled = dict(self.rows("select token_hash, cancelled_at from access_invitation"))
        self.assertIsNone(cancelled["used"])
        # The same way Django writes it: in UTC, without the zone.
        self.assertAlmostEqual(
            parse_datetime(cancelled["waiting"]).replace(tzinfo=datetime.UTC),
            timezone.now(),
            delta=datetime.timedelta(minutes=1),
        )
        self.assertIn(self.NOTICE, output)

    def test_restoring_keeps_devices_unless_asked(self):
        archive = self.backup()

        for options, revoked in (([], 0), (["--desconectar"], 1)):
            with self.subTest(options=options):
                output = run("restaurar", archive, *options)
                self.assertIn(self.PASSWORD, output)
                self.assertEqual(self.CONNECTED in output, not revoked)
                self.assertEqual("--desconectar" in output, not revoked)
                self.assertNotIn(self.NOTHING_DISCONNECTED, output)
                self.assertEqual(
                    self.rows("select revoked from access_viewerdevice"), [(revoked,)] * 2
                )

    def test_a_backup_without_a_database_disconnects_nothing_and_says_so(self):
        archive = self.root / "raizes-2026-12-01-000000.zip"
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.writestr(".env", "RAIZES_LANGUAGE=es\n")

        for options, said in (([], False), (["--desconectar"], True)):
            with self.subTest(options=options):
                output = run("restaurar", str(archive), *options)
                self.assertEqual(self.NOTHING_DISCONNECTED in output, said)
                # Nothing changed in the accounts, the devices or the password.
                for text in (self.NOTICE, self.CONNECTED, self.PASSWORD):
                    self.assertNotIn(text, output)

    def test_restoring_a_backup_from_before_the_accounts(self):
        # It is brought up to date first, and only then edited.
        output = run("restaurar", self.backup(access="0003"), "--desconectar")

        self.assertEqual(self.rows("select revoked, member_id from access_viewerdevice"), [(1, None)] * 2)
        self.assertEqual(self.rows("select * from access_invitation"), [])
        self.assertIn(self.NOTICE, output)

    def test_when_the_invitations_cannot_be_cancelled_nothing_changes(self):
        archive = self.backup()
        (self.data / "raizes.sqlite3").write_bytes(b"what was here")
        with closing(sqlite3.connect(self.root / "source.sqlite3")) as database:
            # The devices come after the invitations: it fails with half of it done.
            database.execute(
                "create trigger no_room before update on access_viewerdevice"
                " begin select raise(abort, 'disk full'); end"
            )
            database.commit()
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.write(self.root / "source.sqlite3", "data/raizes.sqlite3")

        with self.assertRaisesRegex(CommandError, "anular os convites.*disk full.*Nada foi substituído"):
            run("restaurar", archive, "--desconectar")

        self.assertEqual((self.data / "raizes.sqlite3").read_bytes(), b"what was here")
        self.assertFalse(self.backups.exists())
        self.assertEqual(list(self.root.glob("restaurar-*")), [])
