from types import SimpleNamespace

import pytest
from django.http import Http404
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Membership, Organization, User
from apps.audits.models import Project, ProjectAssignment, ProjectType
from apps.audits.scoping import (
    accessible_project_queryset,
    get_accessible_project_or_404,
)


class AccessibleProjectQuerysetTests(TestCase):
    pytestmark = [pytest.mark.roles, pytest.mark.isolation]

    def setUp(self):
        self.organization = Organization.objects.create(name="Organization One")
        self.other_organization = Organization.objects.create(name="Organization Two")

        self.project_type = self.create_project_type(
            self.organization,
            "Internal Audit",
        )
        self.other_project_type = self.create_project_type(
            self.other_organization,
            "Internal Audit",
        )

        self.assigned_project = self.create_project(
            self.organization,
            self.project_type,
            "Assigned Project",
        )

        self.unassigned_project = self.create_project(
            self.organization,
            self.project_type,
            "Unassigned Project",
        )

        self.foreign_project = self.create_project(
            self.other_organization,
            self.other_project_type,
            "Foreign Project",
        )

    def create_project_type(self, organization, name):
        return ProjectType.objects.create(
            organization=organization,
            name=name,
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

    def create_project(self, organization, project_type, name):
        return Project.objects.create(
            organization=organization,
            project_type=project_type,
            name=name,
        )

    def create_membership(self, role, organization=None, username=None):
        organization = organization or self.organization

        user = User.objects.create_user(
            username=username or f"user-{role}-{organization.pk}",
            password="test-password",
        )

        return Membership.objects.create(
            user=user,
            organization=organization,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def make_request(self, membership, organization=None):
        return SimpleNamespace(
            user=membership.user,
            membership=membership,
            organization=organization or membership.organization,
        )

    def assign_project(self, membership):
        return ProjectAssignment.objects.create(
            project=self.assigned_project,
            membership=membership,
        )

    def test_admin_sees_all_projects_in_active_organization(self):
        membership = self.create_membership(
            Membership.Role.ADMIN,
        )

        request = self.make_request(membership)

        result = accessible_project_queryset(request)

        self.assertSetEqual(
            set(result.values_list("pk", flat=True)),
            {
                self.assigned_project.pk,
                self.unassigned_project.pk,
            },
        )

    def test_project_manager_sees_assigned_projects_only(self):
        membership = self.create_membership(
            Membership.Role.PROJECT_MANAGER,
        )
        self.assign_project(membership)

        result = accessible_project_queryset(self.make_request(membership))

        self.assertQuerySetEqual(
            result.order_by("pk"),
            [self.assigned_project],
        )

    def test_auditor_sees_assigned_projects_only(self):
        membership = self.create_membership(
            Membership.Role.AUDITOR,
        )
        self.assign_project(membership)

        result = accessible_project_queryset(self.make_request(membership))

        self.assertQuerySetEqual(
            result.order_by("pk"),
            [self.assigned_project],
        )

    def test_viewer_sees_assigned_projects_only(self):
        membership = self.create_membership(
            Membership.Role.VIEWER,
        )
        self.assign_project(membership)

        result = accessible_project_queryset(self.make_request(membership))

        self.assertQuerySetEqual(
            result.order_by("pk"),
            [self.assigned_project],
        )

    def test_business_user_cannot_view_project_list(self):
        membership = self.create_membership(
            Membership.Role.BUSINESS_USER,
        )
        self.assign_project(membership)

        result = accessible_project_queryset(self.make_request(membership))

        self.assertFalse(result.exists())

    def test_inactive_membership_cannot_view_projects(self):
        membership = self.create_membership(
            Membership.Role.ADMIN,
        )

        request = self.make_request(membership)

        # Revoke the membership directly in the database.
        Membership.objects.filter(pk=membership.pk).update(status=Membership.Status.INACTIVE)

        # The request still holds the old membership object.
        result = accessible_project_queryset(request)

        self.assertFalse(result.exists())

    def test_mismatched_organization_context_returns_no_projects(self):
        membership = self.create_membership(
            Membership.Role.ADMIN,
        )

        request = self.make_request(
            membership,
            organization=self.other_organization,
        )

        result = accessible_project_queryset(request)

        self.assertFalse(result.exists())

    def test_admin_can_open_unassigned_project(self):
        membership = self.create_membership(
            Membership.Role.ADMIN,
        )

        project = get_accessible_project_or_404(
            self.make_request(membership),
            self.unassigned_project.pk,
        )

        self.assertEqual(project, self.unassigned_project)

    def test_assigned_auditor_can_open_project(self):
        membership = self.create_membership(
            Membership.Role.AUDITOR,
        )
        self.assign_project(membership)

        project = get_accessible_project_or_404(
            self.make_request(membership),
            self.assigned_project.pk,
        )

        self.assertEqual(project, self.assigned_project)

    def test_auditor_cannot_open_unassigned_project(self):
        membership = self.create_membership(
            Membership.Role.AUDITOR,
        )

        with self.assertRaises(Http404):
            get_accessible_project_or_404(
                self.make_request(membership),
                self.unassigned_project.pk,
            )

    def test_user_cannot_open_foreign_organization_project(self):
        membership = self.create_membership(
            Membership.Role.ADMIN,
        )

        with self.assertRaises(Http404):
            get_accessible_project_or_404(
                self.make_request(membership),
                self.foreign_project.pk,
            )

    def test_revoked_assignment_no_longer_grants_project_access(self):
        membership = self.create_membership(
            Membership.Role.AUDITOR,
        )

        assignment = self.assign_project(membership)

        assignment.revoked_at = timezone.now()
        assignment.save(update_fields=["revoked_at"])

        result = accessible_project_queryset(self.make_request(membership))

        self.assertFalse(result.filter(pk=self.assigned_project.pk).exists())

        with self.assertRaises(Http404):
            get_accessible_project_or_404(
                self.make_request(membership),
                self.assigned_project.pk,
            )
