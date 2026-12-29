from datetime import date

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.test import TestCase

from apps.accounts.models import Membership, Organization, User
from apps.audits.models import Project, ProjectAssignment, ProjectType
from apps.audits.services import (
    assign_project_member,
    create_project,
    revoke_project_member,
)


class CreateProjectServiceTests(TestCase):
    pytestmark = pytest.mark.roles

    def setUp(self):
        self.organization = Organization.objects.create(name="Service Test Organization")

        self.project_type = ProjectType.objects.create(
            organization=self.organization,
            name="Internal Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        self.pm = self.create_membership(
            username="service-pm",
            role=Membership.Role.PROJECT_MANAGER,
        )

        self.admin = self.create_membership(
            username="service-admin",
            role=Membership.Role.ADMIN,
        )

        self.auditor = self.create_membership(
            username="service-auditor",
            role=Membership.Role.AUDITOR,
        )

    def create_membership(
        self,
        username,
        role,
        organization=None,
        user_active=True,
    ):
        user = User.objects.create_user(
            username=username,
            password="test-password",
            is_active=user_active,
        )

        return Membership.objects.create(
            user=user,
            organization=organization or self.organization,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def test_project_manager_creates_project_and_is_auto_assigned(self):
        project = create_project(
            actor_membership=self.pm,
            project_type=self.project_type,
            name="  Internal Audit Project  ",
        )

        assignment = ProjectAssignment.objects.get(project=project)

        self.assertEqual(project.name, "Internal Audit Project")
        self.assertEqual(project.organization, self.organization)
        self.assertEqual(project.project_type, self.project_type)
        self.assertEqual(project.created_by, self.pm)

        self.assertEqual(assignment.membership, self.pm)
        self.assertEqual(assignment.assigned_by, self.pm)

    def test_admin_can_create_project(self):
        project = create_project(
            actor_membership=self.admin,
            project_type=self.project_type,
            name="Admin Created Project",
        )

        self.assertTrue(Project.objects.filter(pk=project.pk).exists())

        # Only Project Managers receive automatic assignment.
        self.assertFalse(ProjectAssignment.objects.filter(project=project).exists())

    def test_auditor_cannot_create_project(self):
        with self.assertRaises(PermissionDenied):
            create_project(
                actor_membership=self.auditor,
                project_type=self.project_type,
                name="Unauthorized Project",
            )

        self.assertFalse(Project.objects.filter(name="Unauthorized Project").exists())

    def test_inactive_membership_cannot_create_project(self):
        Membership.objects.filter(pk=self.pm.pk).update(status=Membership.Status.INACTIVE)

        with self.assertRaises(PermissionDenied):
            create_project(
                actor_membership=self.pm,
                project_type=self.project_type,
                name="Inactive Member Project",
            )

        self.assertFalse(Project.objects.filter(name="Inactive Member Project").exists())

    def test_inactive_user_cannot_create_project(self):
        User.objects.filter(pk=self.pm.user_id).update(is_active=False)

        with self.assertRaises(PermissionDenied):
            create_project(
                actor_membership=self.pm,
                project_type=self.project_type,
                name="Inactive User Project",
            )

        self.assertFalse(Project.objects.filter(name="Inactive User Project").exists())

    def test_project_type_from_another_organization_is_rejected(self):
        another_organization = Organization.objects.create(name="Foreign Organization")

        foreign_type = ProjectType.objects.create(
            organization=another_organization,
            name="Foreign Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        with self.assertRaises(Http404):
            create_project(
                actor_membership=self.pm,
                project_type=foreign_type,
                name="Foreign Type Project",
            )

        self.assertFalse(Project.objects.filter(name="Foreign Type Project").exists())

    def test_blank_project_name_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_project(
                actor_membership=self.pm,
                project_type=self.project_type,
                name="   ",
            )

    def test_invalid_project_date_range_is_rejected(self):
        with self.assertRaises(ValidationError):
            create_project(
                actor_membership=self.pm,
                project_type=self.project_type,
                name="Invalid Date Project",
                period_start=date(2026, 12, 31),
                period_end=date(2026, 1, 1),
            )

        self.assertFalse(Project.objects.filter(name="Invalid Date Project").exists())

    def test_custom_fields_must_be_a_dictionary(self):
        with self.assertRaises(ValidationError):
            create_project(
                actor_membership=self.pm,
                project_type=self.project_type,
                name="Invalid Custom Fields Project",
                custom_fields=["not", "a", "dictionary"],
            )


class AssignProjectMemberServiceTests(TestCase):
    pytestmark = [pytest.mark.roles, pytest.mark.isolation]

    def setUp(self):
        self.organization = Organization.objects.create(name="Assignment Service Organization")

        self.project_type = ProjectType.objects.create(
            organization=self.organization,
            name="Internal Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        self.project = Project.objects.create(
            organization=self.organization,
            project_type=self.project_type,
            name="Service Test Project",
        )

        self.admin = self.create_membership(
            "assignment-admin",
            Membership.Role.ADMIN,
        )

        self.pm = self.create_membership(
            "assignment-pm",
            Membership.Role.PROJECT_MANAGER,
        )

        self.auditor = self.create_membership(
            "assignment-auditor",
            Membership.Role.AUDITOR,
        )

        self.viewer = self.create_membership(
            "assignment-viewer",
            Membership.Role.VIEWER,
        )

    def create_membership(
        self,
        username,
        role,
        organization=None,
        status=Membership.Status.ACTIVE,
        user_active=True,
    ):
        user = User.objects.create_user(
            username=username,
            password="test-password",
            is_active=user_active,
        )

        return Membership.objects.create(
            user=user,
            organization=organization or self.organization,
            role=role,
            status=status,
        )

    def test_admin_can_assign_auditor(self):
        assignment = assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        self.assertEqual(assignment.membership, self.auditor)
        self.assertEqual(assignment.assigned_by, self.admin)

    def test_project_manager_can_assign_viewer(self):
        ProjectAssignment.objects.create(
            project=self.project,
            membership=self.pm,
        )

        assignment = assign_project_member(
            actor_membership=self.pm,
            project=self.project,
            target_membership=self.viewer,
        )

        self.assertEqual(assignment.membership, self.viewer)
        self.assertEqual(assignment.assigned_by, self.pm)

    def test_auditor_cannot_assign_project_members(self):
        with self.assertRaises(PermissionDenied):
            assign_project_member(
                actor_membership=self.auditor,
                project=self.project,
                target_membership=self.viewer,
            )

    def test_viewer_cannot_assign_project_members(self):
        with self.assertRaises(PermissionDenied):
            assign_project_member(
                actor_membership=self.viewer,
                project=self.project,
                target_membership=self.auditor,
            )

    def test_business_user_cannot_assign_project_members(self):
        business_user = self.create_membership(
            "assignment-business-user",
            Membership.Role.BUSINESS_USER,
        )

        with self.assertRaises(PermissionDenied):
            assign_project_member(
                actor_membership=business_user,
                project=self.project,
                target_membership=self.auditor,
            )

    def test_inactive_actor_cannot_assign_project_members(self):
        Membership.objects.filter(pk=self.admin.pk).update(status=Membership.Status.INACTIVE)

        with self.assertRaises(PermissionDenied):
            assign_project_member(
                actor_membership=self.admin,
                project=self.project,
                target_membership=self.auditor,
            )

    def test_actor_cannot_assign_members_to_foreign_project(self):
        another_organization = Organization.objects.create(name="Foreign Project Organization")

        foreign_type = ProjectType.objects.create(
            organization=another_organization,
            name="Foreign Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        foreign_project = Project.objects.create(
            organization=another_organization,
            project_type=foreign_type,
            name="Foreign Project",
        )

        with self.assertRaises(Http404):
            assign_project_member(
                actor_membership=self.admin,
                project=foreign_project,
                target_membership=self.auditor,
            )

    def test_member_from_another_organization_is_rejected(self):
        another_organization = Organization.objects.create(name="Foreign Member Organization")

        foreign_member = self.create_membership(
            "foreign-member",
            Membership.Role.AUDITOR,
            organization=another_organization,
        )

        with self.assertRaises(Http404):
            assign_project_member(
                actor_membership=self.admin,
                project=self.project,
                target_membership=foreign_member,
            )

    def test_inactive_target_membership_is_rejected(self):
        inactive_member = self.create_membership(
            "inactive-member",
            Membership.Role.AUDITOR,
            status=Membership.Status.INACTIVE,
        )

        with self.assertRaises(ValidationError):
            assign_project_member(
                actor_membership=self.admin,
                project=self.project,
                target_membership=inactive_member,
            )

    def test_disabled_target_user_is_rejected(self):
        disabled_member = self.create_membership(
            "disabled-member",
            Membership.Role.AUDITOR,
            user_active=False,
        )

        with self.assertRaises(ValidationError):
            assign_project_member(
                actor_membership=self.admin,
                project=self.project,
                target_membership=disabled_member,
            )

    def test_admin_and_business_user_are_not_assignable_to_projects(self):
        admin_target = self.create_membership(
            "target-admin",
            Membership.Role.ADMIN,
        )

        business_target = self.create_membership(
            "target-business",
            Membership.Role.BUSINESS_USER,
        )

        for target in (admin_target, business_target):
            with self.subTest(role=target.role):
                with self.assertRaises(ValidationError):
                    assign_project_member(
                        actor_membership=self.admin,
                        project=self.project,
                        target_membership=target,
                    )

    def test_duplicate_assignment_is_rejected(self):
        assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        with self.assertRaises(ValidationError):
            assign_project_member(
                actor_membership=self.admin,
                project=self.project,
                target_membership=self.auditor,
            )

    def test_project_manager_cannot_assign_members_to_unassigned_project(self):
        with self.assertRaises(Http404):
            assign_project_member(
                actor_membership=self.pm,
                project=self.project,
                target_membership=self.viewer,
            )

        self.assertFalse(
            ProjectAssignment.objects.filter(
                project=self.project,
                membership=self.viewer,
            ).exists()
        )

    def test_admin_can_revoke_project_assignment(self):
        assignment = assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        revoked = revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        self.assertEqual(revoked.pk, assignment.pk)
        self.assertIsNotNone(revoked.revoked_at)
        self.assertEqual(revoked.revoked_by, self.admin)

    def test_project_manager_can_revoke_assignment(self):
        ProjectAssignment.objects.create(
            project=self.project,
            membership=self.pm,
        )

        assignment = assign_project_member(
            actor_membership=self.pm,
            project=self.project,
            target_membership=self.auditor,
        )

        revoked = revoke_project_member(
            actor_membership=self.pm,
            project=self.project,
            target_membership=self.auditor,
        )

        self.assertEqual(revoked.pk, assignment.pk)
        self.assertIsNotNone(revoked.revoked_at)
        self.assertEqual(revoked.revoked_by, self.pm)

    def test_revoked_assignment_can_be_created_again(self):
        original_assignment = assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        new_assignment = assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        original_assignment.refresh_from_db()

        assignments = ProjectAssignment.objects.filter(
            project=self.project,
            membership=self.auditor,
        )

        self.assertEqual(assignments.count(), 2)
        self.assertNotEqual(original_assignment.pk, new_assignment.pk)
        self.assertIsNotNone(original_assignment.revoked_at)
        self.assertIsNone(new_assignment.revoked_at)

    def test_admin_cannot_revoke_nonexistent_assignment(self):
        with self.assertRaises(Http404):
            revoke_project_member(
                actor_membership=self.admin,
                project=self.project,
                target_membership=self.auditor,
            )

    def test_project_manager_cannot_revoke_assignment_on_unassigned_project(self):
        with self.assertRaises(Http404):
            revoke_project_member(
                actor_membership=self.pm,
                project=self.project,
                target_membership=self.auditor,
            )

    def test_auditor_cannot_revoke_project_assignment(self):
        with self.assertRaises(PermissionDenied):
            revoke_project_member(
                actor_membership=self.auditor,
                project=self.project,
                target_membership=self.viewer,
            )

    def test_revocation_reason_is_preserved(self):
        assignment = assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
        )

        revoked = revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=self.auditor,
            reason="Member moved to another project",
        )

        self.assertEqual(
            revoked.revocation_reason,
            "Member moved to another project",
        )
        self.assertEqual(revoked.pk, assignment.pk)
