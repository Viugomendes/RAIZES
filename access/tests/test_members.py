"""Accounts of relatives: one per person, managed by the owner only, and the
devices on which the site recognises them."""
import datetime
from html import unescape
from unittest import mock

from django.contrib.auth import SESSION_KEY as AUTH_SESSION_KEY
from django.contrib.auth.models import AnonymousUser, Group, Permission, User
from django.contrib.messages import get_messages
from django.core import mail
from django.core.management.sql import emit_post_migrate_signal
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from access.admin_site import site as admin_site
from access.devices import connect
from access.middleware import SESSION_KEY, ViewPasswordMiddleware, exporting
from access.models import Member, SiteSettings, ViewerDevice
from access.roles import ADMINISTRATORS, OWNER_ONLY, REVIEWERS
from access.tests import clear_caches
from access.tests.test_admin_login import EMAIL, PASSWORD, STAFF_SESSION_AGE, make_staff
from family.models import Person

URL = "/painel/access/member/"
FAMILY_PASSWORD = "bolo-de-fuba"


def make_member(given_name="Lia", **extra):
    person = Person.objects.create(given_name=given_name, surname="Figueira Carvalho")
    return Member.objects.create(person=person, **extra)


class MemberTests(TestCase):
    def test_a_new_account_is_active_and_named_after_the_person(self):
        member = make_member()

        self.assertTrue(member.is_active)
        self.assertEqual(str(member), "Lia Figueira Carvalho")

    def test_suspend_and_reactivate_are_saved(self):
        member = make_member()

        member.suspend()
        self.assertFalse(Member.objects.get(pk=member.pk).is_active)
        member.reactivate()
        self.assertTrue(Member.objects.get(pk=member.pk).is_active)

    def test_one_account_per_person(self):
        member = make_member()

        with self.assertRaises(IntegrityError), transaction.atomic():
            Member.objects.create(person=member.person)

    def test_a_person_with_an_account_is_not_deleted_by_mistake(self):
        member = make_member()

        with self.assertRaises(ProtectedError):
            member.person.delete()

    def test_deleting_the_panel_user_keeps_the_member(self):
        user = make_staff()
        member = make_member(user=user)

        user.delete()

        member.refresh_from_db()
        self.assertIsNone(member.user)


class MemberPanelTests(TestCase):
    def test_roles_get_no_permission_on_accounts(self):
        emit_post_migrate_signal(verbosity=0, interactive=False, db="default")

        for name in (ADMINISTRATORS, REVIEWERS):
            with self.subTest(group=name):
                permissions = Group.objects.get(name=name).permissions
                self.assertFalse(permissions.filter(content_type__model__in=OWNER_ONLY).exists())
                self.assertTrue(permissions.filter(codename="view_viewerdevice").exists())

    def test_only_the_owner_opens_the_accounts_page(self):
        self.client.force_login(make_staff(superuser=True))
        self.assertEqual(self.client.get(URL).status_code, 200)

        view_member = Permission.objects.get(codename="view_member")
        for number, name in enumerate((ADMINISTRATORS, REVIEWERS)):
            with self.subTest(group=name):
                user = make_staff(f"tia{number}@example.com", f"tia{number}", group=name)
                user.user_permissions.add(view_member)
                self.client.force_login(user)
                self.assertEqual(self.client.get(URL).status_code, 403)
                self.assertNotContains(self.client.get("/painel/"), URL)

    def test_only_the_owner_filters_people_by_their_account(self):
        make_member()
        Person.objects.create(given_name="Dalva", surname="Oliveira")
        people = reverse("admin:family_person_changelist")
        lookups = ("member__isnull=False", "member=1", "member__status=active", "member__user__isnull=True")
        self.client.force_login(make_staff(superuser=True))
        self.assertNotContains(self.client.get(f"{people}?{lookups[0]}"), "Dalva")

        for number, name in enumerate((ADMINISTRATORS, REVIEWERS)):
            self.client.force_login(
                make_staff(f"tia{number}@example.com", f"tia{number}", group=name)
            )
            self.assertEqual(self.client.get(f"{people}?sex=").status_code, 200)
            for lookup in lookups:
                with self.subTest(group=name, lookup=lookup), self.assertLogs("django.security", "ERROR"):
                    self.assertEqual(self.client.get(f"{people}?{lookup}").status_code, 400)

    def test_deleting_a_person_with_an_account_says_what_to_do(self):
        member, other = make_member(), make_member("Bento")
        free = Person.objects.create(given_name="Dalva", surname="Oliveira")
        listing = reverse("admin:family_person_changelist")
        text = "Quem você quer remover tem uma conta no site."
        for number, extra in enumerate(({"superuser": True}, {"group": ADMINISTRATORS})):
            self.client.force_login(make_staff(f"tia{number}@example.com", f"tia{number}", **extra))
            page = reverse("admin:family_person_delete", args=[member.person.pk])
            several = {"action": "delete_selected", "_selected_action": [member.person.pk, other.person.pk]}
            for name, response in (
                ("one", self.client.get(page)),
                ("several", self.client.post(listing, several)),
            ):
                with self.subTest(user=extra, page=name):
                    self.assertContains(response, text)
                    self.assertContains(response, "o dono do site precisa apagar a conta")
                    self.assertNotContains(response, "não tem permissão")
                    self.assertNotContains(response, 'name="post"')
            # A forged confirmation deletes nothing either.
            self.client.post(page, {"post": "yes"})
            self.assertEqual(Member.objects.count(), 2)
            self.assertNotContains(
                self.client.get(reverse("admin:family_person_delete", args=[free.pk])), text
            )

    def test_suspend_and_reactivate_actions(self):
        self.client.force_login(make_staff(superuser=True))
        member, other = make_member(), make_member("Bento")

        for action, status in (
            ("suspend", Member.Status.SUSPENDED),
            ("reactivate", Member.Status.ACTIVE),
        ):
            with self.subTest(action=action):
                response = self.client.post(
                    URL, {"action": action, "_selected_action": [member.pk]}, follow=True
                )
                member.refresh_from_db()
                other.refresh_from_db()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(member.status, status)
                self.assertEqual(other.status, Member.Status.ACTIVE)

    def test_the_accounts_are_in_alphabetical_order(self):
        self.client.force_login(make_staff(superuser=True))
        # Accents do not send a name to the end.
        for name in ("Zélia", "Álvaro", "Bento"):
            make_member(name)

        html = self.client.get(URL).content.decode()

        self.assertLess(html.index("Álvaro"), html.index("Bento"))
        self.assertLess(html.index("Bento"), html.index("Zélia"))

    def test_the_page_of_an_account_says_how_to_suspend_it(self):
        self.client.force_login(make_staff(superuser=True))
        page = reverse("admin:access_member_change", args=[make_member().pk])

        for language, words in (
            ("pt-br", "Para suspender ou reativar esta conta"),
            ("es", "Para suspender o reactivar esta cuenta"),
        ):
            with self.subTest(language=language):
                self.assertContains(self.client.get(page, HTTP_ACCEPT_LANGUAGE=language), words)
                add = self.client.get(reverse("admin:access_member_add"), HTTP_ACCEPT_LANGUAGE=language)
                self.assertNotContains(add, words)

    def test_deleting_an_account_says_what_happens_to_the_devices(self):
        self.client.force_login(make_staff(superuser=True))
        page = reverse("admin:access_member_delete", args=[make_member().pk])

        for language, words, sure in (
            ("pt-br", "deixam de estar conectados em nome dela", "Sim, tenho certeza"),
            ("es", "dejan de estar conectados a su nombre", "Sí, estoy seguro"),
        ):
            with self.subTest(language=language):
                response = self.client.get(page, HTTP_ACCEPT_LANGUAGE=language)
                self.assertContains(response, words)
                self.assertContains(response, f'value="{sure}"')

    def test_a_person_who_already_has_an_account_is_said_plainly(self):
        self.client.force_login(make_staff(superuser=True))
        member = make_member()

        for language, words in (
            ("pt-br", "Esta pessoa já tem uma conta. Procure na lista de contas."),
            ("es", "Esta persona ya tiene una cuenta. Búscala en la lista de cuentas."),
        ):
            with self.subTest(language=language):
                response = self.client.post(
                    reverse("admin:access_member_add"),
                    {"person": member.person_id, "user": ""},
                    HTTP_ACCEPT_LANGUAGE=language,
                )
                self.assertContains(response, words)
        self.assertEqual(Member.objects.count(), 1)

    def test_the_messages_of_the_panel_are_well_written(self):
        # Django's own say "usted" in Spanish, and "o conta" in Portuguese.
        self.client.force_login(make_staff(superuser=True))
        cases = {
            "pt-br": ("Escolha para modificar: conta", "Salvo: conta “%s”.", "Você pode editar de novo abaixo.", "Você pode adicionar outro registro (conta) abaixo."),
            "es": ("Elige para modificar: cuenta", "Guardado: cuenta “%s”.", "Puedes volver a editarlo abajo.", "Puedes agregar otro registro (cuenta) abajo."),
        }
        for (language, (title, saved, again, more)), first in zip(cases.items(), ("Dalva", "Olga")):
            self.assertContains(self.client.get(URL, HTTP_ACCEPT_LANGUAGE=language), title)
            for number, (button, end) in enumerate(
                (("_save", ""), ("_continue", f" {again}"), ("_addanother", f" {more}"))
            ):
                person = Person.objects.create(given_name=f"{first} {number}", surname="Oliveira")
                name = saved % person.full_name
                for action in ("add", "change"):
                    with self.subTest(language=language, button=button, action=action):
                        page = (
                            reverse("admin:access_member_add")
                            if action == "add"
                            else reverse("admin:access_member_change", args=[person.member.pk])
                        )
                        response = self.client.post(
                            page,
                            {"person": person.pk, "user": "", button: "1"},
                            HTTP_ACCEPT_LANGUAGE=language,
                        )
                        self.assertEqual(response.status_code, 302)
                        (message,) = [
                            unescape(strip_tags(str(message))) for message in get_messages(response.wsgi_request)
                        ]
                        self.assertEqual(message, f"{name}{end}")
                        self.client.get(URL)  # shown: gone

    def test_no_bulk_delete_and_the_person_cannot_be_swapped(self):
        self.client.force_login(make_staff(superuser=True))
        member = make_member()

        listing = self.client.get(URL)
        form = self.client.get(reverse("admin:access_member_change", args=[member.pk]))

        self.assertNotContains(listing, "delete_selected")
        self.assertContains(listing, 'value="suspend"')
        self.assertNotContains(form, 'name="person"')

    def test_suspending_warns_about_the_family_password(self):
        self.client.force_login(make_staff(superuser=True))
        member = make_member()

        for action, warned in (("suspend", True), ("reactivate", False)):
            with self.subTest(action=action):
                response = self.client.post(
                    URL, {"action": action, "_selected_action": [member.pk]}, follow=True
                )
                text = "Quem foi suspenso ainda pode ver o site com a senha da família."
                self.assertEqual(text in response.content.decode(), warned)

    def test_the_owner_deletes_an_account_with_devices(self):
        # The devices page deletes nothing, but it must not block this.
        self.client.force_login(make_staff(superuser=True))
        member = make_member()
        ViewerDevice.objects.create(member=member, password_version=1)

        self.client.post(
            reverse("admin:access_member_delete", args=[member.pk]), {"post": "yes"}
        )

        self.assertFalse(Member.objects.exists())
        self.assertFalse(ViewerDevice.objects.exists())

    def test_the_form_never_changes_the_status(self):
        self.client.force_login(make_staff(superuser=True))
        member = make_member()
        form = reverse("admin:access_member_change", args=[member.pk])

        self.assertNotContains(self.client.get(form), 'name="status"')
        self.assertNotContains(self.client.get(reverse("admin:access_member_add")), 'name="status"')
        response = self.client.post(form, {"status": "suspended", "user": ""})

        self.assertEqual(response.status_code, 302)
        member.refresh_from_db()
        self.assertTrue(member.is_active)

    def test_a_forged_form_changes_nothing_on_a_suspended_account(self):
        self.client.force_login(make_staff(superuser=True))
        user = make_staff("tia@example.com", "tia")
        member = make_member(user=user)
        form = reverse("admin:access_member_change", args=[member.pk])
        self.assertContains(self.client.get(form), 'name="user"')
        member.suspend()

        self.assertNotContains(self.client.get(form), 'name="user"')
        self.client.post(form, {"status": "active", "user": ""})

        member.refresh_from_db()
        self.assertFalse(member.is_active)
        self.assertEqual(member.user, user)

    def test_devices_page_shows_the_account(self):
        self.client.force_login(make_staff(superuser=True))
        url = reverse("admin:access_viewerdevice_changelist")
        ViewerDevice.objects.create(name="Visita", password_version=1)
        ViewerDevice.objects.create(member=make_member(), password_version=1)

        response = self.client.get(url)
        self.assertContains(response, "Lia Figueira Carvalho")
        self.assertContains(response, "column-member")
        with CaptureQueriesContext(connection) as few:
            self.client.get(url)
        for name in ("Bento", "Nina", "Theo"):
            ViewerDevice.objects.create(member=make_member(name), password_version=1)
        with CaptureQueriesContext(connection) as many:
            self.assertContains(self.client.get(url), "Theo Figueira Carvalho")
        self.assertEqual(len(few), len(many))


@override_settings(RAIZES_VIEW_GATE=True)
class MemberDeviceTests(TestCase):
    def setUp(self):
        clear_caches()
        self.addCleanup(clear_caches)
        SiteSettings.get().set_view_password(FAMILY_PASSWORD)
        self.member = make_member()

    def connect_device(self, member=None, client=None, **extra):
        """A device already connected: the member's, or a visitor's without one."""
        device = ViewerDevice.objects.create(
            member=member, password_version=SiteSettings.get().password_version, **extra
        )
        session = (client or self.client).session
        session[SESSION_KEY] = str(device.pk)
        session.save()
        return device

    def request(self, path="/pt-br/", user=None):
        request = RequestFactory().get(path)
        request.session = self.client.session
        request.user = user or AnonymousUser()
        return request

    def seen_member(self, **kwargs):
        """The `request.member` a view gets."""
        request = self.request(**kwargs)
        answer = ViewPasswordMiddleware(lambda request: HttpResponse("the page"))(request)
        self.assertEqual(answer.content, b"the page")
        return request.member

    def assert_open(self, client=None):
        self.assertEqual((client or self.client).get("/pt-br/").status_code, 200)

    def assert_closed(self, client=None):
        response = (client or self.client).get("/pt-br/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/entrar/"), response["Location"])

    def test_a_member_device_opens_the_site(self):
        self.connect_device(self.member)

        self.assert_open()
        self.assertEqual(self.seen_member(), self.member)
        # Also on the addresses that are open to everybody, and with the gate off.
        self.assertEqual(self.seen_member(path="/entrar/"), self.member)
        with override_settings(RAIZES_VIEW_GATE=False):
            self.assertEqual(self.seen_member(), self.member)

    def test_no_cache_keeps_a_page_not_found_with_the_name_of_somebody(self):
        self.connect_device(self.member)
        Person.objects.filter(pk=self.member.person_id).update(identifier="lia-1996")

        for path in ("/convite/a/b/", "/entrar/nada/", "/robots.txt/", "/static/nada.css"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertContains(self.client.get("/convite/a/b/"), "lia-1996", status_code=404)

    def test_a_static_file_that_did_not_change_keeps_its_own_cache(self):
        for status in (200, 304):
            with self.subTest(status=status):
                answer = ViewPasswordMiddleware(lambda request: HttpResponse(status=status))(
                    self.request("/static/css/site.css")
                )
                self.assertNotIn("Cache-Control", answer)

    def test_a_visitor_is_no_member(self):
        self.connect_device()

        self.assertIsNone(self.seen_member())

    def test_changing_the_family_password_keeps_members_in(self):
        visitor = self.client_class()
        self.connect_device(self.member)
        self.connect_device(client=visitor)
        self.assert_open(visitor)

        SiteSettings.get().set_view_password("pao-de-queijo")

        self.assert_open()
        self.assert_closed(visitor)

    def test_a_member_enters_even_without_a_family_password(self):
        SiteSettings.objects.update(view_password_hash="")
        self.connect_device(self.member)

        self.assert_open()
        response = self.client.get("/entrar/?next=/pt-br/tree/")
        self.assertRedirects(response, "/pt-br/tree/", fetch_redirect_response=False)

    def test_a_disconnected_member_device_stays_out(self):
        self.connect_device(self.member, revoked=True)

        self.assert_closed()

    def test_suspending_closes_the_device_at_once(self):
        self.connect_device(self.member)
        self.assert_open()

        self.member.suspend()

        self.assert_closed()

    def test_reactivating_opens_it_again(self):
        self.connect_device(self.member)
        self.member.suspend()
        # A visit while suspended must not forget the device.
        self.assert_closed()

        self.member.reactivate()

        self.assert_open()

    def test_a_member_device_expires_after_a_year(self):
        device = self.connect_device(self.member)
        for days, check in ((364, self.assert_open), (366, self.assert_closed)):
            with self.subTest(days=days):
                created = timezone.now() - datetime.timedelta(days=days)
                ViewerDevice.objects.filter(pk=device.pk).update(created_at=created)
                check()

    def test_deleting_the_account_does_not_leave_a_visitor_device(self):
        self.connect_device(self.member)

        self.member.delete()

        self.assertFalse(ViewerDevice.objects.exists())
        self.assert_closed()

    def test_a_member_device_never_opens_the_panel(self):
        self.connect_device(self.member)
        for user in (None, make_staff(superuser=True)):
            with self.subTest(user=user):
                self.member.user = user
                self.member.save()
                response = self.client.get("/painel/")
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith("/painel/login/"))

    def test_staff_with_a_person_is_a_member_too(self):
        user = make_staff()
        self.assertIsNone(self.seen_member(user=user))
        # Whose browser it is, the login says: not a device left in the session.
        self.connect_device(self.member)
        self.assertIsNone(self.seen_member(user=user))

        own = make_member("Bento", user=user)
        user.refresh_from_db()
        self.assertEqual(self.seen_member(user=user), own)

    def test_a_suspended_owner_is_no_member(self):
        owner = make_staff(superuser=True)
        make_member("Bento", user=owner).suspend()

        self.assertIsNone(self.seen_member(user=owner))

    def test_typing_the_family_password_keeps_the_member(self):
        device = self.connect_device(self.member)

        response = self.client.post(
            "/entrar/", {"password": FAMILY_PASSWORD, "next": "/pt-br/tree/"}
        )

        self.assertRedirects(response, "/pt-br/tree/", fetch_redirect_response=False)
        self.assertEqual(ViewerDevice.objects.get(), device)
        self.assertEqual(self.client.session[SESSION_KEY], str(device.pk))

    def test_a_suspended_member_with_the_password_is_a_visitor(self):
        self.connect_device(self.member)
        self.member.suspend()

        self.client.post("/entrar/", {"password": FAMILY_PASSWORD, "next": "/"})

        self.assert_open()
        self.assertIsNone(self.seen_member())

    def test_leaving_asks_a_member_first(self):
        device = self.connect_device(self.member)

        response = self.client.post("/sair/", {"lang": "es"}, HTTP_ACCEPT_LANGUAGE="pt-br")

        self.assertContains(response, "una nueva invitación")
        self.assertContains(response, '<html lang="es">')
        self.assertContains(response, 'href="/es/"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, '<input type="hidden" name="lang" value="es">')
        self.assertContains(response, '<input type="hidden" name="confirm" value="1">')
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertContains(response, "toca “No salir”")
        self.assertContains(response, ">No salir</a>")
        self.assert_open()

        # The other language asks the same question again, and closes nothing.
        self.assertContains(response, 'name="lang" value="pt-br"')
        response = self.client.post("/sair/", {"lang": "pt-br"}, HTTP_ACCEPT_LANGUAGE="es")
        self.assertContains(response, ">Não sair</a>")
        self.assert_open()

        response = self.client.post("/sair/", {"lang": "es", "confirm": "1"})

        self.assertRedirects(response, "/entrar/?lang=es", fetch_redirect_response=False)
        device.refresh_from_db()
        self.assertTrue(device.revoked)
        self.assert_closed()

    def test_a_suspended_member_is_asked_before_leaving_too(self):
        # From a page still open: leaving would outlast the suspension.
        device = self.connect_device(self.member)
        self.member.suspend()

        self.assertEqual(self.client.post("/sair/").status_code, 200)

        device.refresh_from_db()
        self.assertFalse(device.revoked)

    def test_a_disconnected_device_leaves_at_once(self):
        # Nothing to lose any more: the question would make no sense. While the
        # account is suspended, only this view tells that the device is disconnected.
        for suspended in (False, True):
            with self.subTest(suspended=suspended):
                self.connect_device(self.member, revoked=True)
                if suspended:
                    self.member.suspend()
                self.assertRedirects(
                    self.client.post("/sair/", {"lang": "es"}),
                    "/entrar/?lang=es",
                    fetch_redirect_response=False,
                )

    def test_the_last_visit_of_a_member_is_updated(self):
        long_ago = timezone.now() - datetime.timedelta(hours=1)
        device = self.connect_device(self.member, last_seen=long_ago)

        self.assert_open()

        device.refresh_from_db()
        self.assertGreater(device.last_seen, long_ago)

    def test_a_visitor_leaves_at_once(self):
        device = self.connect_device()

        self.assertEqual(self.client.post("/sair/").status_code, 302)

        device.refresh_from_db()
        self.assertTrue(device.revoked)

    def test_no_member_in_the_export(self):
        self.connect_device(self.member)

        with exporting():
            self.assertIsNone(self.seen_member())
            self.assertIsNone(self.seen_member(user=make_staff()))

    def test_connect_gives_the_member_a_device_for_a_year(self):
        self.client.get("/entrar/")
        session = self.client.session
        session["before"] = "kept"
        session.save()
        request = self.request()
        request.META["HTTP_USER_AGENT"] = "Firefox Android"
        old_key = request.session.session_key

        device = connect(request, member=self.member)

        self.assertEqual(device.member, self.member)
        self.assertEqual(device.browser, "Firefox · Android")
        self.assertEqual(request.session[SESSION_KEY], str(device.pk))
        self.assertNotEqual(request.session.session_key, old_key)
        self.assertTrue(request.META["CSRF_COOKIE_NEEDS_UPDATE"])
        self.assertEqual(request.session.get_expiry_age(), 365 * 24 * 60 * 60)
        # Django's login is never used for a member.
        self.assertNotIn(AUTH_SESSION_KEY, request.session)

    def test_a_password_changed_while_it_was_checked_lets_nobody_in(self):
        checked = SiteSettings.get()
        SiteSettings.get().set_view_password("pao-de-queijo")

        device = connect(self.request(), site=checked)

        self.assertFalse(device.is_valid(SiteSettings.get()))

    def test_connect_keeps_the_shorter_session_of_staff(self):
        request = self.request(user=make_staff())

        connect(request, member=self.member)

        self.assertLess(request.session.get_expiry_age(), 364 * 24 * 60 * 60)


@override_settings(RAIZES_VIEW_GATE=True)
class SuspendedPanelTests(TestCase):
    def setUp(self):
        clear_caches()
        self.addCleanup(clear_caches)

    def log_in(self, client=None):
        return (client or self.client_class()).post(
            "/painel/login/", {"username": EMAIL, "password": PASSWORD, "next": "/painel/"}
        )

    def test_a_suspended_account_loses_the_panel(self):
        member = make_member(user=make_staff())
        self.assertEqual(self.log_in(self.client).status_code, 302)
        self.assertEqual(self.client.get("/painel/").status_code, 200)

        member.suspend()

        self.assertEqual(self.client.get("/painel/").status_code, 302)
        self.assertEqual(self.client.get("/pt-br/").status_code, 302)
        refused = self.log_in()
        self.assertContains(refused, "E-mail ou senha errados")
        self.client_class().post("/painel/senha/", {"email": EMAIL})
        self.assertEqual(mail.outbox, [])

        member.reactivate()

        self.assertEqual(self.log_in().status_code, 302)

    def test_the_family_password_never_lengthens_a_suspended_panel_session(self):
        SiteSettings.get().set_view_password(FAMILY_PASSWORD)
        member = make_member(user=make_staff())
        self.log_in(self.client)
        self.assertLessEqual(self.client.session.get_expiry_age(), STAFF_SESSION_AGE)
        member.suspend()

        self.client.post("/entrar/", {"password": FAMILY_PASSWORD, "next": "/"})
        self.assertEqual(self.client.get("/pt-br/").status_code, 200)
        member.reactivate()

        self.assertEqual(self.client.get("/painel/").status_code, 302)

    def delete_in_the_panel(self, member):
        owner = self.client_class()
        owner.force_login(make_staff("vo@example.com", "vo", superuser=True))
        response = owner.post(
            reverse("admin:access_member_delete", args=[member.pk]), {"post": "yes"}, follow=True
        )
        self.assertFalse(Member.objects.filter(pk=member.pk).exists())
        return response

    def test_deleting_a_suspended_account_keeps_the_panel_closed(self):
        user = make_staff()
        member = make_member(user=user)
        self.log_in(self.client)
        member.suspend()

        response = self.delete_in_the_panel(member)

        self.assertContains(response, "O acesso desta pessoa ao painel também foi fechado.")
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertEqual(self.client.get("/painel/").status_code, 302)
        self.assertContains(self.log_in(), "E-mail ou senha errados")

    def test_deleting_suspended_accounts_in_bulk_closes_the_panel_too(self):
        # The list offers no bulk delete; if it ever does, the rule holds.
        user = make_staff()
        make_member(user=user).suspend()
        request = RequestFactory().post(URL)

        with mock.patch("django.contrib.admin.options.messages"):
            admin_site._registry[Member].delete_queryset(request, Member.objects.all())

        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertFalse(Member.objects.exists())

    def test_deleting_an_active_account_keeps_the_panel_login(self):
        member = make_member(user=make_staff())
        self.log_in(self.client)

        response = self.delete_in_the_panel(member)

        self.assertNotContains(response, "ao painel também foi fechado")
        self.assertEqual(self.client.get("/painel/").status_code, 200)
        self.assertEqual(self.log_in().status_code, 302)

    def test_deleting_the_suspended_account_of_an_owner_keeps_the_login(self):
        user = make_staff(superuser=True)
        member = make_member(user=user)
        member.suspend()

        response = self.delete_in_the_panel(member)

        self.assertNotContains(response, "ao painel também foi fechado")
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertEqual(self.log_in().status_code, 302)

    def test_suspending_never_locks_the_owner_out(self):
        make_member(user=make_staff(superuser=True)).suspend()

        self.assertEqual(self.log_in(self.client).status_code, 302)
        self.assertEqual(self.client.get("/painel/").status_code, 200)
        self.client_class().post("/painel/senha/", {"email": EMAIL})
        self.assertEqual(len(mail.outbox), 1)

    def test_staff_without_an_account_still_log_in(self):
        make_staff()

        self.assertEqual(self.log_in(self.client).status_code, 302)
        self.assertEqual(self.client.get("/painel/").status_code, 200)
        self.client_class().post("/painel/senha/", {"email": EMAIL})
        self.assertEqual(len(mail.outbox), 1)

    def test_a_demoted_user_gets_no_longer_panel_session_either(self):
        SiteSettings.get().set_view_password(FAMILY_PASSWORD)
        make_staff()
        self.log_in(self.client)
        User.objects.update(is_staff=False)

        self.client.post("/entrar/", {"password": FAMILY_PASSWORD, "next": "/"})
        self.assertEqual(self.client.get("/pt-br/").status_code, 200)
        self.assertNotIn(AUTH_SESSION_KEY, self.client.session)
        User.objects.update(is_staff=True)

        self.assertEqual(self.client.get("/painel/").status_code, 302)


@override_settings(RAIZES_VIEW_GATE=True)
class PanelLoginOnAMemberDeviceTests(TestCase):
    """One browser, two stays: the device's year and the panel login's 12 hours."""

    YEAR = 365 * 24 * 60 * 60

    def setUp(self):
        clear_caches()
        self.addCleanup(clear_caches)
        SiteSettings.get().set_view_password(FAMILY_PASSWORD)
        self.user = make_staff()
        self.member = make_member()

    def connect_device(self):
        """The member's device, as an invitation leaves it."""
        request = RequestFactory().get("/")
        request.session = self.client.session
        request.user = AnonymousUser()
        self.device = connect(request, member=self.member)
        request.session.save()
        self.client.cookies["sessionid"] = request.session.session_key

    def log_in(self, email=EMAIL):
        response = self.client.post(
            "/painel/login/", {"username": email, "password": PASSWORD, "next": "/painel/"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/painel/").status_code, 200)

    def later(self, **delta):
        moment = timezone.now() + datetime.timedelta(**delta)
        return mock.patch("django.utils.timezone.now", return_value=moment)

    def assert_member_only(self):
        """The device opens the site as its member, and nothing of the login is left."""
        response = self.client.get("/pt-br/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.member, self.member)
        self.assertEqual(self.client.get("/painel/").status_code, 302)
        self.assertEqual(
            set(self.client.session.keys()), {SESSION_KEY, "_session_expiry"}
        )
        self.assertEqual(self.client.session[SESSION_KEY], str(self.device.pk))
        self.assertEqual(self.client.session.get_expiry_age(), self.YEAR)

    def test_the_login_ends_after_12_hours_and_the_device_stays(self):
        self.connect_device()
        for path, status in (("/painel/", 302), ("/pt-br/", 200)):
            with self.subTest(first_path=path):
                self.log_in()
                self.assertEqual(self.client.session.get_expiry_age(), self.YEAR)
                with self.later(hours=11, minutes=59):
                    self.assertEqual(self.client.get("/painel/").status_code, 200)
                with self.later(hours=12, minutes=1):
                    self.assertEqual(self.client.get(path).status_code, status)
                    self.assert_member_only()

    def test_the_12_hours_count_from_the_login_on_every_browser(self):
        self.log_in()
        self.assertEqual(self.client.session.get_expiry_age(), STAFF_SESSION_AGE)

        # Django counts from the last change of the session: the login does not.
        with self.later(hours=11):
            session = self.client.session
            session["touched"] = True
            session.save()
            self.assertEqual(self.client.get("/painel/").status_code, 200)
        with self.later(hours=12, minutes=1):
            self.assertEqual(self.client.get("/pt-br/").status_code, 302)
            self.assertEqual(self.client.get("/painel/").status_code, 302)

    def test_logging_out_keeps_the_device(self):
        self.connect_device()
        self.log_in()
        session = self.client.session
        session["of-the-staff"] = "secret"
        session.save()
        old_key = session.session_key

        self.assertEqual(self.client.post("/painel/logout/").status_code, 200)

        self.assertNotEqual(self.client.session.session_key, old_key)
        self.assertFalse(self.client.session.exists(old_key))
        self.assert_member_only()

    def test_logging_out_never_revives_a_closed_device(self):
        self.connect_device()
        self.log_in()
        ViewerDevice.objects.update(revoked=True)

        self.client.post("/painel/logout/")

        self.assertEqual(dict(self.client.session), {})

    def test_logging_out_without_a_member_device_leaves_nothing(self):
        self.client.post("/entrar/", {"password": FAMILY_PASSWORD, "next": "/"})
        self.log_in()
        self.assertEqual(self.client.session.get_expiry_age(), STAFF_SESSION_AGE)

        self.client.post("/painel/logout/")

        self.assertEqual(dict(self.client.session), {})
        self.assertEqual(self.client.get("/pt-br/").status_code, 302)

    def test_another_person_logs_in_on_the_device(self):
        own = make_member("Bento", user=self.user)
        make_staff("tia@example.com", "tia")
        self.connect_device()

        self.log_in()
        self.assertEqual(self.client.get("/pt-br/").wsgi_request.member, own)
        # A second login over the first one: Django empties the session.
        self.log_in("tia@example.com")
        self.assertIsNone(self.client.get("/pt-br/").wsgi_request.member)

        self.client.post("/painel/logout/")
        self.assert_member_only()

    def test_a_login_from_before_this_rule_never_gets_longer(self):
        # Its session has no start time, only the 12 hours it was given.
        self.connect_device()
        self.client.force_login(self.user)
        session = self.client.session
        session.set_expiry(STAFF_SESSION_AGE)
        session.save()

        self.client.get("/painel/login/")
        self.client.get("/painel/logout/")
        self.client.post("/painel/login/", {"username": EMAIL, "password": "errada"})

        self.assertEqual(self.client.session.get_expiry_age(), STAFF_SESSION_AGE)
        with self.later(hours=12, minutes=1):
            self.assertEqual(self.client.get("/painel/").status_code, 302)
