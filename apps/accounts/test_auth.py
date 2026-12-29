from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.middleware import ACTIVE_ORGANIZATION_SESSION_KEY
from apps.accounts.models import Membership, Organization

User = get_user_model()


class AuthenticationFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="harshal",
            password="test-password",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")

    def create_membership(self, organization):
        return Membership.objects.create(
            user=self.user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

    def test_login_page_is_available(self):
        response = self.client.get(reverse("accounts:login"))

        self.assertEqual(response.status_code, 200)

    def test_successful_login_redirects_to_post_login(self):
        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "harshal",
                "password": "test-password",
            },
        )

        self.assertEqual(
            response.url,
            reverse("accounts:post-login"),
        )

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("accounts:login"),
            {
                "username": "harshal",
                "password": "test-password",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_clears_authenticated_session(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("accounts:logout"))

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_user_without_membership_gets_access_denied(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("accounts:post-login"))

        self.assertEqual(response.status_code, 403)

    def test_single_membership_skips_organization_picker(self):
        membership = self.create_membership(self.org1)
        self.client.force_login(self.user)

        response = self.client.get(reverse("accounts:post-login"))

        self.assertRedirects(
            response,
            reverse("accounts:organization-home"),
            fetch_redirect_response=False,
        )

        self.assertEqual(
            self.client.session[ACTIVE_ORGANIZATION_SESSION_KEY],
            membership.organization_id,
        )

    def test_multiple_memberships_redirect_to_picker(self):
        self.create_membership(self.org1)
        self.create_membership(self.org2)
        self.client.force_login(self.user)

        response = self.client.get(reverse("accounts:post-login"))

        self.assertRedirects(
            response,
            reverse("accounts:organization-picker"),
            fetch_redirect_response=False,
        )

    def test_selected_membership_redirects_to_workspace(self):
        membership = self.create_membership(self.org1)
        self.create_membership(self.org2)

        self.client.force_login(self.user)
        session = self.client.session
        session[ACTIVE_ORGANIZATION_SESSION_KEY] = membership.organization_id
        session.save()

        response = self.client.get(reverse("accounts:post-login"))

        self.assertRedirects(
            response,
            reverse("accounts:organization-home"),
            fetch_redirect_response=False,
        )

    def test_organization_workspace_requires_valid_membership(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("accounts:organization-home"))

        self.assertEqual(response.status_code, 403)
