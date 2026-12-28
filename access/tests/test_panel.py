"""Panel pages: site settings and connected devices."""
import datetime
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from access.admin import SiteSettingsAdmin
from access.middleware import SESSION_KEY
from access.models import SiteSettings, ViewerDevice
from access.roles import REVIEWERS
from access.tests.test_admin_login import PASSWORD, make_staff
from family.export import export_site
from family.tests.base import DemoFamilyTestCase

OLD = "senha-antiga-1"
NEW = "senha-nova-123"


def make_device(site, name="Tablet", minutes_ago=0, **extra):
    return ViewerDevice.objects.create(
        name=name,
        password_version=site.password_version,
        last_seen=timezone.now() - datetime.timedelta(minutes=minutes_ago),
        **extra,
    )


class SettingsPageTests(TestCase):
    def setUp(self):
        # A page in Spanish leaves Spanish active for the next test.
        self.addCleanup(translation.deactivate)
        self.owner = make_staff(superuser=True)
        self.client.force_login(self.owner)
        self.site = SiteSettings.get()
        self.site.set_view_password(OLD)
        self.url = reverse("admin:access_sitesettings_change", args=[1])

    def post(self, new=NEW, repeat=NEW, family_name="Família Teste"):
        return self.client.post(
            self.url,
            {
                "family_name": family_name,
                "central_person": "",
                "new_view_password": new,
                "repeat_view_password": repeat,
            },
            follow=True,
        )

    def test_changing_the_view_password_in_the_panel(self):
        device = make_device(SiteSettings.get())
        response = self.post()
        site = SiteSettings.get()
        self.assertFalse(site.check_view_password(OLD))
        self.assertTrue(site.check_view_password(NEW))
        self.assertFalse(ViewerDevice.objects.get(pk=device.pk).is_valid(site))
        self.assertContains(response, "desconectados")
        self.assertEqual(site.family_name, "Família Teste")

    def test_the_texts_say_that_relatives_stay_connected(self):
        for language, help_text, saved in (
            ("pt-br",
             "Salvar uma nova senha desconecta os aparelhos que entraram com a senha da família. "
             "Os parentes com conta continuam conectados até a conta ser suspensa ou o aparelho ser desconectado.",
             "Os aparelhos que entraram com a senha da família foram desconectados. "
             "Os parentes com conta continuam conectados até a conta ser suspensa ou o aparelho ser desconectado."),
            ("es",
             "Guardar una nueva contraseña desconecta los dispositivos que entraron con la contraseña de la familia. "
             "Los familiares con cuenta siguen conectados hasta que se suspenda su cuenta o se desconecte su dispositivo.",
             "Los dispositivos que entraron con la contraseña de la familia fueron desconectados. "
             "Los familiares con cuenta siguen conectados hasta que se suspenda su cuenta o se desconecte su dispositivo."),
        ):
            with self.subTest(language=language):
                self.client.defaults["HTTP_ACCEPT_LANGUAGE"] = language
                self.assertContains(self.client.get(self.url), help_text)
                self.assertContains(self.post(), saved)

    def test_blank_password_keeps_the_old_one(self):
        self.post(new="", repeat="")
        site = SiteSettings.get()
        self.assertTrue(site.check_view_password(OLD))
        self.assertEqual(site.password_version, 2)

    def test_passwords_must_match_and_be_long_enough(self):
        self.post(new=NEW, repeat="outra-coisa-99")
        self.assertTrue(SiteSettings.get().check_view_password(OLD))
        self.post(new="1234567", repeat="1234567")
        self.assertTrue(SiteSettings.get().check_view_password(OLD))
        self.post(new="12345678", repeat="12345678")
        self.assertTrue(SiteSettings.get().check_view_password("12345678"))

    def test_settings_page_cannot_add_or_delete(self):
        self.assertEqual(self.client.get(reverse("admin:access_sitesettings_add")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:access_sitesettings_delete", args=[1])).status_code, 403)
        response = self.client.get(reverse("admin:access_sitesettings_changelist"), follow=True)
        self.assertEqual(response.redirect_chain[-1][0], self.url)

    def test_settings_page_says_language_is_in_the_installer(self):
        self.assertContains(self.client.get(self.url), ".env")

    def test_settings_page_says_the_cloudflare_site_has_its_own_password(self):
        for language, words in (("pt-br", "tem a sua própria senha"), ("es", "tiene su propia contraseña")):
            with self.subTest(language=language):
                response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE=language)
                self.assertContains(response, words)
                self.assertContains(response, "npx wrangler pages secret put SITE_PASSWORD")

    def test_settings_page_says_the_cloudflare_site_must_be_published_again(self):
        # Without a new publication the old password goes on working there.
        with translation.override("en"):
            description = str(SiteSettingsAdmin.fieldsets[1][1]["description"])
        self.assertIn("SITE_PASSWORD, then publish the site again (see manual/cloudflare-pages.md)", description)


class ConnectedPageTests(TestCase):
    def setUp(self):
        # A page in Spanish leaves Spanish active for the next test.
        self.addCleanup(translation.deactivate)
        self.client.force_login(make_staff(superuser=True))
        self.site = SiteSettings.get()
        self.site.set_view_password(OLD)
        self.url = reverse("admin:access_viewerdevice_changelist")

    def test_connected_page_shows_online_devices_first(self):
        make_device(self.site, "Antigo", minutes_ago=60)
        make_device(self.site, "Agora", minutes_ago=0)
        content = self.client.get(self.url).content.decode()
        self.assertLess(content.index("Agora"), content.index("Antigo"))
        online = self.client.get(self.url + "?online=yes").content.decode()
        self.assertIn("Agora", online)
        self.assertNotIn("Antigo", online)

    def test_disconnect_action(self):
        device = make_device(self.site)
        response = self.client.post(
            self.url, {"action": "disconnect", "_selected_action": [str(device.pk)]}, follow=True
        )
        self.assertTrue(ViewerDevice.objects.get(pk=device.pk).revoked)
        self.assertEqual(response.status_code, 200)

    def test_connected_page_speaks_the_family_language(self):
        make_device(self.site)
        for language, texts in (
            ("pt-br", ("Aparelhos conectados", "Rede (início do IP)", "- Escolha uma opção -")),
            ("es", ("Dispositivos conectados", "Red (inicio de la IP)", "- Elige una opción -")),
        ):
            with self.subTest(language=language):
                response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE=language)
                for text in texts:
                    self.assertContains(response, text)
                self.assertContains(response, f"<h1>{texts[0]}</h1>", html=True)
                self.assertNotContains(response, "Select an option")
                self.assertNotContains(response, "Ip prefix")
                # Not Django's "Select ... to view" title.
                self.assertNotContains(response, "para visualizar")
                self.assertNotContains(response, "para ver")

    def test_device_page_labels_speak_the_family_language(self):
        device = make_device(self.site, ip_prefix="10.0.0.0/24")
        url = reverse("admin:access_viewerdevice_change", args=[device.pk])
        for language, texts in (
            ("pt-br", ("Rede (início do IP)", "Número da senha", "Última visita")),
            ("es", ("Red (inicio de la IP)", "Número de la contraseña", "Última visita")),
        ):
            with self.subTest(language=language):
                response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=language)
                for text in texts:
                    self.assertContains(response, text)
                for english in ("Ip prefix", "Password version", "Last seen", "Created at"):
                    self.assertNotContains(response, english)

    def test_panel_home_has_plain_link_names(self):
        response = self.client.get(reverse("admin:index"), HTTP_ACCEPT_LANGUAGE="pt-br")

        self.assertContains(response, "Aparelhos conectados")
        # Django's own word for a page that can only be looked at.
        self.assertContains(response, "Visualizar")
        self.assertNotContains(response, "Visualização")

    def test_connected_page_refreshes_itself(self):
        self.assertContains(self.client.get(self.url), '<meta http-equiv="refresh" content="30">')
        other = reverse("admin:access_sitesettings_change", args=[1])
        self.assertNotContains(self.client.get(other), 'http-equiv="refresh"')

    def test_connected_page_is_read_only(self):
        self.assertEqual(self.client.get(reverse("admin:access_viewerdevice_add")).status_code, 403)
        device = make_device(self.site)
        self.client.post(
            reverse("admin:access_viewerdevice_change", args=[device.pk]), {"name": "X"}
        )
        self.assertEqual(ViewerDevice.objects.get(pk=device.pk).name, "Tablet")


class LeaveButtonTests(DemoFamilyTestCase):
    def test_button_for_a_viewer_only(self):
        site = SiteSettings.get()
        device = make_device(site)
        self.assertNotContains(self.client.get("/pt-br/"), 'action="/sair/"')
        session = self.client.session
        session[SESSION_KEY] = str(device.pk)
        session.save()
        response = self.client.get("/pt-br/")
        self.assertContains(response, 'action="/sair/"')
        self.assertContains(response, "csrfmiddlewaretoken")
        # After leaving, the password page opens in the language of this page.
        self.assertContains(response, '<input type="hidden" name="lang" value="pt-br">')
        self.assertContains(
            self.client.get("/es/"), '<input type="hidden" name="lang" value="es">'
        )

    def test_no_button_for_staff(self):
        device = make_device(SiteSettings.get())
        self.client.force_login(make_staff(superuser=True))
        session = self.client.session
        session[SESSION_KEY] = str(device.pk)
        session.save()
        self.assertNotContains(self.client.get("/pt-br/"), 'action="/sair/"')

    def test_no_button_in_the_export(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        output = Path(folder.name) / "dist"
        export_site(output)
        html = (output / "pt-br" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("/sair/", html)


class ReadOnlyAndSecrecyTests(TestCase):
    def setUp(self):
        self.site = SiteSettings.get()
        self.site.set_view_password(OLD)
        self.devices = reverse("admin:access_viewerdevice_changelist")
        self.settings_url = reverse("admin:access_sitesettings_change", args=[1])

    def test_reviewer_cannot_disconnect_or_change_the_password(self):
        reviewer = make_staff(email="rev@example.com", username="rev", group=REVIEWERS)
        self.client.force_login(reviewer)
        device = make_device(self.site)
        self.client.post(self.devices, {"action": "disconnect", "_selected_action": [str(device.pk)]})
        self.assertFalse(ViewerDevice.objects.get(pk=device.pk).revoked)
        before = SiteSettings.get()
        self.client.post(
            self.settings_url,
            {"family_name": "X", "new_view_password": NEW, "repeat_view_password": NEW},
        )
        after = SiteSettings.get()
        self.assertEqual(after.view_password_hash, before.view_password_hash)
        self.assertEqual(after.password_version, before.password_version)
        self.assertTrue(after.check_view_password(OLD))

    def test_no_delete_action_or_url(self):
        self.client.force_login(make_staff(superuser=True))
        device = make_device(self.site)
        response = self.client.get(self.devices)
        self.assertNotContains(response, "delete_selected")
        self.client.post(self.devices, {"action": "delete_selected", "_selected_action": [str(device.pk)], "post": "yes"})
        self.assertTrue(ViewerDevice.objects.filter(pk=device.pk).exists())
        url = reverse("admin:access_viewerdevice_delete", args=[device.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertTrue(ViewerDevice.objects.filter(pk=device.pk).exists())

    def test_form_error_does_not_echo_the_typed_password(self):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.post(
            self.settings_url,
            {"family_name": "X", "new_view_password": "segredo-digitado-1", "repeat_view_password": "outro-valor-22"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "segredo-digitado-1")
        self.assertNotContains(response, "outro-valor-22")

    def test_blank_spaces_get_their_own_message(self):
        self.client.force_login(make_staff(superuser=True))
        response = self.client.post(
            self.settings_url,
            {"family_name": "X", "new_view_password": "         ", "repeat_view_password": "         "},
        )
        self.assertContains(response, "só espaços")
        self.assertNotContains(response, "pelo menos 8")

    def test_settings_list_is_forbidden_without_permission(self):
        user = make_staff(email="n@example.com", username="nada")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("admin:access_sitesettings_changelist")).status_code, 403)

    def test_status_column_does_not_query_per_row(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.client.force_login(make_staff(superuser=True))
        make_device(self.site, "D0")
        self.client.get(self.devices)
        with CaptureQueriesContext(connection) as one:
            self.client.get(self.devices)
        for i in range(1, 5):
            make_device(self.site, f"D{i}")
        with CaptureQueriesContext(connection) as many:
            self.client.get(self.devices)
        self.assertEqual(len(one), len(many))


class PanelOnPhonesTests(SimpleTestCase):
    def test_buttons_above_a_form_are_large_and_in_line(self):
        # "History" and "View on site"; the exact size is seen in the browser.
        css = (settings.BASE_DIR / "access" / "static" / "access" / "panel.css").read_text(encoding="utf-8")
        phones = css[css.index("@media (max-width: 767px)"):]
        rule = re.search(r"#container \.object-tools a \{([^}]*)\}", phones)

        self.assertIsNotNone(rule)
        self.assertIn("min-height: 44px", rule.group(1))
        self.assertIn("font-size: 0.875rem", rule.group(1))
        self.assertRegex(phones, r"\.object-tools \{\s*display: flex;")

    def test_boxes_to_tick_are_large(self):
        # 24px to see and, with the invisible ::before, 44px to touch.
        css = (settings.BASE_DIR / "access" / "static" / "access" / "panel.css").read_text(encoding="utf-8")
        phones = css[css.index("@media (max-width: 767px)"):]
        box = re.search(r'#container input\[type="radio"\] \{([^}]*)\}', phones)
        touch = re.search(r'#container input\[type="radio"\]::before \{([^}]*)\}', phones)

        self.assertIsNotNone(box)
        self.assertIn("width: 24px", box.group(1))
        self.assertIn("height: 24px", box.group(1))
        self.assertIsNotNone(touch)
        self.assertIn("inset: -10px", touch.group(1))
