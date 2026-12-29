from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.accounts.models import Membership, Organization, User
from apps.audits import urls
from apps.audits.models import Project, ProjectAssignment, ProjectType


class AuditsURLConfigTests(SimpleTestCase):
    def test_app_name(self):
        self.assertEqual(urls.app_name, "audits")

    def test_urlpatterns_are_empty(self):
        self.assertEqual(urls.urlpatterns, [])


class ProjectTypeModelTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Test Organization")

    def create_project_type(self, **kwargs):
        data = {
            "organization": self.organization,
            "name": "Internal Audit",
            "labels": {},
            "rating_scales": {},
            "testing_rounds": [],
        }
        data.update(kwargs)
        return ProjectType.objects.create(**data)

    def test_project_type_belongs_to_organization(self):
        project_type = self.create_project_type()

        self.assertEqual(project_type.organization, self.organization)
        self.assertEqual(
            self.organization.project_types.get(),
            project_type,
        )

    def test_same_name_is_allowed_in_different_organizations(self):
        another_organization = Organization.objects.create(name="Another Organization")

        self.create_project_type()

        another_type = self.create_project_type(
            organization=another_organization,
        )

        self.assertEqual(
            another_type.organization,
            another_organization,
        )

    def test_name_must_be_unique_within_organization(self):
        self.create_project_type()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_project_type()

    def test_custom_field_defs_has_empty_list_default(self):
        project_type = self.create_project_type()

        self.assertEqual(project_type.custom_field_defs, [])

        for field_name in ("labels", "rating_scales", "testing_rounds"):
            self.assertFalse(ProjectType._meta.get_field(field_name).has_default())

    def test_organization_cannot_be_deleted_while_referenced(self):
        self.create_project_type()

        with self.assertRaises(ProtectedError):
            self.organization.delete()


class ProjectModelTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Project Organization")

    def create_project_type(self, organization=None):
        return ProjectType.objects.create(
            organization=organization or self.organization,
            name="Internal Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

    def create_membership(self, organization=None, username="project-owner"):
        user = User.objects.create_user(
            username=username,
            password="test-password",
        )

        return Membership.objects.create(
            user=user,
            organization=organization or self.organization,
            role=Membership.Role.PROJECT_MANAGER,
        )

    def build_project(self, **kwargs):
        project_type = (
            kwargs.pop(
                "project_type",
                None,
            )
            or self.create_project_type()
        )

        data = {
            "organization": self.organization,
            "project_type": project_type,
            "name": "Internal Audit Project",
        }
        data.update(kwargs)

        return Project(**data)

    def test_valid_project_can_be_created(self):
        project = self.build_project()

        project.full_clean()
        project.save()

        self.assertEqual(project.status, Project.Status.PLANNING)
        self.assertEqual(project.custom_fields, {})
        self.assertIsNone(project.period_start)
        self.assertIsNone(project.period_end)

    def test_project_accepts_valid_dates_and_custom_fields(self):
        project = self.build_project(
            period_start=date(2026, 1, 1),
            period_end=date(2026, 12, 31),
            custom_fields={"department": "Finance"},
        )

        project.full_clean()
        project.save()

        self.assertEqual(project.custom_fields["department"], "Finance")

    def test_project_rejects_project_type_from_another_organization(self):
        another_organization = Organization.objects.create(name="Another Organization")
        foreign_type = self.create_project_type(
            organization=another_organization,
        )

        project = self.build_project(project_type=foreign_type)

        with self.assertRaises(ValidationError) as context:
            project.full_clean()

        self.assertIn("project_type", context.exception.message_dict)

    def test_project_rejects_creator_from_another_organization(self):
        another_organization = Organization.objects.create(name="Another Organization")
        foreign_membership = self.create_membership(
            organization=another_organization,
            username="foreign-owner",
        )

        project = self.build_project(created_by=foreign_membership)

        with self.assertRaises(ValidationError) as context:
            project.full_clean()

        self.assertIn("created_by", context.exception.message_dict)

    def test_project_rejects_end_date_before_start_date(self):
        project = self.build_project(
            period_start=date(2026, 12, 31),
            period_end=date(2026, 1, 1),
        )

        with self.assertRaises(ValidationError) as context:
            project.full_clean()

        self.assertIn("period_end", context.exception.message_dict)


class ProjectAssignmentModelTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Assignment Organization")

        self.user = User.objects.create_user(
            username="assigned-auditor",
            password="test-password",
        )

        self.assignee = Membership.objects.create(
            user=self.user,
            organization=self.organization,
            role=Membership.Role.AUDITOR,
        )

        self.assigner_user = User.objects.create_user(
            username="project-manager",
            password="test-password",
        )

        self.assigner = Membership.objects.create(
            user=self.assigner_user,
            organization=self.organization,
            role=Membership.Role.PROJECT_MANAGER,
        )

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
            name="Test Project",
            created_by=self.assigner,
        )

    def test_member_can_be_assigned_to_same_organization_project(self):
        assignment = ProjectAssignment(
            project=self.project,
            membership=self.assignee,
            assigned_by=self.assigner,
        )

        assignment.full_clean()
        assignment.save()

        self.assertEqual(
            self.project.assignments.get(),
            assignment,
        )

    def test_assigned_by_can_be_empty(self):
        assignment = ProjectAssignment(
            project=self.project,
            membership=self.assignee,
        )

        assignment.full_clean()
        assignment.save()

        self.assertIsNone(assignment.assigned_by)

    def test_member_from_another_organization_is_rejected(self):
        another_organization = Organization.objects.create(name="Another Organization")

        another_user = User.objects.create_user(
            username="foreign-auditor",
            password="test-password",
        )

        foreign_membership = Membership.objects.create(
            user=another_user,
            organization=another_organization,
            role=Membership.Role.AUDITOR,
        )

        assignment = ProjectAssignment(
            project=self.project,
            membership=foreign_membership,
        )

        with self.assertRaises(ValidationError) as context:
            assignment.full_clean()

        self.assertIn("membership", context.exception.message_dict)

    def test_assigner_from_another_organization_is_rejected(self):
        another_organization = Organization.objects.create(name="Another Organization")

        another_user = User.objects.create_user(
            username="foreign-manager",
            password="test-password",
        )

        foreign_assigner = Membership.objects.create(
            user=another_user,
            organization=another_organization,
            role=Membership.Role.PROJECT_MANAGER,
        )

        assignment = ProjectAssignment(
            project=self.project,
            membership=self.assignee,
            assigned_by=foreign_assigner,
        )

        with self.assertRaises(ValidationError) as context:
            assignment.full_clean()

        self.assertIn("assigned_by", context.exception.message_dict)

    def test_revoker_from_another_organization_is_rejected(self):
        another_organization = Organization.objects.create(name="Another Revoker Organization")

        another_user = User.objects.create_user(
            username="foreign-revoker",
            password="test-password",
        )

        foreign_revoker = Membership.objects.create(
            user=another_user,
            organization=another_organization,
            role=Membership.Role.ADMIN,
        )

        assignment = ProjectAssignment(
            project=self.project,
            membership=self.assignee,
            assigned_by=self.assigner,
            revoked_at=timezone.now(),
            revoked_by=foreign_revoker,
        )

        with self.assertRaises(ValidationError) as context:
            assignment.full_clean()

        self.assertIn("revoked_by", context.exception.message_dict)

    def test_duplicate_project_assignment_is_rejected(self):
        ProjectAssignment.objects.create(
            project=self.project,
            membership=self.assignee,
            assigned_by=self.assigner,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProjectAssignment.objects.create(
                    project=self.project,
                    membership=self.assignee,
                    assigned_by=self.assigner,
                )
