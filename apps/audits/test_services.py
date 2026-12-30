from datetime import date

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.test import TestCase

from apps.accounts.models import Membership, Organization, User
from apps.audits import services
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


class ProjectTypeServiceTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="ProjectType Test Organization")

        user = User.objects.create_user(
            username="projecttype-admin",
            password="test-password",
        )

        self.admin = Membership.objects.create(
            user=user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

    def test_admin_can_create_project_type(self):
        project_type = services.create_project_type(
            actor_membership=self.admin,
            name="  Financial Audit  ",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        self.assertEqual(project_type.name, "Financial Audit")
        self.assertEqual(
            project_type.organization_id,
            self.organization.pk,
        )
        self.assertEqual(project_type.custom_field_defs, [])

    def create_member(self, username, role, organization=None, active=True):
        user = User.objects.create_user(
            username=username,
            password="test-password",
            is_active=active,
        )
        return Membership.objects.create(
            user=user,
            organization=organization or self.organization,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def test_project_manager_cannot_create_project_type(self):
        pm = self.create_member(
            "projecttype-pm",
            Membership.Role.PROJECT_MANAGER,
        )

        with self.assertRaises(PermissionDenied):
            services.create_project_type(
                actor_membership=pm,
                name="Unauthorized Type",
                labels={},
                rating_scales={},
                testing_rounds=[],
            )

    def test_inactive_membership_cannot_create_project_type(self):
        Membership.objects.filter(pk=self.admin.pk).update(status=Membership.Status.INACTIVE)

        with self.assertRaises(PermissionDenied):
            services.create_project_type(
                actor_membership=self.admin,
                name="Inactive Admin Type",
                labels={},
                rating_scales={},
                testing_rounds=[],
            )

    def test_duplicate_project_type_name_is_rejected(self):
        services.create_project_type(
            actor_membership=self.admin,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        with self.assertRaises(ValidationError):
            services.create_project_type(
                actor_membership=self.admin,
                name="Financial Audit",
                labels={},
                rating_scales={},
                testing_rounds=[],
            )

    def test_invalid_json_configuration_is_rejected(self):
        with self.assertRaises(ValidationError):
            services.create_project_type(
                actor_membership=self.admin,
                name="Invalid Type",
                labels={"invalid": object()},
                rating_scales={},
                testing_rounds=[],
            )

    def test_admin_can_list_own_project_types(self):
        first = services.create_project_type(
            actor_membership=self.admin,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )
        second = services.create_project_type(
            actor_membership=self.admin,
            name="Security Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        result = services.list_project_types(actor_membership=self.admin)

        self.assertEqual(
            set(result.values_list("pk", flat=True)),
            {first.pk, second.pk},
        )

    def test_business_user_cannot_list_project_types(self):
        business_user = self.create_member(
            "projecttype-business-user",
            Membership.Role.BUSINESS_USER,
        )

        with self.assertRaises(PermissionDenied):
            services.list_project_types(actor_membership=business_user)

    def test_project_type_from_another_organization_is_hidden(self):
        other_org = Organization.objects.create(name="Another Organization")
        other_admin = self.create_member(
            "another-org-admin",
            Membership.Role.ADMIN,
            organization=other_org,
        )

        other_type = services.create_project_type(
            actor_membership=other_admin,
            name="Confidential Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        with self.assertRaises(Http404):
            services.get_project_type(
                actor_membership=self.admin,
                project_type_id=other_type.pk,
            )

    def test_admin_can_update_project_type(self):
        project_type = services.create_project_type(
            actor_membership=self.admin,
            name="Old Name",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        updated = services.update_project_type(
            actor_membership=self.admin,
            project_type_id=project_type.pk,
            name="New Name",
        )

        self.assertEqual(updated.name, "New Name")

    def test_non_admin_cannot_update_project_type(self):
        project_type = services.create_project_type(
            actor_membership=self.admin,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        project_manager = self.create_member(
            "projecttype-update-pm",
            Membership.Role.PROJECT_MANAGER,
        )

        with self.assertRaises(PermissionDenied):
            services.update_project_type(
                actor_membership=project_manager,
                project_type_id=project_type.pk,
                name="Unauthorized Change",
            )

    def test_duplicate_project_type_name_rejected_on_update(self):
        first = services.create_project_type(
            actor_membership=self.admin,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )
        services.create_project_type(
            actor_membership=self.admin,
            name="Security Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        with self.assertRaises(ValidationError):
            services.update_project_type(
                actor_membership=self.admin,
                project_type_id=first.pk,
                name="Security Audit",
            )

    def test_update_rejects_unknown_fields(self):
        project_type = services.create_project_type(
            actor_membership=self.admin,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        with self.assertRaises(ValidationError):
            services.update_project_type(
                actor_membership=self.admin,
                project_type_id=project_type.pk,
                organization_id=999,
            )

    def test_update_rejects_invalid_json_configuration(self):
        project_type = services.create_project_type(
            actor_membership=self.admin,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        with self.assertRaises(ValidationError):
            services.update_project_type(
                actor_membership=self.admin,
                project_type_id=project_type.pk,
                labels={"invalid": object()},
            )


class ProjectQueryServiceTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Project Query Organization")

        admin_user = User.objects.create_user(
            username="project-query-admin",
            password="test-password",
        )

        self.admin = Membership.objects.create(
            user=admin_user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

        self.project_type = ProjectType.objects.create(
            organization=self.organization,
            name="Financial Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
            custom_field_defs=[],
        )

        self.project = services.create_project(
            actor_membership=self.admin,
            project_type=self.project_type,
            name="Financial Audit 2026",
        )

        self.second_project = services.create_project(
            actor_membership=self.admin,
            project_type=self.project_type,
            name="Security Audit 2026",
        )

    def create_member(self, username, role):
        user = User.objects.create_user(
            username=username,
            password="test-password",
        )

        return Membership.objects.create(
            user=user,
            organization=self.organization,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def assign(self, membership, project=None):
        return services.assign_project_member(
            actor_membership=self.admin,
            project=project or self.project,
            target_membership=membership,
        )

    def test_admin_can_list_all_organization_projects(self):
        projects = services.list_projects(
            actor_membership=self.admin,
        )

        self.assertEqual(
            set(projects.values_list("pk", flat=True)),
            {self.project.pk, self.second_project.pk},
        )

    def test_project_manager_only_sees_assigned_projects(self):
        manager = self.create_member(
            "project-query-manager",
            Membership.Role.PROJECT_MANAGER,
        )

        self.assign(manager, self.project)

        projects = services.list_projects(
            actor_membership=manager,
        )

        self.assertEqual(
            list(projects.values_list("pk", flat=True)),
            [self.project.pk],
        )

    def test_unassigned_project_is_hidden(self):
        manager = self.create_member(
            "project-query-unassigned",
            Membership.Role.PROJECT_MANAGER,
        )

        with self.assertRaises(Http404):
            services.get_project(
                actor_membership=manager,
                project_id=self.project.pk,
            )

    def test_assigned_project_manager_can_update_project(self):
        manager = self.create_member(
            "project-query-update",
            Membership.Role.PROJECT_MANAGER,
        )

        self.assign(manager)

        updated = services.update_project(
            actor_membership=manager,
            project_id=self.project.pk,
            name="Updated Financial Audit",
        )

        self.assertEqual(updated.name, "Updated Financial Audit")

    def test_project_manager_cannot_update_unassigned_project(self):
        manager = self.create_member(
            "project-query-no-update",
            Membership.Role.PROJECT_MANAGER,
        )

        with self.assertRaises(Http404):
            services.update_project(
                actor_membership=manager,
                project_id=self.project.pk,
                name="Unauthorized Update",
            )

    def test_auditor_cannot_update_project(self):
        auditor = self.create_member(
            "project-query-auditor",
            Membership.Role.AUDITOR,
        )

        self.assign(auditor)

        with self.assertRaises(PermissionDenied):
            services.update_project(
                actor_membership=auditor,
                project_id=self.project.pk,
                name="Unauthorized Update",
            )

    def test_update_rejects_invalid_custom_fields(self):
        with self.assertRaises(ValidationError):
            services.update_project(
                actor_membership=self.admin,
                project_id=self.project.pk,
                custom_fields=["not", "an", "object"],
            )

    def test_update_rejects_project_type_from_another_organization(self):
        other_organization = Organization.objects.create(
            name="Foreign Project Organization",
        )

        foreign_type = ProjectType.objects.create(
            organization=other_organization,
            name="Foreign Type",
            labels={},
            rating_scales={},
            testing_rounds=[],
            custom_field_defs=[],
        )

        with self.assertRaises(Http404):
            services.update_project(
                actor_membership=self.admin,
                project_id=self.project.pk,
                project_type=foreign_type,
            )

    def test_business_user_cannot_list_projects(self):
        business_user = self.create_member(
            "project-query-business",
            Membership.Role.BUSINESS_USER,
        )

        with self.assertRaises(PermissionDenied):
            services.list_projects(
                actor_membership=business_user,
            )

    def test_revoked_project_manager_cannot_see_project(self):
        manager = self.create_member(
            "project-query-revoked",
            Membership.Role.PROJECT_MANAGER,
        )

        assignment = self.assign(manager)

        services.revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=manager,
            assignment_id=assignment.pk,
            reason="Access removed",
        )

        with self.assertRaises(Http404):
            services.get_project(
                actor_membership=manager,
                project_id=self.project.pk,
            )

    def test_revoked_project_manager_cannot_update_project(self):
        manager = self.create_member(
            "project-query-revoked-update",
            Membership.Role.PROJECT_MANAGER,
        )

        assignment = self.assign(manager)

        services.revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=manager,
            assignment_id=assignment.pk,
            reason="Access removed",
        )

        with self.assertRaises(Http404):
            services.update_project(
                actor_membership=manager,
                project_id=self.project.pk,
                name="Unauthorized Update",
            )
