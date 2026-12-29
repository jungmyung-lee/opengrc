from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.middleware import ACTIVE_ORGANIZATION_SESSION_KEY
from apps.accounts.models import Membership, Organization

User = get_user_model()


class OrganizationPickerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="harshal",
            password="test-password",
        )

        self.other_user = User.objects.create_user(
            username="another-user",
            password="test-password",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")
        self.org3 = Organization.objects.create(name="Organization Three")

        self.membership1 = self.create_membership(self.user, self.org1)
        self.membership2 = self.create_membership(self.user, self.org2)

        self.url = reverse("accounts:organization-picker")

    def create_membership(
        self,
        user,
        organization,
        status=Membership.Status.ACTIVE,
    ):
        return Membership.objects.create(
            user=user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=status,
        )

    def test_anonymous_user_cannot_access_picker(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_picker_displays_only_active_user_memberships(self):
        inactive_membership = self.create_membership(
            self.user,
            self.org3,
            status=Membership.Status.INACTIVE,
        )

        self.create_membership(self.other_user, self.org3)

        self.client.force_login(self.user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        displayed_memberships = list(response.context["memberships"])

        self.assertEqual(
            set(displayed_memberships),
            {self.membership1, self.membership2},
        )
        self.assertNotIn(inactive_membership, displayed_memberships)

    def test_valid_membership_selection_updates_session(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {"membership_id": self.membership2.pk},
        )

        self.assertEqual(response.status_code, 302)

        self.assertEqual(
            response.url,
            reverse("accounts:organization-home"),
        )

    def test_cannot_select_another_users_membership(self):
        other_membership = self.create_membership(
            self.other_user,
            self.org3,
        )

        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {"membership_id": other_membership.pk},
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            self.client.session,
        )

    def test_cannot_select_inactive_membership(self):
        inactive_membership = self.create_membership(
            self.user,
            self.org3,
            status=Membership.Status.INACTIVE,
        )

        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {"membership_id": inactive_membership.pk},
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            self.client.session,
        )

    def test_invalid_membership_id_is_rejected(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {"membership_id": "invalid"},
        )

        self.assertEqual(response.status_code, 404)
