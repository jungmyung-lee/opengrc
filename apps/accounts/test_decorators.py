from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.accounts.decorators import organization_required
from apps.accounts.models import Membership, Organization

User = get_user_model()


def sample_protected_view(request):
    return HttpResponse("Protected organization content")


protected_view = organization_required(sample_protected_view)


class OrganizationRequiredTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

        self.user = User.objects.create_user(
            username="tenant-user",
            password="test-password",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")

    def create_membership(
        self,
        organization,
        user=None,
        status=Membership.Status.ACTIVE,
    ):
        return Membership.objects.create(
            user=user or self.user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=status,
        )

    def make_request(
        self,
        user=None,
        membership=None,
        organization=None,
    ):
        request = self.factory.get("/protected/")
        request.user = user or AnonymousUser()
        request.membership = membership
        request.organization = organization
        return request

    def test_anonymous_user_is_redirected_to_login(self):
        request = self.make_request()

        response = protected_view(request)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_valid_membership_can_access_protected_view(self):
        membership = self.create_membership(self.org1)

        request = self.make_request(
            user=self.user,
            membership=membership,
            organization=self.org1,
        )

        response = protected_view(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content,
            b"Protected organization content",
        )

    def test_user_with_multiple_memberships_is_redirected_to_picker(self):
        self.create_membership(self.org1)
        self.create_membership(self.org2)

        request = self.make_request(user=self.user)

        response = protected_view(request)

        self.assertRedirects(
            response,
            reverse("accounts:organization-picker"),
            fetch_redirect_response=False,
        )

    def test_user_without_memberships_is_denied(self):
        request = self.make_request(user=self.user)

        response = protected_view(request)

        self.assertEqual(response.status_code, 403)

    def test_inactive_membership_is_denied(self):
        membership = self.create_membership(
            self.org1,
            status=Membership.Status.INACTIVE,
        )

        request = self.make_request(
            user=self.user,
            membership=membership,
            organization=self.org1,
        )

        response = protected_view(request)

        self.assertEqual(response.status_code, 403)

    def test_membership_from_another_organization_is_denied(self):
        membership = self.create_membership(self.org1)

        request = self.make_request(
            user=self.user,
            membership=membership,
            organization=self.org2,
        )

        response = protected_view(request)

        self.assertEqual(response.status_code, 403)

    def test_disabled_django_user_is_denied(self):
        membership = self.create_membership(self.org1)

        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        request = self.make_request(
            user=self.user,
            membership=membership,
            organization=self.org1,
        )

        response = protected_view(request)

        self.assertEqual(response.status_code, 403)

    def test_superuser_without_membership_is_denied(self):
        superuser = User.objects.create_superuser(
            username="tenant-operator",
            email="operator@example.com",
            password="test-password",
        )

        request = self.make_request(user=superuser)

        response = protected_view(request)

        self.assertEqual(response.status_code, 403)
