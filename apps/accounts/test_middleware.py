from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, TestCase

from apps.accounts.middleware import (
    ACTIVE_ORGANIZATION_SESSION_KEY,
    TenantContextMiddleware,
)
from apps.accounts.models import Membership, Organization

User = get_user_model()


class TenantContextMiddlewareTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = TenantContextMiddleware(lambda request: HttpResponse("OK"))

        self.user = User.objects.create_user(
            username="harshal",
            password="test-password",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")

    def create_membership(self, organization, status=Membership.Status.ACTIVE):
        return Membership.objects.create(
            user=self.user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=status,
        )

    def make_request(self, user=None, session=None):
        request = self.factory.get("/")
        request.user = user or AnonymousUser()
        request.session = session if session is not None else {}
        return request

    def test_unauthenticated_user_has_no_organization_context(self):
        request = self.make_request()

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)

    def test_single_active_membership_is_selected_automatically(self):
        membership = self.create_membership(self.org1)
        request = self.make_request(user=self.user)

        self.middleware(request)

        self.assertEqual(request.organization, self.org1)
        self.assertEqual(request.membership, membership)
        self.assertEqual(
            request.session[ACTIVE_ORGANIZATION_SESSION_KEY],
            self.org1.pk,
        )

    def test_selected_organization_is_resolved_for_multiple_memberships(self):
        self.create_membership(self.org1)
        membership2 = self.create_membership(self.org2)

        request = self.make_request(
            user=self.user,
            session={
                ACTIVE_ORGANIZATION_SESSION_KEY: self.org2.pk,
            },
        )

        self.middleware(request)

        self.assertEqual(request.organization, self.org2)
        self.assertEqual(request.membership, membership2)

    def test_multiple_memberships_without_selection_do_not_guess(self):
        self.create_membership(self.org1)
        self.create_membership(self.org2)

        request = self.make_request(user=self.user)

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)

    def test_inactive_membership_cannot_be_selected(self):
        self.create_membership(
            self.org1,
            status=Membership.Status.INACTIVE,
        )

        request = self.make_request(
            user=self.user,
            session={
                ACTIVE_ORGANIZATION_SESSION_KEY: self.org1.pk,
            },
        )

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            request.session,
        )

    def test_superuser_without_membership_gets_no_organization(self):
        superuser = User.objects.create_superuser(
            username="operator",
            email="operator@example.com",
            password="test-password",
        )

        request = self.make_request(user=superuser)

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)

    def test_inactive_user_account_gets_no_organization(self):
        self.create_membership(self.org1)

        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        request = self.make_request(
            user=self.user,
            session={
                ACTIVE_ORGANIZATION_SESSION_KEY: self.org1.pk,
            },
        )

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            request.session,
        )

    def test_selection_of_unrelated_organization_is_rejected(self):
        self.create_membership(self.org1)
        self.create_membership(self.org2)

        another_user = User.objects.create_user(
            username="another-user",
            password="test-password",
        )

        unrelated_org = Organization.objects.create(name="Unrelated Organization")

        Membership.objects.create(
            user=another_user,
            organization=unrelated_org,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

        request = self.make_request(
            user=self.user,
            session={
                ACTIVE_ORGANIZATION_SESSION_KEY: unrelated_org.pk,
            },
        )

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            request.session,
        )

    def test_user_without_memberships_has_no_organization(self):
        request = self.make_request(
            user=self.user,
            session={
                ACTIVE_ORGANIZATION_SESSION_KEY: self.org1.pk,
            },
        )

        self.middleware(request)

        self.assertIsNone(request.organization)
        self.assertIsNone(request.membership)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            request.session,
        )
