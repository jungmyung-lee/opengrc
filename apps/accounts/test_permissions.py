from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from apps.accounts.models import Membership, Organization
from apps.accounts.permissions import can

User = get_user_model()


class PermissionTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Test Organization")

        self.user = User.objects.create_user(
            username="permission-user",
            password="test-password",
        )

    def make_request(
        self,
        role,
        status=Membership.Status.ACTIVE,
        organization=None,
    ):
        organization = organization or self.organization

        membership = Membership.objects.create(
            user=self.user,
            organization=organization,
            role=role,
            status=status,
        )

        request = SimpleNamespace(
            user=self.user,
            membership=membership,
            organization=organization,
        )

        return request, membership

    def test_anonymous_user_is_denied(self):
        request = SimpleNamespace(
            user=AnonymousUser(),
            membership=None,
            organization=None,
        )

        self.assertFalse(can(request, "manage_memberships"))

    def test_unknown_action_is_denied(self):
        request, _ = self.make_request(Membership.Role.ADMIN)

        self.assertFalse(can(request, "delete_entire_platform"))

    def test_inactive_membership_is_denied(self):
        request, _ = self.make_request(
            Membership.Role.ADMIN,
            status=Membership.Status.INACTIVE,
        )

        self.assertFalse(can(request, "manage_memberships"))

    def test_inactive_user_is_denied(self):
        request, _ = self.make_request(Membership.Role.ADMIN)

        self.user.is_active = False

        self.assertFalse(can(request, "manage_memberships"))

    def test_membership_from_another_organization_is_denied(self):
        request, _ = self.make_request(Membership.Role.ADMIN)

        another_org = Organization.objects.create(name="Another Organization")

        request.organization = another_org

        self.assertFalse(can(request, "manage_memberships"))

    def test_role_permission_matrix(self):
        expected_permissions = {
            Membership.Role.ADMIN: {
                "manage_users",
                "manage_organization_settings",
                "view_change_history",
                "manage_memberships",
                "manage_projects",
                "manage_project_types",
                "view_project_types",
                "view_projects",
                "create_projects",
                "assign_project_team",
                "plan_objectives",
                "manage_risks_controls",
                "upload_csv",
                "run_data_checks",
                "perform_tests",
                "upload_test_evidence",
                "write_issues",
                "review_issues",
                "approve_signoffs",
                "create_actions",
                "assign_action_owners",
                "verify_actions",
                "close_actions",
                "export_reports",
                "view_issues_actions",
                "reply_on_actions",
                "upload_action_evidence",
                "update_assigned_actions",
                "view_ai_run_log",
            },
            Membership.Role.PROJECT_MANAGER: {
                "view_projects",
                "view_project_types",
                "create_projects",
                "manage_projects",
                "assign_project_team",
                "plan_objectives",
                "manage_risks_controls",
                "upload_csv",
                "run_data_checks",
                "review_issues",
                "approve_signoffs",
                "create_actions",
                "assign_action_owners",
                "verify_actions",
                "close_actions",
                "export_reports",
                "view_issues_actions",
                "view_ai_run_log",
                "view_change_history",
            },
            Membership.Role.AUDITOR: {
                "view_projects",
                "view_project_types",
                "manage_risks_controls",
                "upload_csv",
                "run_data_checks",
                "perform_tests",
                "upload_test_evidence",
                "write_issues",
                "create_actions",
                "verify_actions",
                "close_actions",
                "export_reports",
                "view_issues_actions",
                "view_ai_run_log",
                "view_change_history",
            },
            Membership.Role.VIEWER: {
                "view_projects",
                "view_project_types",
                "export_reports",
                "view_issues_actions",
            },
            Membership.Role.BUSINESS_USER: set(),
        }

        all_actions = set().union(*expected_permissions.values())

        for index, (role, allowed_actions) in enumerate(expected_permissions.items()):
            with self.subTest(role=role):
                organization = Organization.objects.create(name=f"Test Organization {index}")

                request, _ = self.make_request(
                    role,
                    organization=organization,
                )

                for action in all_actions:
                    with self.subTest(action=action):
                        resource = None

                        if action == "approve_signoffs":
                            resource = SimpleNamespace(performed_by_id=request.membership.pk + 999)

                        self.assertEqual(
                            can(request, action, resource),
                            action in allowed_actions,
                            f"{role} permission mismatch for {action}",
                        )

    def test_admin_and_project_manager_cannot_approve_own_work(self):
        roles = [
            Membership.Role.ADMIN,
            Membership.Role.PROJECT_MANAGER,
        ]

        for index, role in enumerate(roles):
            with self.subTest(role=role):
                organization = Organization.objects.create(name=f"Approval Organization {index}")

                request, membership = self.make_request(
                    role,
                    organization=organization,
                )

                own_work = SimpleNamespace(performed_by_id=membership.pk)

                another_users_work = SimpleNamespace(performed_by_id=membership.pk + 999)

                self.assertFalse(can(request, "approve_signoffs", own_work))

                self.assertTrue(can(request, "approve_signoffs", another_users_work))

                self.assertFalse(can(request, "approve_signoffs"))

    def test_business_user_can_access_only_assigned_resources(self):
        request, membership = self.make_request(Membership.Role.BUSINESS_USER)

        assigned_resource = SimpleNamespace(assignee_id=membership.pk)

        another_resource = SimpleNamespace(assignee_id=membership.pk + 999)

        owned_actions = [
            "view_issues_actions",
            "reply_on_actions",
            "upload_action_evidence",
            "update_assigned_actions",
        ]

        for action in owned_actions:
            with self.subTest(action=action):
                self.assertTrue(can(request, action, assigned_resource))

                self.assertFalse(can(request, action, another_resource))

                self.assertFalse(can(request, action))
