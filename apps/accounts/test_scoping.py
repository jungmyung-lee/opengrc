from django.contrib.auth import get_user_model
from django.http import Http404
from django.test import TestCase

from apps.accounts.models import Membership, Organization
from apps.accounts.scoping import (
    get_organization_scoped_object_or_404,
    organization_scoped_queryset,
)

User = get_user_model()


class OrganizationScopingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="scope-user",
            password="test-password",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")

        self.membership1 = self.create_membership(self.org1)
        self.membership2 = self.create_membership(self.org2)

    def create_membership(self, organization):
        return Membership.objects.create(
            user=self.user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

    def make_request(self, membership=None, organization=None, user=None):
        from types import SimpleNamespace

        return SimpleNamespace(
            user=user or self.user,
            membership=membership,
            organization=organization,
        )

    def test_queryset_returns_only_current_organization_records(self):
        request = self.make_request(
            membership=self.membership1,
            organization=self.org1,
        )

        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertQuerySetEqual(
            result.order_by("pk"),
            [self.membership1],
        )

    def test_missing_organization_context_returns_empty_queryset(self):
        request = self.make_request()

        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertFalse(result.exists())

    def test_mismatched_membership_and_organization_returns_empty_queryset(self):
        request = self.make_request(
            membership=self.membership1,
            organization=self.org2,
        )

        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertFalse(result.exists())

    def test_inactive_membership_returns_empty_queryset(self):
        Membership.objects.filter(pk=self.membership1.pk).update(status=Membership.Status.INACTIVE)

        request = self.make_request(
            membership=self.membership1,
            organization=self.org1,
        )

        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertFalse(result.exists())

    def test_inactive_user_returns_empty_queryset(self):
        self.user.is_active = False

        request = self.make_request(
            membership=self.membership1,
            organization=self.org1,
        )

        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertFalse(result.exists())

    def test_cross_organization_object_returns_404(self):
        request = self.make_request(
            membership=self.membership1,
            organization=self.org1,
        )

        with self.assertRaises(Http404):
            get_organization_scoped_object_or_404(
                request,
                Membership.objects.all(),
                pk=self.membership2.pk,
            )

    def test_superuser_without_membership_returns_empty_queryset(self):
        superuser = User.objects.create_superuser(
            username="scope-operator",
            email="operator@example.com",
            password="test-password",
        )

        request = self.make_request(
            user=superuser,
        )

        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertFalse(result.exists())

    def test_database_revocation_invalidates_stale_membership(self):
        request = self.make_request(
            membership=self.membership1,
            organization=self.org1,
        )

        # Revoke membership directly in the database.
        Membership.objects.filter(pk=self.membership1.pk).update(status=Membership.Status.INACTIVE)

        # The request still holds the old membership object.
        result = organization_scoped_queryset(
            request,
            Membership.objects.all(),
        )

        self.assertFalse(result.exists())
