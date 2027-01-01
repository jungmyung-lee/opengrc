"""Shared test setup for the Data tab: two organizations, five roles, a scratch upload folder."""

from functools import cache
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.accounts.middleware import ACTIVE_ORGANIZATION_SESSION_KEY
from apps.accounts.models import Membership, Organization, User
from apps.audits.models import Project, ProjectAssignment, ProjectType
from apps.data_checks.demo_data import generate_demo_dataset
from apps.data_checks.enums import Dataset


@cache
def demo(seed=42, org="KSC"):
    return generate_demo_dataset(seed, org)


def demo_bytes(dataset, seed=42, org="KSC"):
    return demo(seed, org).csv_bytes(Dataset(dataset))


@pytest.fixture(autouse=True)
def upload_folder(settings, tmp_path):
    settings.DATA_UPLOAD_ROOT = tmp_path / "uploads"
    return settings.DATA_UPLOAD_ROOT


def _member(organization, username, role, status=Membership.Status.ACTIVE):
    user = User.objects.create_user(username=username)
    return Membership.objects.create(user=user, organization=organization, role=role, status=status)


def _project_type(organization):
    return ProjectType.objects.create(
        organization=organization,
        name="Internal Audit",
        labels={},
        rating_scales={},
        testing_rounds=[],
    )


@pytest.fixture
def world(db):
    """Org A has all five roles and two projects; org B has an admin and one project.

    ``a1`` is assigned to the PM, the auditor and the viewer. ``a2`` is assigned to nobody
    (only the Admin sees it). The business user is assigned to no project.
    """
    org_a = Organization.objects.create(name="Org A")
    org_b = Organization.objects.create(name="Org B")
    role = Membership.Role
    members = SimpleNamespace(
        admin=_member(org_a, "admin-a", role.ADMIN),
        pm=_member(org_a, "pm-a", role.PROJECT_MANAGER),
        auditor=_member(org_a, "auditor-a", role.AUDITOR),
        viewer=_member(org_a, "viewer-a", role.VIEWER),
        business=_member(org_a, "business-a", role.BUSINESS_USER),
        other_pm=_member(org_a, "other-pm-a", role.PROJECT_MANAGER),
        admin_b=_member(org_b, "admin-b", role.ADMIN),
        auditor_b=_member(org_b, "auditor-b", role.AUDITOR),
    )
    type_a, type_b = _project_type(org_a), _project_type(org_b)
    a1 = Project.objects.create(
        organization=org_a, project_type=type_a, name="A1", created_by=members.admin
    )
    a2 = Project.objects.create(
        organization=org_a, project_type=type_a, name="A2", created_by=members.admin
    )
    b1 = Project.objects.create(
        organization=org_b, project_type=type_b, name="B1", created_by=members.admin_b
    )
    for member in (members.pm, members.auditor, members.viewer):
        ProjectAssignment.objects.create(project=a1, membership=member, assigned_by=members.admin)
    ProjectAssignment.objects.create(project=b1, membership=members.auditor_b)
    return SimpleNamespace(org_a=org_a, org_b=org_b, a1=a1, a2=a2, b1=b1, m=members)


def client_for(membership):
    client = APIClient()
    client.force_login(membership.user)
    session = client.session
    session[ACTIVE_ORGANIZATION_SESSION_KEY] = membership.organization_id
    session.save()
    return client


@pytest.fixture
def api():
    return client_for


def data_url(project, path=""):
    return f"/api/projects/{project.pk}/data/{path}"


def upload(client, project, dataset, content, name=None):
    from django.core.files.uploadedfile import SimpleUploadedFile

    file = SimpleUploadedFile(name or f"{dataset}.csv", content, content_type="text/csv")
    return client.post(
        data_url(project, "uploads/"), {"dataset": dataset, "file": file}, format="multipart"
    )


def upload_all(client, project, seed=42, org="KSC"):
    for dataset in ("payments", "vendors", "hr_employees", "system_access"):
        response = upload(client, project, dataset, demo_bytes(dataset, seed, org))
        assert response.status_code == 201, response.content


def run(client, project, check, params=None):
    body = {"check": check}
    if params is not None:
        body["params"] = params
    return client.post(data_url(project, "runs/"), body, format="json")
