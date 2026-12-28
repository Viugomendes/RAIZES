"""Accounts of relatives: one per person, managed by the owner only."""
from django.contrib.auth.models import Group, Permission
from django.core.management.sql import emit_post_migrate_signal
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from access.models import Member
from access.roles import ADMINISTRATORS, OWNER_ONLY, REVIEWERS
from access.tests.test_admin_login import make_staff
from family.models import Person

URL = "/painel/access/member/"


def make_member(given_name="Ana", **extra):
    person = Person.objects.create(given_name=given_name, surname="Teste")
    return Member.objects.create(person=person, **extra)


class MemberTests(TestCase):
    def test_a_new_account_is_active_and_named_after_the_person(self):
        member = make_member()

        self.assertTrue(member.is_active)
        self.assertEqual(str(member), "Ana Teste")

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

    def test_no_bulk_delete_and_the_person_cannot_be_swapped(self):
        self.client.force_login(make_staff(superuser=True))
        member = make_member()

        listing = self.client.get(URL)
        form = self.client.get(reverse("admin:access_member_change", args=[member.pk]))

        self.assertNotContains(listing, "delete_selected")
        self.assertContains(listing, 'value="suspend"')
        self.assertNotContains(form, 'name="person"')
