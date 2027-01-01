from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.middleware import ACTIVE_ORGANIZATION_SESSION_KEY
from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
    Organization,
    User,
)
from apps.audits import services
from apps.audits.models import Project, ProjectAssignment, ProjectType


class HealthEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_health_endpoint_returns_ok(self):
        response = self.client.get(reverse("api:health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertEqual(response["Content-Type"], "application/json")

    def test_health_endpoint_rejects_post(self):
        response = self.client.post(reverse("api:health"))

        self.assertEqual(response.status_code, 405)


class CurrentUserEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.user = User.objects.create_user(
            username="api-user",
            email="api@example.com",
            password="test-password",
        )

        self.organization = Organization.objects.create(
            name="Organization One",
        )

    def create_membership(self, organization):
        return Membership.objects.create(
            user=self.user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

    def test_authenticated_user_can_retrieve_current_context(self):
        membership = self.create_membership(self.organization)

        self.client.force_login(self.user)

        response = self.client.get(reverse("api:me"))

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["user"],
            {
                "id": self.user.pk,
                "username": "api-user",
                "email": "api@example.com",
            },
        )

        self.assertEqual(
            response.data["memberships"],
            [
                {
                    "id": membership.pk,
                    "organization": {
                        "id": self.organization.pk,
                        "name": "Organization One",
                    },
                    "role": Membership.Role.ADMIN,
                }
            ],
        )

        self.assertEqual(
            response.data["active_organization"],
            {
                "id": self.organization.pk,
                "name": "Organization One",
                "membership_id": membership.pk,
                "role": Membership.Role.ADMIN,
            },
        )

    def test_multiple_memberships_without_selection_have_no_active_organization(self):
        self.create_membership(self.organization)

        second_organization = Organization.objects.create(
            name="Organization Two",
        )

        self.create_membership(second_organization)

        self.client.force_login(self.user)

        response = self.client.get(reverse("api:me"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["memberships"]), 2)
        self.assertIsNone(response.data["active_organization"])

    def test_inactive_memberships_are_not_returned(self):
        active_membership = self.create_membership(self.organization)

        another_organization = Organization.objects.create(
            name="Inactive Organization",
        )

        inactive_membership = Membership.objects.create(
            user=self.user,
            organization=another_organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.INACTIVE,
        )

        self.client.force_login(self.user)

        response = self.client.get(reverse("api:me"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["memberships"]), 1)
        self.assertEqual(
            response.data["memberships"][0]["id"],
            active_membership.pk,
        )
        self.assertNotEqual(
            response.data["memberships"][0]["id"],
            inactive_membership.pk,
        )

    def test_selected_organization_is_returned_as_active_context(self):
        self.create_membership(self.organization)

        second_organization = Organization.objects.create(
            name="Organization Two",
        )
        second_membership = self.create_membership(second_organization)

        self.client.force_login(self.user)

        session = self.client.session
        session[ACTIVE_ORGANIZATION_SESSION_KEY] = second_organization.pk
        session.save()

        response = self.client.get(reverse("api:me"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["active_organization"],
            {
                "id": second_organization.pk,
                "name": "Organization Two",
                "membership_id": second_membership.pk,
                "role": Membership.Role.ADMIN,
            },
        )

    def test_unauthenticated_user_gets_401(self):
        response = self.client.get(reverse("api:me"))

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["WWW-Authenticate"], "Session")

    def test_inactive_selected_membership_is_not_returned_as_active(self):
        membership = self.create_membership(self.organization)

        self.client.force_login(self.user)

        session = self.client.session
        session[ACTIVE_ORGANIZATION_SESSION_KEY] = self.organization.pk
        session.save()

        membership.status = Membership.Status.INACTIVE
        membership.save(update_fields=["status"])

        response = self.client.get(reverse("api:me"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["memberships"], [])
        self.assertIsNone(response.data["active_organization"])


class CSRFEndpointTests(TestCase):
    def test_csrf_endpoint_sets_cookie(self):
        client = APIClient(enforce_csrf_checks=True)

        response = client.get(reverse("api:csrf"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"detail": "CSRF cookie set."},
        )
        self.assertIn("csrftoken", response.cookies)

    def test_csrf_endpoint_rejects_post(self):
        client = APIClient(enforce_csrf_checks=True)

        # First obtain a valid CSRF cookie.
        client.get(reverse("api:csrf"))

        csrf_token = client.cookies["csrftoken"].value

        # Send POST with a valid CSRF token.
        response = client.post(
            reverse("api:csrf"),
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 405)

    def test_csrf_endpoint_rejects_post_without_token(self):
        client = APIClient(enforce_csrf_checks=True)

        response = client.post(reverse("api:csrf"))

        self.assertEqual(response.status_code, 403)


class LoginEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

        self.user = User.objects.create_user(
            username="login-user",
            email="login@example.com",
            password="correct-password",
        )

        self.url = reverse("api:login")

    def get_csrf_token(self):
        response = self.client.get(reverse("api:csrf"))

        self.assertEqual(response.status_code, 200)

        return self.client.cookies["csrftoken"].value

    def test_valid_credentials_create_authenticated_session(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {
                "username": "login-user",
                "password": "correct-password",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"detail": "Login successful."},
        )

        self.assertEqual(
            self.client.session["_auth_user_id"],
            str(self.user.pk),
        )

        self.assertTrue(self.client.cookies["sessionid"]["httponly"])

    def test_invalid_password_is_rejected(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {
                "username": "login-user",
                "password": "wrong-password",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json(),
            {"detail": "Invalid username or password."},
        )

        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_user_cannot_login(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {
                "username": "login-user",
                "password": "correct-password",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 401)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_requires_csrf_token(self):
        response = self.client.post(
            self.url,
            {
                "username": "login-user",
                "password": "correct-password",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_rejects_get_request(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)


class LogoutEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

        self.user = get_user_model().objects.create_user(
            username="logout-user",
            password="test-password",
        )

        self.url = reverse("api:logout")

    def get_csrf_token(self):
        response = self.client.get(reverse("api:csrf"))

        self.assertEqual(response.status_code, 200)

        return self.client.cookies["csrftoken"].value

    def test_authenticated_user_can_logout(self):
        self.client.force_login(self.user)
        csrf_token = self.get_csrf_token()

        self.assertIn("_auth_user_id", self.client.session)

        response = self.client.post(
            self.url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"detail": "Logout successful."},
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_csrf_token(self):
        self.client.force_login(self.user)

        response = self.client.post(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("_auth_user_id", self.client.session)

    def test_logout_rejects_get_request(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)

    def test_unauthenticated_logout_is_idempotent(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"detail": "Logout successful."},
        )


class OrganizationSwitchEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)

        self.user = User.objects.create_user(
            username="switch-user",
            password="test-password",
        )

        self.other_user = User.objects.create_user(
            username="other-user",
            password="test-password",
        )

        self.org1 = Organization.objects.create(name="Organization One")
        self.org2 = Organization.objects.create(name="Organization Two")
        self.org3 = Organization.objects.create(name="Organization Three")
        self.org4 = Organization.objects.create(name="Inactive Organization")

        self.membership1 = self.create_membership(self.user, self.org1)
        self.membership2 = self.create_membership(self.user, self.org2)

        self.foreign_membership = self.create_membership(
            self.other_user,
            self.org3,
        )

        self.inactive_membership = self.create_membership(
            self.user,
            self.org4,
            status=Membership.Status.INACTIVE,
        )

        self.client.force_login(self.user)
        self.url = reverse("api:switch-organization")

    def create_membership(self, user, organization, status=Membership.Status.ACTIVE):
        return Membership.objects.create(
            user=user,
            organization=organization,
            role=Membership.Role.ADMIN,
            status=status,
        )

    def get_csrf_token(self):
        response = self.client.get(reverse("api:csrf"))

        self.assertEqual(response.status_code, 200)

        return self.client.cookies["csrftoken"].value

    def test_user_can_switch_to_another_active_organization(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {"organization_id": self.org2.pk},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["active_organization"],
            {
                "id": self.org2.pk,
                "name": "Organization Two",
                "membership_id": self.membership2.pk,
                "role": Membership.Role.ADMIN,
            },
        )

        self.assertEqual(
            self.client.session[ACTIVE_ORGANIZATION_SESSION_KEY],
            self.org2.pk,
        )

        # Verify that middleware resolves the new selection on the next request.
        me_response = self.client.get(reverse("api:me"))

        self.assertEqual(me_response.status_code, 200)
        self.assertEqual(
            me_response.data["active_organization"]["id"],
            self.org2.pk,
        )

    def test_user_cannot_switch_to_another_users_organization(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {"organization_id": self.org3.pk},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            self.client.session,
        )

    def test_user_cannot_switch_to_inactive_membership(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {"organization_id": self.org4.pk},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 404)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            self.client.session,
        )

    def test_invalid_organization_id_returns_400(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {"organization_id": "invalid"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 400)

    def test_missing_organization_id_returns_400(self):
        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.url,
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_user_cannot_switch_organization(self):
        client = APIClient(enforce_csrf_checks=True)
        client.get(reverse("api:csrf"))
        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            self.url,
            {"organization_id": self.org2.pk},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 401)

    def test_organization_switch_requires_csrf_token(self):
        response = self.client.post(
            self.url,
            {"organization_id": self.org2.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn(
            ACTIVE_ORGANIZATION_SESSION_KEY,
            self.client.session,
        )

    def test_organization_switch_rejects_get(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)


class ProjectTypeAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.organization = Organization.objects.create(
            name="ProjectType API Organization",
        )

        self.user = User.objects.create_user(
            username="projecttype-api-admin",
            password="test-password",
        )

        self.membership = Membership.objects.create(
            user=self.user,
            organization=self.organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

        self.client.force_login(self.user)

        self.list_url = reverse("api:project-type-list")

    def create_project_type(self, organization=None, name="Financial Audit"):
        return ProjectType.objects.create(
            organization=organization or self.organization,
            name=name,
            labels={},
            rating_scales={},
            testing_rounds=[],
            custom_field_defs=[],
        )

    def test_admin_can_list_project_types(self):
        project_type = self.create_project_type()

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], project_type.pk)

    def test_admin_can_create_project_type(self):
        response = self.client.post(
            self.list_url,
            {
                "name": "Security Audit",
                "labels": {},
                "rating_scales": {},
                "testing_rounds": [],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Security Audit")
        self.assertEqual(response.data["custom_field_defs"], [])

        project_type = ProjectType.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            project_type.organization_id,
            self.organization.pk,
        )

    def test_admin_can_retrieve_project_type(self):
        project_type = self.create_project_type()

        response = self.client.get(
            reverse(
                "api:project-type-detail",
                kwargs={"project_type_id": project_type.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Financial Audit")

    def test_admin_can_update_project_type(self):
        project_type = self.create_project_type()

        response = self.client.patch(
            reverse(
                "api:project-type-detail",
                kwargs={"project_type_id": project_type.pk},
            ),
            {"name": "Updated Financial Audit"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Updated Financial Audit")

    def test_project_manager_can_view_but_cannot_create(self):
        manager = User.objects.create_user(
            username="projecttype-api-manager",
            password="test-password",
        )

        Membership.objects.create(
            user=manager,
            organization=self.organization,
            role=Membership.Role.PROJECT_MANAGER,
            status=Membership.Status.ACTIVE,
        )

        client = APIClient()
        client.force_login(manager)

        get_response = client.get(self.list_url)

        self.assertEqual(get_response.status_code, 200)

        post_response = client.post(
            self.list_url,
            {
                "name": "Unauthorized Audit",
                "labels": {},
                "rating_scales": {},
                "testing_rounds": [],
            },
            format="json",
        )

        self.assertEqual(post_response.status_code, 403)

    def test_business_user_cannot_view_project_types(self):
        business_user = User.objects.create_user(
            username="projecttype-api-business",
            password="test-password",
        )

        Membership.objects.create(
            user=business_user,
            organization=self.organization,
            role=Membership.Role.BUSINESS_USER,
            status=Membership.Status.ACTIVE,
        )

        client = APIClient()
        client.force_login(business_user)

        response = client.get(self.list_url)

        self.assertEqual(response.status_code, 403)

    def test_project_type_from_another_organization_returns_404(self):
        other_organization = Organization.objects.create(
            name="Another API Organization",
        )

        foreign_type = self.create_project_type(
            organization=other_organization,
            name="Foreign Audit",
        )

        response = self.client.get(
            reverse(
                "api:project-type-detail",
                kwargs={"project_type_id": foreign_type.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_create_rejects_organization_override(self):
        other_organization = Organization.objects.create(
            name="Unauthorized Organization",
        )

        response = self.client.post(
            self.list_url,
            {
                "name": "Invalid Audit",
                "labels": {},
                "rating_scales": {},
                "testing_rounds": [],
                "organization": other_organization.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ProjectType.objects.filter(name="Invalid Audit").exists())

    def test_unauthenticated_user_cannot_list_project_types(self):
        client = APIClient()

        response = client.get(self.list_url)

        self.assertEqual(response.status_code, 401)


class ProjectAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.organization = Organization.objects.create(
            name="Project API Organization",
        )

        self.user = User.objects.create_user(
            username="project-api-admin",
            password="test-password",
        )

        self.membership = Membership.objects.create(
            user=self.user,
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

        self.client.force_login(self.user)

        self.list_url = reverse("api:project-list")

    def create_project(self, name="Financial Audit 2026"):
        return services.create_project(
            actor_membership=self.membership,
            project_type=self.project_type,
            name=name,
        )

    def test_admin_can_list_projects(self):
        project = self.create_project()

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], project.pk)

    def test_admin_can_create_project(self):
        response = self.client.post(
            self.list_url,
            {
                "name": "Security Audit",
                "project_type": self.project_type.pk,
                "status": "planning",
                "custom_fields": {},
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Security Audit")
        self.assertEqual(
            response.data["project_type"],
            self.project_type.pk,
        )

        project = Project.objects.get(pk=response.data["id"])
        self.assertEqual(project.organization_id, self.organization.pk)
        self.assertEqual(project.created_by_id, self.membership.pk)

    def test_admin_can_retrieve_project(self):
        project = self.create_project()

        response = self.client.get(
            reverse(
                "api:project-detail",
                kwargs={"project_id": project.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], project.name)

    def test_admin_can_update_project(self):
        project = self.create_project()

        response = self.client.patch(
            reverse(
                "api:project-detail",
                kwargs={"project_id": project.pk},
            ),
            {"name": "Updated Financial Audit"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Updated Financial Audit")

    def test_admin_can_update_project_type(self):
        project = self.create_project()

        new_project_type = ProjectType.objects.create(
            organization=self.organization,
            name="Security Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
            custom_field_defs=[],
        )

        response = self.client.patch(
            reverse(
                "api:project-detail",
                kwargs={"project_id": project.pk},
            ),
            {
                "project_type": new_project_type.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["project_type"],
            new_project_type.pk,
        )

        project.refresh_from_db()
        self.assertEqual(
            project.project_type_id,
            new_project_type.pk,
        )

    def test_project_from_another_organization_returns_404(self):
        other_organization = Organization.objects.create(
            name="Foreign Project Organization",
        )

        other_type = ProjectType.objects.create(
            organization=other_organization,
            name="Foreign Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
        )

        foreign_project = Project.objects.create(
            organization=other_organization,
            project_type=other_type,
            name="Foreign Project",
        )

        response = self.client.get(
            reverse(
                "api:project-detail",
                kwargs={"project_id": foreign_project.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_project_creation_rejects_organization_override(self):
        other_organization = Organization.objects.create(
            name="Unauthorized Organization",
        )

        response = self.client.post(
            self.list_url,
            {
                "name": "Invalid Project",
                "project_type": self.project_type.pk,
                "organization": other_organization.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Project.objects.filter(name="Invalid Project").exists())

    def test_business_user_cannot_list_projects(self):
        business_user = User.objects.create_user(
            username="project-api-business",
            password="test-password",
        )

        Membership.objects.create(
            user=business_user,
            organization=self.organization,
            role=Membership.Role.BUSINESS_USER,
            status=Membership.Status.ACTIVE,
        )

        client = APIClient()
        client.force_login(business_user)

        response = client.get(self.list_url)

        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_user_cannot_list_projects(self):
        client = APIClient()

        response = client.get(self.list_url)

        self.assertEqual(response.status_code, 401)

    def test_create_project_rejects_foreign_project_type(self):
        other_organization = Organization.objects.create(
            name="Foreign Project Type Organization",
        )

        foreign_type = ProjectType.objects.create(
            organization=other_organization,
            name="Foreign Audit",
            labels={},
            rating_scales={},
            testing_rounds=[],
            custom_field_defs=[],
        )

        response = self.client.post(
            self.list_url,
            {
                "name": "Invalid Project",
                "project_type": foreign_type.pk,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Project.objects.filter(name="Invalid Project").exists())


class ProjectAssignmentAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.organization = Organization.objects.create(
            name="Assignment API Organization",
        )

        admin_user = User.objects.create_user(
            username="assignment-api-admin",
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
        )

        self.project = services.create_project(
            actor_membership=self.admin,
            project_type=self.project_type,
            name="Financial Audit 2026",
        )

        self.client.force_login(admin_user)

    def create_member(self, username, role, organization=None):
        user = User.objects.create_user(
            username=username,
            password="test-password",
        )

        return Membership.objects.create(
            user=user,
            organization=organization or self.organization,
            role=role,
            status=Membership.Status.ACTIVE,
        )

    def assignment_url(self):
        return reverse(
            "api:project-assignment-list",
            kwargs={"project_id": self.project.pk},
        )

    def revoke_url(self, assignment):
        return reverse(
            "api:project-assignment-revoke",
            kwargs={
                "project_id": self.project.pk,
                "assignment_id": assignment.pk,
            },
        )

    def assign_member(self, membership):
        return services.assign_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=membership,
        )

    def test_admin_can_assign_project_member(self):
        auditor = self.create_member(
            "assignment-api-auditor",
            Membership.Role.AUDITOR,
        )

        response = self.client.post(
            self.assignment_url(),
            {"membership_id": auditor.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["membership_id"], auditor.pk)
        self.assertEqual(response.data["member_username"], "assignment-api-auditor")
        self.assertIsNone(response.data["revoked_at"])

    def test_admin_can_list_assignment_history(self):
        auditor = self.create_member(
            "assignment-api-list",
            Membership.Role.AUDITOR,
        )

        assignment = self.assign_member(auditor)

        response = self.client.get(self.assignment_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], assignment.pk)

    def test_admin_can_revoke_assignment(self):
        auditor = self.create_member(
            "assignment-api-revoke",
            Membership.Role.AUDITOR,
        )

        assignment = self.assign_member(auditor)

        response = self.client.post(
            self.revoke_url(assignment),
            {"reason": "Audit team responsibilities changed."},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.data["revoked_at"])
        self.assertEqual(
            response.data["revocation_reason"],
            "Audit team responsibilities changed.",
        )
        self.assertEqual(
            response.data["revoked_by_membership_id"],
            self.admin.pk,
        )

        # The record remains in the database.
        self.assertTrue(ProjectAssignment.objects.filter(pk=assignment.pk).exists())

    def test_revoked_assignment_history_is_preserved_in_list(self):
        auditor = self.create_member(
            "assignment-api-history",
            Membership.Role.AUDITOR,
        )

        assignment = self.assign_member(auditor)

        services.revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=auditor,
            assignment_id=assignment.pk,
            reason="Test revocation",
        )

        response = self.client.get(self.assignment_url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertIsNotNone(response.data[0]["revoked_at"])

    def test_old_assignment_id_cannot_revoke_new_assignment(self):
        auditor = self.create_member(
            "assignment-api-reassignment",
            Membership.Role.AUDITOR,
        )

        old_assignment = self.assign_member(auditor)

        services.revoke_project_member(
            actor_membership=self.admin,
            project=self.project,
            target_membership=auditor,
            assignment_id=old_assignment.pk,
            reason="First assignment ended",
        )

        new_assignment = self.assign_member(auditor)

        response = self.client.post(
            self.revoke_url(old_assignment),
            {"reason": "Attempt to revoke old assignment"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

        old_assignment.refresh_from_db()
        new_assignment.refresh_from_db()

        self.assertIsNotNone(old_assignment.revoked_at)
        self.assertIsNone(new_assignment.revoked_at)

    def test_project_manager_can_assign_members_to_assigned_project(self):
        manager = self.create_member(
            "assignment-api-manager",
            Membership.Role.PROJECT_MANAGER,
        )

        self.assign_member(manager)

        auditor = self.create_member(
            "assignment-api-manager-target",
            Membership.Role.AUDITOR,
        )

        client = APIClient()
        client.force_login(manager.user)

        response = client.post(
            self.assignment_url(),
            {"membership_id": auditor.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 201)

    def test_unassigned_project_manager_cannot_assign_members(self):
        manager = self.create_member(
            "assignment-api-unassigned-manager",
            Membership.Role.PROJECT_MANAGER,
        )

        auditor = self.create_member(
            "assignment-api-unassigned-target",
            Membership.Role.AUDITOR,
        )

        client = APIClient()
        client.force_login(manager.user)

        response = client.post(
            self.assignment_url(),
            {"membership_id": auditor.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_auditor_cannot_assign_members(self):
        auditor = self.create_member(
            "assignment-api-auditor-actor",
            Membership.Role.AUDITOR,
        )

        self.assign_member(auditor)

        another_auditor = self.create_member(
            "assignment-api-auditor-target",
            Membership.Role.AUDITOR,
        )

        client = APIClient()
        client.force_login(auditor.user)

        response = client.post(
            self.assignment_url(),
            {"membership_id": another_auditor.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_member_from_another_organization_cannot_be_assigned(self):
        other_organization = Organization.objects.create(
            name="Foreign Assignment Organization",
        )

        foreign_member = self.create_member(
            "assignment-api-foreign",
            Membership.Role.AUDITOR,
            organization=other_organization,
        )

        response = self.client.post(
            self.assignment_url(),
            {"membership_id": foreign_member.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_duplicate_active_assignment_is_rejected(self):
        auditor = self.create_member(
            "assignment-api-duplicate",
            Membership.Role.AUDITOR,
        )

        self.assign_member(auditor)

        response = self.client.post(
            self.assignment_url(),
            {"membership_id": auditor.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_user_cannot_list_assignments(self):
        client = APIClient()

        response = client.get(self.assignment_url())

        self.assertEqual(response.status_code, 401)


class MembershipAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.organization = Organization.objects.create(
            name="Membership API Organization",
        )

        self.admin = User.objects.create_user(
            username="membership-admin",
            email="admin@example.com",
            password="test-password",
        )

        self.admin_membership = Membership.objects.create(
            user=self.admin,
            organization=self.organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

        self.member = User.objects.create_user(
            username="membership-user",
            email="member@example.com",
            password="test-password",
        )

        self.member_membership = Membership.objects.create(
            user=self.member,
            organization=self.organization,
            role=Membership.Role.AUDITOR,
            status=Membership.Status.ACTIVE,
        )

        self.client.force_login(self.admin)

    def deactivate_current_admin(self):
        """Deactivate the logged-in Admin while preserving another active Admin."""

        second_admin = User.objects.create_user(
            username="second-membership-admin",
            password="test-password",
        )

        Membership.objects.create(
            user=second_admin,
            organization=self.organization,
            role=Membership.Role.ADMIN,
            status=Membership.Status.ACTIVE,
        )

        # Establish the active organization context before deactivation.
        response = self.client.get(reverse("api:member-list"))
        self.assertEqual(response.status_code, 200)

        # Simulate another Admin deactivating the current Admin.
        Membership.objects.filter(
            pk=self.admin_membership.pk,
        ).update(status=Membership.Status.INACTIVE)

    def test_inactive_admin_cannot_change_member_role(self):
        self.deactivate_current_admin()

        response = self.client.patch(
            self.member_url(self.member_membership.pk),
            {
                "role": Membership.Role.VIEWER,
                "reason": "Test inactive admin access",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_inactive_admin_cannot_change_member_status(self):
        self.deactivate_current_admin()

        response = self.client.patch(
            reverse(
                "api:member-status-update",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {
                "status": Membership.Status.INACTIVE,
                "reason": "Test inactive admin access",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_inactive_admin_cannot_rehire_member(self):
        self.member_membership.status = Membership.Status.LEAVER
        self.member_membership.save(update_fields=["status"])

        self.deactivate_current_admin()

        response = self.client.post(
            reverse(
                "api:member-rehire",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {"reason": "Test inactive admin access"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def member_url(self, membership_id):
        return reverse(
            "api:member-role-update",
            kwargs={"membership_id": membership_id},
        )

    def test_admin_can_list_all_membership_statuses(self):
        inactive_user = User.objects.create_user(username="inactive-member")
        leaver_user = User.objects.create_user(username="leaver-member")

        inactive_membership = Membership.objects.create(
            user=inactive_user,
            organization=self.organization,
            role=Membership.Role.VIEWER,
            status=Membership.Status.INACTIVE,
        )

        leaver_membership = Membership.objects.create(
            user=leaver_user,
            organization=self.organization,
            role=Membership.Role.BUSINESS_USER,
            status=Membership.Status.LEAVER,
        )

        response = self.client.get(reverse("api:member-list"))

        self.assertEqual(response.status_code, 200)

        member_data = next(
            item
            for item in response.data
            if item["id"] == self.member_membership.pk
        )

        self.assertEqual(member_data["user_id"], self.member.pk)
        self.assertEqual(
            member_data["organization_id"],
            self.organization.pk,
        )
        self.assertEqual(member_data["username"], "membership-user")
        self.assertEqual(member_data["name"], "membership-user")
        self.assertEqual(member_data["email"], "member@example.com")

        returned_ids = {item["id"] for item in response.data}

        self.assertEqual(
            returned_ids,
            {
                self.admin_membership.pk,
                self.member_membership.pk,
                inactive_membership.pk,
                leaver_membership.pk,
            },
        )

    def test_non_admin_cannot_list_members(self):
        client = APIClient()
        client.force_login(self.member)

        response = client.get(reverse("api:member-list"))

        self.assertEqual(response.status_code, 403)

    def test_admin_can_change_member_role(self):
        response = self.client.patch(
            self.member_url(self.member_membership.pk),
            {
                "role": Membership.Role.PROJECT_MANAGER,
                "reason": "Responsibilities changed",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["role"],
            Membership.Role.PROJECT_MANAGER,
        )

        self.member_membership.refresh_from_db()

        self.assertEqual(
            self.member_membership.role,
            Membership.Role.PROJECT_MANAGER,
        )

        self.assertTrue(
            MembershipRoleHistory.objects.filter(
                membership=self.member_membership,
                old_role=Membership.Role.AUDITOR,
                new_role=Membership.Role.PROJECT_MANAGER,
            ).exists()
        )

    def test_admin_can_change_member_status(self):
        response = self.client.patch(
            reverse(
                "api:member-status-update",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {
                "status": Membership.Status.INACTIVE,
                "reason": "Temporary access suspension",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["status"],
            Membership.Status.INACTIVE,
        )

        self.member_membership.refresh_from_db()

        self.assertEqual(
            self.member_membership.status,
            Membership.Status.INACTIVE,
        )

    def test_admin_can_rehire_leaver(self):
        self.member_membership.status = Membership.Status.LEAVER
        self.member_membership.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "api:member-rehire",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {"reason": "Returning to the organization"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["status"],
            Membership.Status.ACTIVE,
        )

        self.member_membership.refresh_from_db()

        self.assertEqual(
            self.member_membership.status,
            Membership.Status.ACTIVE,
        )

    def test_ordinary_status_update_cannot_reactivate_leaver(self):
        self.member_membership.status = Membership.Status.LEAVER
        self.member_membership.save(update_fields=["status"])

        response = self.client.patch(
            reverse(
                "api:member-status-update",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {
                "status": Membership.Status.ACTIVE,
                "reason": "Returning",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_cross_organization_member_returns_404(self):
        other_organization = Organization.objects.create(
            name="Another Organization",
        )

        foreign_user = User.objects.create_user(
            username="foreign-member",
        )

        foreign_membership = Membership.objects.create(
            user=foreign_user,
            organization=other_organization,
            role=Membership.Role.AUDITOR,
            status=Membership.Status.ACTIVE,
        )

        response = self.client.patch(
            self.member_url(foreign_membership.pk),
            {
                "role": Membership.Role.VIEWER,
                "reason": "Test",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 404)

    def test_role_update_rejects_missing_reason(self):
        response = self.client.patch(
            self.member_url(self.member_membership.pk),
            {"role": Membership.Role.VIEWER},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_role_update_rejects_unknown_fields(self):
        response = self.client.patch(
            self.member_url(self.member_membership.pk),
            {
                "role": Membership.Role.VIEWER,
                "reason": "Role change",
                "organization_id": 999,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_user_cannot_list_members(self):
        client = APIClient()

        response = client.get(reverse("api:member-list"))

        self.assertEqual(response.status_code, 401)

    def test_admin_can_view_combined_membership_history(self):
        self.client.patch(
            self.member_url(self.member_membership.pk),
            {
                "role": Membership.Role.PROJECT_MANAGER,
                "reason": "Role change",
            },
            format="json",
        )

        self.client.patch(
            reverse(
                "api:member-status-update",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {
                "status": Membership.Status.INACTIVE,
                "reason": "Status change",
            },
            format="json",
        )

        response = self.client.get(
            reverse(
                "api:member-history",
                kwargs={"membership_id": self.member_membership.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

        self.assertEqual(
            {entry["type"] for entry in response.data},
            {"role", "status"},
        )

    def test_non_admin_cannot_change_member_role(self):
        client = APIClient()
        client.force_login(self.member)

        response = client.patch(
            self.member_url(self.admin_membership.pk),
            {
                "role": Membership.Role.VIEWER,
                "reason": "Unauthorized change",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_non_admin_cannot_change_member_status(self):
        client = APIClient()
        client.force_login(self.member)

        response = client.patch(
            reverse(
                "api:member-status-update",
                kwargs={"membership_id": self.admin_membership.pk},
            ),
            {
                "status": Membership.Status.INACTIVE,
                "reason": "Unauthorized change",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_non_admin_cannot_view_membership_history(self):
        client = APIClient()
        client.force_login(self.member)

        response = client.get(
            reverse(
                "api:member-history",
                kwargs={"membership_id": self.member_membership.pk},
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_non_admin_cannot_rehire_member(self):
        leaver_user = User.objects.create_user(
            username="leaver-user",
            email="leaver@example.com",
        )

        leaver_membership = Membership.objects.create(
            user=leaver_user,
            organization=self.organization,
            role=Membership.Role.AUDITOR,
            status=Membership.Status.LEAVER,
        )

        client = APIClient()
        client.force_login(self.member)

        response = client.post(
            reverse(
                "api:member-rehire",
                kwargs={"membership_id": leaver_membership.pk},
            ),
            {"reason": "Unauthorized rehire"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_rehire_creates_status_history(self):
        self.member_membership.status = Membership.Status.LEAVER
        self.member_membership.save(update_fields=["status"])

        response = self.client.post(
            reverse(
                "api:member-rehire",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {"reason": "Returning to the organization"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        history = MembershipStatusHistory.objects.get(
            membership=self.member_membership,
        )

        self.assertEqual(history.old_status, Membership.Status.LEAVER)
        self.assertEqual(history.new_status, Membership.Status.ACTIVE)
        self.assertEqual(history.reason, "Rehire: Returning to the organization")
        self.assertEqual(history.changed_by, self.admin_membership)

    def test_membership_history_is_newest_first(self):
        self.client.patch(
            self.member_url(self.member_membership.pk),
            {
                "role": Membership.Role.PROJECT_MANAGER,
                "reason": "First change",
            },
            format="json",
        )

        self.client.patch(
            reverse(
                "api:member-status-update",
                kwargs={"membership_id": self.member_membership.pk},
            ),
            {
                "status": Membership.Status.INACTIVE,
                "reason": "Second change",
            },
            format="json",
        )

        response = self.client.get(
            reverse(
                "api:member-history",
                kwargs={"membership_id": self.member_membership.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [entry["reason"] for entry in response.data],
            ["Second change", "First change"],
        )

    def test_cross_organization_membership_history_returns_404(self):
        other_organization = Organization.objects.create(
            name="Foreign History Organization",
        )

        foreign_user = User.objects.create_user(
            username="foreign-history-user",
        )

        foreign_membership = Membership.objects.create(
            user=foreign_user,
            organization=other_organization,
            role=Membership.Role.AUDITOR,
            status=Membership.Status.ACTIVE,
        )

        response = self.client.get(
            reverse(
                "api:member-history",
                kwargs={"membership_id": foreign_membership.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_membership_response_uses_users_full_name(self):
        self.member.first_name = "Harshal"
        self.member.last_name = "Nerkar"
        self.member.save(update_fields=["first_name", "last_name"])

        response = self.client.get(reverse("api:member-list"))

        self.assertEqual(response.status_code, 200)

        member_data = next(
            item
            for item in response.data
            if item["id"] == self.member_membership.pk
        )

        self.assertEqual(member_data["name"], "Harshal Nerkar")
