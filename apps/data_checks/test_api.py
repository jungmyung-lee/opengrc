"""The Data tab API: roles, organization isolation, uploads and check runs end to end."""

import json
from pathlib import Path

import pytest

from apps.accounts.models import Membership
from apps.data_checks import services, validation, views
from apps.data_checks.conftest import (
    client_for,
    data_url,
    demo,
    demo_bytes,
    run,
    upload,
    upload_all,
)
from apps.data_checks.enums import CheckType
from apps.data_checks.models import DataCheckRun, DataUpload, FlaggedRecord

REPO_ROOT = Path(__file__).resolve().parents[2]
ALL_CHECKS = [check.value for check in CheckType]


# Roles -------------------------------------------------------------------------------------


@pytest.mark.roles
@pytest.mark.parametrize(
    ("member", "can_upload_and_run", "can_read"),
    [
        ("admin", True, True),
        ("pm", True, True),
        ("auditor", True, True),
        ("viewer", False, True),
        ("business", False, False),
    ],
)
def test_role_matrix_for_the_data_tab(world, member, can_upload_and_run, can_read):
    client = client_for(getattr(world.m, member))
    project = world.a1
    if member == "admin":  # the Admin is not assigned, but sees every project
        assert DataUpload.objects.count() == 0

    uploaded = upload(client, project, "payments", demo_bytes("payments"))
    assert uploaded.status_code == (201 if can_upload_and_run else 403), uploaded.content
    assert DataUpload.objects.count() == (1 if can_upload_and_run else 0)

    ran = run(client, project, "duplicate_payments")
    # Without an upload there is nothing to read, so an allowed role gets a 400, not a 403.
    assert ran.status_code in ((201,) if can_upload_and_run else (403,)), ran.content

    expected_read = 200 if can_read else 403
    for path in ("uploads/", "runs/", "checks/", "datasets/", "datasets/payments/template/"):
        assert client.get(data_url(project, path)).status_code == expected_read, path


@pytest.mark.roles
def test_viewer_cannot_change_anything_but_can_read_results(world):
    auditor = client_for(world.m.auditor)
    upload_all(auditor, world.a1)
    finished = run(auditor, world.a1, "duplicate_payments").json()
    viewer = client_for(world.m.viewer)

    assert viewer.get(data_url(world.a1, f"runs/{finished['id']}/")).status_code == 200
    flagged = viewer.get(data_url(world.a1, f"runs/{finished['id']}/flagged/"))
    assert flagged.status_code == 200 and flagged.json()["count"] == 10
    assert run(viewer, world.a1, "duplicate_payments").status_code == 403
    assert upload(viewer, world.a1, "payments", demo_bytes("payments")).status_code == 403
    assert DataCheckRun.objects.count() == 1


@pytest.mark.roles
def test_business_user_is_refused_even_for_templates_and_uploads(world):
    client = client_for(world.m.business)

    assert client.get(data_url(world.a1, "datasets/")).status_code == 403
    assert upload(client, world.a1, "payments", demo_bytes("payments")).status_code == 403
    assert DataUpload.objects.count() == 0


@pytest.mark.roles
@pytest.mark.parametrize("status", [Membership.Status.INACTIVE, Membership.Status.LEAVER])
def test_inactive_and_leaver_memberships_have_no_access(world, status):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)
    Membership.objects.filter(pk=world.m.auditor.pk).update(status=status)

    assert client.get(data_url(world.a1, "uploads/")).status_code == 403
    assert upload(client, world.a1, "payments", demo_bytes("payments")).status_code == 403
    assert run(client, world.a1, "duplicate_payments").status_code == 403


@pytest.mark.roles
def test_a_deactivated_user_is_refused(world):
    client = client_for(world.m.pm)
    world.m.pm.user.is_active = False
    world.m.pm.user.save()

    assert client.get(data_url(world.a1, "uploads/")).status_code in (401, 403)


def test_anonymous_requests_get_401_everywhere(world):
    from rest_framework.test import APIClient

    client = APIClient()
    for path in ("datasets/", "uploads/", "checks/", "runs/", "runs/1/", "runs/1/flagged/"):
        assert client.get(data_url(world.a1, path)).status_code == 401, path
    assert client.post(data_url(world.a1, "uploads/"), {}).status_code == 401
    assert client.post(data_url(world.a1, "runs/"), {}, format="json").status_code == 401


# Organization and assignment isolation -------------------------------------------------------


@pytest.mark.isolation
def test_another_organizations_project_is_not_found_for_every_endpoint(world):
    owner = client_for(world.m.admin)
    upload_all(owner, world.a1)
    finished = run(owner, world.a1, "duplicate_payments").json()
    upload_id = DataUpload.objects.first().pk
    flagged_id = FlaggedRecord.objects.first().pk
    stranger = client_for(world.m.admin_b)  # an Admin, but of another organization

    paths = [
        "datasets/",
        "datasets/payments/template/",
        "uploads/",
        f"uploads/{upload_id}/",
        "checks/",
        "runs/",
        f"runs/{finished['id']}/",
        f"runs/{finished['id']}/flagged/",
        f"runs/{finished['id']}/flagged/{flagged_id}/",
    ]
    for path in paths:
        assert stranger.get(data_url(world.a1, path)).status_code == 404, path
    assert upload(stranger, world.a1, "payments", demo_bytes("payments")).status_code == 404
    assert run(stranger, world.a1, "duplicate_payments").status_code == 404
    assert DataUpload.objects.filter(uploaded_by=world.m.admin_b).count() == 0
    assert DataCheckRun.objects.count() == 1


@pytest.mark.isolation
def test_a_member_of_another_organization_cannot_borrow_ids_from_their_own_project(world):
    owner = client_for(world.m.admin)
    upload_all(owner, world.a1)
    run(owner, world.a1, "duplicate_payments")
    upload_all(client_for(world.m.admin_b), world.b1, org="NSL")
    foreign_upload = DataUpload.objects.filter(project=world.b1).first()
    foreign_run = run(client_for(world.m.admin_b), world.b1, "duplicate_payments").json()

    # The ids exist, but not inside this project: the project in the URL decides.
    assert owner.get(data_url(world.a1, f"uploads/{foreign_upload.pk}/")).status_code == 404
    assert owner.get(data_url(world.a1, f"runs/{foreign_run['id']}/")).status_code == 404
    assert owner.get(data_url(world.a1, f"runs/{foreign_run['id']}/flagged/")).status_code == 404


@pytest.mark.isolation
@pytest.mark.parametrize("member", ["other_pm"])
def test_an_unassigned_member_gets_404_but_the_admin_sees_the_project(world, member):
    upload_all(client_for(world.m.admin), world.a2)
    unassigned = client_for(getattr(world.m, member))

    assert unassigned.get(data_url(world.a2, "uploads/")).status_code == 404
    assert upload(unassigned, world.a2, "payments", demo_bytes("payments")).status_code == 404
    assert run(unassigned, world.a2, "duplicate_payments").status_code == 404
    assert client_for(world.m.admin).get(data_url(world.a2, "uploads/")).status_code == 200


@pytest.mark.isolation
@pytest.mark.parametrize("member", ["pm", "auditor", "viewer"])
def test_assigned_roles_see_only_their_assigned_project(world, member):
    client = client_for(getattr(world.m, member))

    assert client.get(data_url(world.a1, "uploads/")).status_code == 200
    assert client.get(data_url(world.a2, "uploads/")).status_code == 404


@pytest.mark.isolation
def test_a_revoked_assignment_hides_the_project(world):
    from django.utils import timezone

    from apps.audits.models import ProjectAssignment

    ProjectAssignment.objects.filter(project=world.a1, membership=world.m.auditor).update(
        revoked_at=timezone.now()
    )

    assert client_for(world.m.auditor).get(data_url(world.a1, "uploads/")).status_code == 404


@pytest.mark.isolation
def test_a_superuser_without_membership_gets_no_data_access(world):
    from rest_framework.test import APIClient

    from apps.accounts.models import User

    upload_all(client_for(world.m.admin), world.a1)
    root = User.objects.create_superuser(username="root", password=None)
    client = APIClient()
    client.force_login(root)

    assert client.get(data_url(world.a1, "uploads/")).status_code == 403
    assert upload(client, world.a1, "payments", demo_bytes("payments")).status_code == 403
    assert run(client, world.a1, "duplicate_payments").status_code == 403


@pytest.mark.isolation
def test_a_user_with_two_memberships_is_scoped_by_the_active_organization(world):
    # The PM of org A is also a Viewer in org B.
    viewer_b = Membership.objects.create(
        user=world.m.pm.user,
        organization=world.org_b,
        role=Membership.Role.VIEWER,
    )
    from apps.audits.models import ProjectAssignment

    ProjectAssignment.objects.create(project=world.b1, membership=viewer_b)
    upload_all(client_for(world.m.admin_b), world.b1, org="NSL")

    in_a = client_for(world.m.pm)
    in_b = client_for(viewer_b)

    assert in_a.get(data_url(world.a1, "uploads/")).status_code == 200
    assert in_a.get(data_url(world.b1, "uploads/")).status_code == 404
    assert in_b.get(data_url(world.b1, "uploads/")).status_code == 200
    assert in_b.get(data_url(world.a1, "uploads/")).status_code == 404
    # The roles are per organization: a PM in A is only a Viewer in B.
    assert upload(in_b, world.b1, "payments", demo_bytes("payments", org="NSL")).status_code == 403
    assert upload(in_a, world.a1, "payments", demo_bytes("payments")).status_code == 201


# Templates and catalog -----------------------------------------------------------------------


def test_templates_download_as_csv_files_that_pass_validation(world):
    client = client_for(world.m.auditor)

    for dataset in ("payments", "vendors", "hr_employees", "system_access", "invoices"):
        response = client.get(data_url(world.a1, f"datasets/{dataset}/template/"))
        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/csv")
        assert response["Content-Disposition"] == f'attachment; filename="{dataset}.csv"'
        assert upload(client, world.a1, dataset, response.content).status_code == 201


def test_unknown_template_is_404(world):
    client = client_for(world.m.auditor)

    assert client.get(data_url(world.a1, "datasets/salaries/template/")).status_code == 404


def test_catalog_lists_the_six_files_and_the_limits(world):
    body = client_for(world.m.viewer).get(data_url(world.a1, "datasets/")).json()

    assert [d["dataset"] for d in body["datasets"]] == [
        "payments",
        "vendors",
        "hr_employees",
        "system_access",
        "invoices",
        "purchase_orders",
    ]
    assert [d["required"] for d in body["datasets"]] == [True, True, True, True, False, False]
    payments = body["datasets"][0]
    assert [c["name"] for c in payments["columns"]][:3] == [
        "payment_id",
        "vendor_id",
        "invoice_ref",
    ]
    assert {c["name"] for c in payments["columns"] if c["blank_allowed"]} == {
        "approved_by",
        "approved_date",
        "paid_date",
    }
    assert body["limits"]["max_upload_bytes"] == validation.MAX_UPLOAD_BYTES
    json.dumps(body)


# Uploads -------------------------------------------------------------------------------------


def test_a_valid_upload_is_accepted_and_stored_under_its_hash(world, upload_folder):
    client = client_for(world.m.auditor)
    content = demo_bytes("payments")

    response = upload(client, world.a1, "payments", content, name="../../secret/Q1 payments.csv")

    body = response.json()
    assert response.status_code == 201
    assert body["status"] == "accepted"
    assert body["row_count"] == demo().row_counts["payments"]
    assert body["original_name"] == "Q1 payments.csv"  # a folder part is dropped
    assert body["uploaded_by"] == {"membership_id": world.m.auditor.pk, "username": "auditor-a"}
    assert body["validation_errors"] is None
    stored = DataUpload.objects.get(pk=body["id"])
    assert stored.file_path == f"{world.org_a.pk}/{world.a1.pk}/{stored.sha256}.csv"
    assert (upload_folder / stored.file_path).read_bytes() == content
    assert "secret" not in stored.file_path
    assert not list(upload_folder.rglob("*.part"))


def test_extra_columns_are_accepted_and_reported_as_ignored(world):
    content = b"vendor_id,vendor_name,status,notes\nV-1,Acme,active,hello\n"

    body = upload(client_for(world.m.auditor), world.a1, "vendors", content).json()

    assert body["status"] == "accepted"
    assert body["ignored_columns"] == ["notes"]


def test_a_rejected_upload_is_recorded_with_errors_and_without_a_file(world, upload_folder):
    client = client_for(world.m.auditor)
    bad = demo_bytes("payments").replace(b"2026-01-05", b"05/01/2026", 1)

    response = upload(client, world.a1, "payments", bad)

    body = response.json()
    assert response.status_code == 400
    assert body["detail"].startswith("The file was rejected.")
    assert body["upload"]["status"] == "rejected"
    assert body["upload"]["row_count"] is None
    assert body["upload"]["validation_errors"][0]["code"] == "invalid_value"
    assert body["upload"]["validation_errors"][0]["row"] == 2
    stored = DataUpload.objects.get()
    assert stored.file_path == ""
    assert not upload_folder.exists() or not list(upload_folder.rglob("*.csv"))
    listed = client.get(data_url(world.a1, "uploads/")).json()
    assert [(u["id"], u["status"]) for u in listed] == [(stored.pk, "rejected")]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "empty_file"),
        (b"payment_id,vendor_id\nP1,V1\n", "missing_columns"),
        (bytes(range(256)) * 4, "not_text"),
        (b"\xff\xfe\x00bad", "not_text"),
        (b"payment_id;vendor_id\nP1;V1\n", "missing_columns"),
        ("전혀 CSV가 아닌 파일".encode(), "missing_columns"),
    ],
)
def test_bad_files_fail_cleanly_with_a_clear_message(world, content, code):
    response = upload(client_for(world.m.auditor), world.a1, "payments", content)

    assert response.status_code == 400
    issue = response.json()["upload"]["validation_errors"][0]
    assert issue["code"] == code
    assert issue["message"]


def test_a_file_over_the_size_limit_is_rejected_without_being_kept(
    world, monkeypatch, upload_folder
):
    monkeypatch.setattr(validation, "MAX_UPLOAD_BYTES", 500)
    monkeypatch.setattr(views, "MAX_UPLOAD_BYTES", 500)

    response = upload(client_for(world.m.auditor), world.a1, "payments", demo_bytes("payments"))

    assert response.status_code == 400
    assert response.json()["upload"]["validation_errors"][0]["code"] == "file_too_large"
    assert not upload_folder.exists() or not list(upload_folder.rglob("*.csv"))


def test_missing_file_or_dataset_is_a_400_with_field_errors(world):
    from django.core.files.uploadedfile import SimpleUploadedFile

    client = client_for(world.m.auditor)

    nothing = client.post(data_url(world.a1, "uploads/"), {}, format="multipart")
    only_file = client.post(
        data_url(world.a1, "uploads/"),
        {"file": SimpleUploadedFile("a.csv", b"a,b\n1,2\n")},
        format="multipart",
    )
    unknown = upload(client, world.a1, "salaries", b"a,b\n1,2\n")

    assert set(nothing.json()) == {"dataset", "file"}
    assert set(only_file.json()) == {"dataset"}
    assert unknown.status_code == 400 and "dataset" in unknown.json()
    assert DataUpload.objects.count() == 0


def test_uploading_the_same_content_twice_keeps_one_file_and_two_records(world, upload_folder):
    client = client_for(world.m.auditor)

    first = upload(client, world.a1, "vendors", demo_bytes("vendors")).json()
    second = upload(client, world.a1, "vendors", demo_bytes("vendors")).json()

    assert first["id"] != second["id"] and first["sha256"] == second["sha256"]
    assert len(list(upload_folder.rglob("*.csv"))) == 1


def test_upload_detail_and_list_are_newest_first(world):
    client = client_for(world.m.pm)
    ids = [
        upload(client, world.a1, "vendors", demo_bytes("vendors")).json()["id"] for _ in range(3)
    ]

    listed = [u["id"] for u in client.get(data_url(world.a1, "uploads/")).json()]
    detail = client.get(data_url(world.a1, f"uploads/{ids[0]}/"))

    assert listed == list(reversed(ids))
    assert detail.status_code == 200 and detail.json()["id"] == ids[0]
    assert client.get(data_url(world.a1, "uploads/999999/")).status_code == 404


# Checks and runs -----------------------------------------------------------------------------


def test_checks_become_ready_as_the_files_arrive(world):
    client = client_for(world.m.auditor)

    def ready():
        return {c["check"]: c["ready"] for c in client.get(data_url(world.a1, "checks/")).json()}

    assert list(ready()) == ALL_CHECKS
    assert not any(ready().values())
    upload(client, world.a1, "payments", demo_bytes("payments"))
    assert {k for k, v in ready().items() if v} == {
        "duplicate_payments",
        "same_person_entry_approval",
        "paid_before_approved",
        "split_purchases",
    }
    upload(client, world.a1, "vendors", demo_bytes("vendors"))
    upload(client, world.a1, "hr_employees", demo_bytes("hr_employees"))
    assert not ready()["leavers_active_access"]
    upload(client, world.a1, "system_access", demo_bytes("system_access"))
    assert all(ready().values())
    catalog = {c["check"]: c for c in client.get(data_url(world.a1, "checks/")).json()}
    assert catalog["split_purchases"]["params"] == {"limit": "10000", "window_days": 7}
    assert catalog["leavers_active_access"]["missing_datasets"] == []


@pytest.mark.parametrize("check", ALL_CHECKS)
def test_every_check_flags_exactly_the_planted_rows_through_the_api(world, check):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)

    response = run(client, world.a1, check)

    assert response.status_code == 201, response.content
    body = response.json()
    expected = demo().answer_key["checks"][check]["flagged"]
    page = client.get(data_url(world.a1, f"runs/{body['id']}/flagged/")).json()
    assert body["check"] == check
    assert body["flagged_count"] == len(expected) == page["count"]
    assert [(r["row_number"], r["record_key"]) for r in page["results"]] == [
        (item["row_number"], item["record_key"]) for item in expected
    ]
    assert all(r["reason"] for r in page["results"])
    assert body["started_by"]["membership_id"] == world.m.auditor.pk
    primary = demo().answer_key["checks"][check]["dataset"]
    flagged_upload = FlaggedRecord.objects.filter(run_id=body["id"]).first().upload
    assert flagged_upload.dataset == primary


def test_a_run_records_its_input_files_and_a_stable_hash(world):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)

    first = run(client, world.a1, "unknown_vendors").json()
    second = run(client, world.a1, "unknown_vendors").json()

    assert sorted(i["dataset"] for i in first["inputs"]) == ["payments", "vendors"]
    assert len(first["input_hash"]) == 64 and first["input_hash"] == second["input_hash"]
    assert first["id"] != second["id"]
    assert FlaggedRecord.objects.filter(run_id=first["id"]).count() == 4  # old run is kept
    assert FlaggedRecord.objects.filter(run_id=second["id"]).count() == 4


def test_a_newer_upload_replaces_the_older_one_for_the_next_run(world):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)
    before = run(client, world.a1, "unknown_vendors").json()
    cleaned = (
        b"\n".join(line for line in demo_bytes("payments").splitlines() if b"V-90" not in line)
        + b"\n"
    )
    new_upload = upload(client, world.a1, "payments", cleaned).json()

    after = run(client, world.a1, "unknown_vendors").json()

    assert before["flagged_count"] == 4 and after["flagged_count"] == 0
    assert new_upload["id"] in [i["upload_id"] for i in after["inputs"]]
    assert before["input_hash"] != after["input_hash"]


def test_a_rejected_upload_does_not_replace_the_accepted_one(world):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)
    upload(client, world.a1, "payments", b"payment_id\nP1\n")

    body = run(client, world.a1, "duplicate_payments").json()

    assert body["flagged_count"] == 10


def test_an_unknown_check_filter_is_a_400_not_an_empty_list(world):
    client = client_for(world.m.viewer)

    response = client.get(data_url(world.a1, "runs/?check=not_a_check"))

    assert response.status_code == 400
    assert "check" in response.json()
    assert client.get(data_url(world.a1, "runs/?check=")).status_code == 200


def test_runs_can_be_listed_and_filtered_by_check(world):
    client = client_for(world.m.viewer)
    upload_all(client_for(world.m.auditor), world.a1)
    auditor = client_for(world.m.auditor)
    run(auditor, world.a1, "duplicate_payments")
    run(auditor, world.a1, "unknown_vendors")
    run(auditor, world.a1, "unknown_vendors")

    everything = client.get(data_url(world.a1, "runs/")).json()
    only = client.get(data_url(world.a1, "runs/?check=unknown_vendors")).json()

    assert [r["check"] for r in everything] == [
        "unknown_vendors",
        "unknown_vendors",
        "duplicate_payments",
    ]
    assert [r["check"] for r in only] == ["unknown_vendors"] * 2
    checks = {c["check"]: c for c in client.get(data_url(world.a1, "checks/")).json()}
    assert checks["unknown_vendors"]["last_run_id"] == everything[0]["id"]
    assert checks["leavers_active_access"]["last_run_id"] is None


def test_flagged_records_are_paged(world):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)
    run_id = run(client, world.a1, "duplicate_payments").json()["id"]
    url = data_url(world.a1, f"runs/{run_id}/flagged/")

    first = client.get(url + "?limit=4").json()
    second = client.get(url + "?limit=4&offset=4").json()
    last = client.get(url + "?limit=4&offset=8").json()
    beyond = client.get(url + "?offset=500").json()

    assert (
        first["count"],
        len(first["results"]),
        len(second["results"]),
        len(last["results"]),
    ) == (
        10,
        4,
        4,
        2,
    )
    rows = [r["row_number"] for page in (first, second, last) for r in page["results"]]
    assert rows == sorted(rows) and len(set(rows)) == 10
    assert beyond["results"] == []
    for bad in ("limit=0", "limit=abc", "offset=-1", "limit=1.5"):
        assert client.get(url + "?" + bad).status_code == 400, bad
    assert len(client.get(url + "?limit=999999").json()["results"]) == 10  # capped, not an error


def test_a_flagged_record_has_its_own_detail(world):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)
    run_id = run(client, world.a1, "same_person_entry_approval").json()["id"]
    first = client.get(data_url(world.a1, f"runs/{run_id}/flagged/")).json()["results"][0]

    detail = client.get(data_url(world.a1, f"runs/{run_id}/flagged/{first['id']}/")).json()

    assert detail == first
    assert detail["details"]["entered_by"] == detail["details"]["approved_by"]
    assert client.get(data_url(world.a1, f"runs/{run_id}/flagged/999999/")).status_code == 404


def test_split_purchase_parameters_are_stored_and_change_the_result(world):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)

    default = run(client, world.a1, "split_purchases").json()
    loose = run(client, world.a1, "split_purchases", {"limit": "50000"}).json()
    short = run(client, world.a1, "split_purchases", {"window_days": 0}).json()

    assert default["params"] == {"limit": "10000", "window_days": 7}
    assert default["flagged_count"] == 9
    assert loose["params"] == {"limit": "50000", "window_days": 7}
    assert loose["flagged_count"] == 0
    assert short["params"]["window_days"] == 0 and short["flagged_count"] < 9


def test_running_a_check_without_its_files_names_what_is_missing(world):
    client = client_for(world.m.auditor)
    upload(client, world.a1, "payments", demo_bytes("payments"))

    response = run(client, world.a1, "unknown_vendors")

    assert response.status_code == 400
    assert "needs these files: vendors" in response.json()["check"][0]
    assert DataCheckRun.objects.count() == 0


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({}, "check"),
        ({"check": ""}, "check"),
        ({"check": 5}, "check"),
        ({"check": "invent_new_check"}, "check"),
        ({"check": "split_purchases", "params": {"limit": "abc"}}, "params"),
        ({"check": "split_purchases", "params": {"window_days": -3}}, "params"),
        ({"check": "split_purchases", "params": {"surprise": 1}}, "params"),
        ({"check": "split_purchases", "params": "7"}, "params"),
        ({"check": "duplicate_payments", "params": {"limit": 5}}, "params"),
    ],
)
def test_bad_run_requests_are_clean_400s(world, payload, field):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)

    response = client.post(data_url(world.a1, "runs/"), payload, format="json")

    assert response.status_code == 400
    assert field in response.json()
    assert DataCheckRun.objects.count() == 0


def test_a_missing_or_changed_stored_file_is_reported_not_crashed(world, upload_folder):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)
    payments = DataUpload.objects.get(dataset="payments")

    (upload_folder / payments.file_path).write_bytes(b"tampered")
    changed = run(client, world.a1, "duplicate_payments")
    (upload_folder / payments.file_path).unlink()
    missing = run(client, world.a1, "duplicate_payments")

    assert changed.status_code == 400 and "changed" in json.dumps(changed.json())
    assert missing.status_code == 400 and "missing" in json.dumps(missing.json())
    assert DataCheckRun.objects.count() == 0


def test_a_failed_run_leaves_no_partial_records(world, monkeypatch):
    client = client_for(world.m.auditor)
    upload_all(client, world.a1)

    def explode(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(services.FlaggedRecord.objects, "bulk_create", explode)
    with pytest.raises(RuntimeError):
        services.run_data_check(
            actor_membership=world.m.auditor, project_id=world.a1.pk, check="duplicate_payments"
        )

    assert DataCheckRun.objects.count() == 0
    assert FlaggedRecord.objects.count() == 0


def test_two_organizations_keep_separate_files_and_results(world):
    upload_all(client_for(world.m.admin), world.a1)
    upload_all(client_for(world.m.admin_b), world.b1, org="NSL")

    run_a = run(client_for(world.m.admin), world.a1, "duplicate_payments").json()
    run_b = run(client_for(world.m.admin_b), world.b1, "duplicate_payments").json()

    assert run_a["input_hash"] != run_b["input_hash"]
    assert FlaggedRecord.objects.filter(run_id=run_a["id"]).count() == 10
    assert FlaggedRecord.objects.filter(run_id=run_b["id"]).count() == 10
    paths = {u.file_path.split("/")[0] for u in DataUpload.objects.all()}
    assert paths == {str(world.org_a.pk), str(world.org_b.pk)}


# Access is decided before the request body is read ---------------------------------------------

BROKEN_UPLOAD_BODY = {
    "data": b"this is not a multipart body",
    "content_type": "multipart/form-data; boundary=x",
}
BROKEN_RUN_BODY = {"data": b"{not json", "content_type": "application/json"}


@pytest.mark.roles
@pytest.mark.parametrize(
    ("member", "expected"),
    [("admin", 400), ("pm", 400), ("auditor", 400), ("viewer", 403), ("business", 403)],
)
def test_a_member_who_may_not_upload_is_refused_before_the_body_is_read(world, member, expected):
    client = client_for(getattr(world.m, member))

    response = client.post(data_url(world.a1, "uploads/"), **BROKEN_UPLOAD_BODY)

    # Allowed roles reach the body and get a clean 400; the others never get that far.
    assert response.status_code == expected
    assert DataUpload.objects.count() == 0


@pytest.mark.roles
@pytest.mark.parametrize(
    ("member", "expected"),
    [("admin", 400), ("pm", 400), ("auditor", 400), ("viewer", 403), ("business", 403)],
)
def test_a_member_who_may_not_run_checks_is_refused_before_the_body_is_read(
    world, member, expected
):
    client = client_for(getattr(world.m, member))

    response = client.post(data_url(world.a1, "runs/"), **BROKEN_RUN_BODY)

    assert response.status_code == expected
    assert DataCheckRun.objects.count() == 0


@pytest.mark.isolation
@pytest.mark.parametrize("member", ["admin_b", "other_pm"])
def test_a_member_who_cannot_see_the_project_gets_404_whatever_the_request_looks_like(
    world, member
):
    # admin_b belongs to another organization; other_pm is not assigned to project A1.
    client = client_for(getattr(world.m, member))

    assert client.post(data_url(world.a1, "uploads/"), **BROKEN_UPLOAD_BODY).status_code == 404
    assert client.post(data_url(world.a1, "runs/"), **BROKEN_RUN_BODY).status_code == 404
    assert client.get(data_url(world.a1, "runs/1/flagged/?limit=abc")).status_code == 404


@pytest.mark.roles
def test_bad_paging_is_a_400_only_for_a_member_who_may_read(world):
    url = data_url(world.a1, "runs/1/flagged/?limit=abc")

    assert client_for(world.m.viewer).get(url).status_code == 400
    assert client_for(world.m.business).get(url).status_code == 403
