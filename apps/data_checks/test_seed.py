"""``seed_demo``: same content every time, no doubling, separate organizations, planted problems."""

import io
import json
from pathlib import Path

import pytest
from django.contrib.auth import authenticate
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
    Organization,
    User,
)
from apps.audits.models import Project, ProjectAssignment, ProjectType
from apps.data_checks import seed as seed_module
from apps.data_checks import services
from apps.data_checks.conftest import client_for, data_url, demo_bytes, upload
from apps.data_checks.demo_data import ANSWER_KEY_PATH, DEFAULT_SEED, answer_key_json, generate_all
from apps.data_checks.models import DataCheckRun, DataUpload, FlaggedRecord
from apps.data_checks.seed_data import (
    DEFAULT_PASSWORD,
    DEMO_ORGANIZATION_NAMES,
    DEMO_USERNAMES,
    KESTREL,
    NORTHSTAR,
    ORGANIZATIONS,
)

pytestmark = [pytest.mark.seed, pytest.mark.django_db]

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def key_dir(tmp_path):
    return tmp_path / "answer_keys"


def seed(key_dir, *args):
    out = io.StringIO()
    call_command(
        "seed_demo",
        "--seed",
        "42",
        "--skip-embeddings",
        "--answer-key-dir",
        str(key_dir),
        *args,
        stdout=out,
    )
    return out.getvalue()


def snapshot():
    """The content of the demo world, without database ids (but with the fixed timestamps)."""
    return {
        "organizations": sorted(Organization.objects.values_list("name", flat=True)),
        "users": sorted(
            User.objects.values_list(
                "username",
                "first_name",
                "last_name",
                "email",
                "is_active",
                "is_staff",
                "is_superuser",
            )
        ),
        "memberships": sorted(
            (m.organization.name, m.user.username, m.role, m.status)
            for m in Membership.objects.select_related("organization", "user")
        ),
        "status_history": sorted(
            (
                h.membership.organization.name,
                h.membership.user.username,
                h.old_status or "",
                h.new_status,
            )
            for h in MembershipStatusHistory.objects.select_related("membership__organization")
        ),
        "role_history": sorted(
            (
                h.membership.organization.name,
                h.membership.user.username,
                h.old_role or "",
                h.new_role,
            )
            for h in MembershipRoleHistory.objects.select_related("membership__organization")
        ),
        "project_types": sorted(
            (
                t.organization.name,
                t.name,
                json.dumps(
                    [t.labels, t.rating_scales, t.testing_rounds, t.custom_field_defs],
                    sort_keys=True,
                ),
            )
            for t in ProjectType.objects.select_related("organization")
        ),
        "projects": sorted(
            (
                p.organization.name,
                p.name,
                p.project_type.name,
                p.status,
                str(p.period_start),
                str(p.period_end),
                json.dumps(p.custom_fields, sort_keys=True),
                p.created_by.user.username,
            )
            for p in Project.objects.select_related(
                "organization", "project_type", "created_by__user"
            )
        ),
        "assignments": sorted(
            (a.project.name, a.membership.user.username, a.revoked_at is None)
            for a in ProjectAssignment.objects.select_related("project", "membership__user")
        ),
        "uploads": sorted(
            (
                u.project.name,
                u.dataset,
                u.status,
                u.row_count,
                u.sha256,
                u.uploaded_by.user.username,
                u.uploaded_at.isoformat(),
            )
            for u in DataUpload.objects.select_related("project", "uploaded_by__user")
        ),
        "runs": sorted(
            (
                r.project.name,
                r.check_type,
                r.input_hash,
                r.flagged_count,
                r.started_by.user.username,
                r.started_at.isoformat(),
            )
            for r in DataCheckRun.objects.select_related("project", "started_by__user")
        ),
        "flagged": sorted(
            (f.run.project.name, f.run.check_type, f.row_number, f.record_key, f.reason)
            for f in FlaggedRecord.objects.select_related("run__project")
        ),
    }


# Same content, no doubling -------------------------------------------------------------------


def test_running_twice_gives_identical_content_and_no_duplicates(key_dir):
    seed(key_dir)
    first = snapshot()
    seed(key_dir)
    second = snapshot()

    assert second == first
    assert len(first["organizations"]) == 2
    assert len(first["users"]) == len(DEMO_USERNAMES) == 9
    assert len(first["memberships"]) == len(set(first["memberships"])) == 10
    assert len(first["projects"]) == 5
    assert len(first["uploads"]) == 12
    assert len(first["runs"]) == 12
    assert Organization.objects.count() == 2
    assert User.objects.count() == 9


def test_the_seed_value_drives_the_data_not_the_clock(key_dir, tmp_path):
    seed(key_dir)
    base = snapshot()
    call_command(
        "seed_demo", "--seed", "7", "--skip-embeddings", "--no-answer-key", stdout=io.StringIO()
    )
    other = snapshot()
    call_command(
        "seed_demo",
        "--seed",
        "42",
        "--skip-embeddings",
        "--answer-key-dir",
        str(key_dir),
        stdout=io.StringIO(),
    )

    assert other["uploads"] != base["uploads"]  # other seed, other files
    assert other["memberships"] == base["memberships"]  # the people do not depend on the seed
    assert snapshot() == base  # and going back to 42 gives the original content again


def test_every_recorded_time_is_fixed(key_dir):
    seed(key_dir)

    stamps = [u.uploaded_at for u in DataUpload.objects.all()]
    stamps += [r.started_at for r in DataCheckRun.objects.all()]
    assert {s.year for s in stamps} == {2026}
    assert min(stamps).isoformat().startswith("2026-03-16")


def test_replacing_old_demo_data_removes_its_files_and_keeps_others(key_dir, upload_folder):
    seed(key_dir)
    old_ids = set(Organization.objects.values_list("pk", flat=True))
    other = Organization.objects.create(name="Not a demo organization")
    stranger = User.objects.create_user(username="stranger")
    Membership.objects.create(user=stranger, organization=other, role=Membership.Role.VIEWER)

    seed(key_dir)

    assert not any((upload_folder / str(pk)).exists() for pk in old_ids)
    assert Organization.objects.filter(name="Not a demo organization").exists()
    assert User.objects.filter(username="stranger").exists()
    assert {p.name for p in upload_folder.iterdir()} == {
        str(pk)
        for pk in Organization.objects.filter(name__in=DEMO_ORGANIZATION_NAMES).values_list(
            "pk", flat=True
        )
    }


def test_a_demo_user_who_also_belongs_elsewhere_keeps_that_membership(key_dir):
    seed(key_dir)
    other = Organization.objects.create(name="Not a demo organization")
    alex = User.objects.get(username="alex")
    elsewhere = Membership.objects.create(
        user=alex, organization=other, role=Membership.Role.AUDITOR
    )
    alex.first_name = "Changed"
    alex.save()

    seed(key_dir)

    alex.refresh_from_db()
    assert alex.first_name == "Alex"  # refreshed to the demo value
    assert Membership.objects.filter(pk=elsewhere.pk).exists()
    assert Membership.objects.filter(user=alex).count() == 3


def test_a_failed_seed_leaves_the_previous_demo_data_in_place(key_dir, monkeypatch):
    seed(key_dir)
    before = snapshot()
    files_before = sorted(p.name for p in services.upload_root().rglob("*.csv"))

    def explode(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(seed_module.services, "upload_dataset", explode)
    with pytest.raises(RuntimeError, match="disk full"):
        seed(key_dir)

    monkeypatch.undo()
    assert snapshot() == before
    assert sorted(p.name for p in services.upload_root().rglob("*.csv")) == files_before


# The world it builds -------------------------------------------------------------------------


def test_people_roles_and_the_dual_membership_user(key_dir):
    seed(key_dir)

    roles = {
        (m.organization.name, m.user.username): (m.role, m.status)
        for m in Membership.objects.select_related("organization", "user")
    }

    assert roles[("Kestrel Supply Co.", "sam")] == ("admin", "ACTIVE")
    assert roles[("Kestrel Supply Co.", "alex")] == ("project_manager", "ACTIVE")
    assert roles[("Kestrel Supply Co.", "jordan")] == ("auditor", "ACTIVE")
    assert roles[("Kestrel Supply Co.", "kai")] == ("viewer", "ACTIVE")
    assert roles[("Kestrel Supply Co.", "riley")] == ("business_user", "ACTIVE")
    assert roles[("Kestrel Supply Co.", "taylor")] == ("viewer", "INACTIVE")
    assert roles[("Kestrel Supply Co.", "casey")] == ("auditor", "LEAVER")
    assert roles[("Northstar Components", "nora")] == ("admin", "ACTIVE")
    assert roles[("Northstar Components", "owen")] == ("project_manager", "ACTIVE")
    # One user, two organizations, two different roles.
    assert roles[("Northstar Components", "alex")] == ("viewer", "ACTIVE")
    dual = [u for u in User.objects.all() if u.memberships.count() == 2]
    assert [u.username for u in dual] == ["alex"]
    history = MembershipStatusHistory.objects.filter(
        membership__user__username__in=["taylor", "casey"]
    )
    assert sorted(h.new_status for h in history if h.old_status == "ACTIVE") == [
        "INACTIVE",
        "LEAVER",
    ]


def test_every_demo_user_can_log_in_with_the_demo_password(key_dir):
    seed(key_dir)

    for username in DEMO_USERNAMES:
        assert authenticate(username=username, password=DEFAULT_PASSWORD) is not None, username
    assert authenticate(username="sam", password="wrong") is None
    assert not User.objects.filter(is_superuser=True).exists()


def test_the_password_can_be_chosen(key_dir):
    seed(key_dir, "--password", "another-secret-1")

    assert authenticate(username="sam", password="another-secret-1") is not None
    assert authenticate(username="sam", password=DEFAULT_PASSWORD) is None


def test_the_password_can_come_from_the_environment(key_dir, monkeypatch):
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "from-the-env-2")

    output = seed(key_dir)

    assert authenticate(username="owen", password="from-the-env-2") is not None
    assert "from-the-env-2" not in output  # the password itself is never printed


def test_projects_follow_the_demo_story(key_dir):
    seed(key_dir)

    projects = {p.name: p for p in Project.objects.select_related("project_type", "organization")}
    assert set(projects) == {
        "FY26 Procurement & Payables Review",
        "Accounts Payable Controls",
        "Employee Access Review",
        "Third-party Due Diligence",
        "Manufacturing Quality Review",
    }
    assert projects["Manufacturing Quality Review"].organization.name == "Northstar Components"
    assert projects["Employee Access Review"].custom_fields == {"system": "Directory services"}
    assigned = {
        name: sorted(
            a.membership.user.username
            for a in ProjectAssignment.objects.filter(project=p, revoked_at=None)
        )
        for name, p in projects.items()
    }
    assert assigned["FY26 Procurement & Payables Review"] == ["alex", "jordan"]
    assert assigned["Accounts Payable Controls"] == ["alex", "jordan", "kai"]
    assert assigned["Employee Access Review"] == []  # only the Admin sees it
    assert assigned["Manufacturing Quality Review"] == ["alex", "owen"]


def test_project_types_carry_their_own_labels(key_dir):
    seed(key_dir)

    types = {t.name: t for t in ProjectType.objects.all()}

    assert types["IT audit"].labels["risk"] == "Threat"
    assert types["Procurement audit"].labels["risk"] == "Risk"
    assert types["Operations audit"].organization.name == "Northstar Components"
    assert [r["label"] for r in types["IT audit"].rating_scales["ratings"]] == [
        "Limited",
        "Elevated",
        "Severe",
    ]


# Planted problems ----------------------------------------------------------------------------


def test_the_planted_problems_are_in_the_stored_results_and_match_the_answer_key(key_dir):
    seed(key_dir)
    key = json.loads((key_dir / "data_checks.json").read_text(encoding="utf-8"))
    runs = DataCheckRun.objects.select_related("project__organization")

    assert runs.count() == 12
    for run in runs:
        code = {"Kestrel Supply Co.": "KSC", "Northstar Components": "NSL"}[
            run.project.organization.name
        ]
        planted = key["organizations"][code]["checks"][run.check_type]["flagged"]
        stored = list(run.flagged_records.order_by("row_number").values("row_number", "record_key"))
        assert stored == planted, (code, run.check_type)


def test_each_organization_has_its_own_data_and_its_own_results(key_dir):
    seed(key_dir)

    by_org = {}
    for upload_ in DataUpload.objects.select_related("project__organization"):
        by_org.setdefault(upload_.project.organization.name, set()).add(upload_.sha256)

    assert by_org["Kestrel Supply Co."].isdisjoint(by_org["Northstar Components"])
    kestrel_files = {
        d.dataset
        for d in DataUpload.objects.filter(project__organization__name="Kestrel Supply Co.")
    }
    assert kestrel_files == {"payments", "vendors", "hr_employees", "system_access"}
    flagged = FlaggedRecord.objects.filter(run__project__name="Employee Access Review")
    assert not flagged.exists()  # the planning project has no data
    assert not DataUpload.objects.filter(project__name="Third-party Due Diligence").exists()


def test_the_procurement_project_has_files_but_no_runs_so_the_demo_can_run_them_live(key_dir):
    seed(key_dir)
    procurement = Project.objects.get(name="FY26 Procurement & Payables Review")

    assert procurement.data_uploads.count() == 4
    assert procurement.data_check_runs.count() == 0
    jordan = Membership.objects.get(user__username="jordan", organization=procurement.organization)

    run = services.run_data_check(
        actor_membership=jordan, project_id=procurement.pk, check="split_purchases"
    )

    assert run.flagged_count == 9


def test_the_committed_answer_key_is_what_the_seed_would_write(key_dir):
    seed(key_dir)

    assert (key_dir / "data_checks.json").read_text(encoding="utf-8") == (
        REPO_ROOT / ANSWER_KEY_PATH
    ).read_text(encoding="utf-8")
    assert answer_key_json(DEFAULT_SEED) == (REPO_ROOT / ANSWER_KEY_PATH).read_text(
        encoding="utf-8"
    )


def test_the_seed_uses_the_same_data_sizes_as_the_answer_key():
    both = generate_all(DEFAULT_SEED)

    from apps.data_checks.demo_data import generate_demo_dataset

    for spec in ORGANIZATIONS:
        regenerated = generate_demo_dataset(DEFAULT_SEED, spec.code, scale=spec.data_scale)
        assert regenerated.files == both[spec.code].files


# Roles and isolation in the seeded world -------------------------------------------------------


@pytest.mark.isolation
@pytest.mark.roles
def test_seeded_users_see_only_what_their_organization_and_assignments_allow(key_dir):
    seed(key_dir)
    member = {
        (m.organization.name, m.user.username): m
        for m in Membership.objects.select_related("organization", "user")
    }
    project = {p.name: p for p in Project.objects.all()}
    procurement = project["FY26 Procurement & Payables Review"]
    payables = project["Accounts Payable Controls"]
    access_review = project["Employee Access Review"]
    north = project["Manufacturing Quality Review"]
    kestrel = lambda name: member[("Kestrel Supply Co.", name)]  # noqa: E731
    northstar = lambda name: member[("Northstar Components", name)]  # noqa: E731

    def status(client, project_, path="uploads/"):
        return client.get(data_url(project_, path)).status_code

    assert status(client_for(kestrel("sam")), access_review) == 200  # the Admin sees every project
    assert status(client_for(kestrel("alex")), procurement) == 200
    assert status(client_for(kestrel("alex")), access_review) == 404  # not assigned
    assert status(client_for(kestrel("jordan")), payables) == 200
    assert status(client_for(kestrel("kai")), payables) == 200
    assert status(client_for(kestrel("kai")), procurement) == 404
    assert status(client_for(kestrel("riley")), payables) == 403  # a Business User has no Data tab
    # Another organization's project is "not found", even for its Admin.
    assert status(client_for(kestrel("sam")), north) == 404
    assert status(client_for(northstar("nora")), payables) == 404
    assert status(client_for(northstar("owen")), procurement) == 404
    # Inactive and leaver members have no access at all.
    assert status(client_for(kestrel("taylor")), payables) == 403
    assert status(client_for(kestrel("casey")), payables) == 403


@pytest.mark.isolation
@pytest.mark.roles
def test_the_dual_membership_user_has_a_different_role_in_each_organization(key_dir):
    seed(key_dir)
    alex_kestrel = Membership.objects.get(user__username="alex", organization__name=KESTREL.name)
    alex_northstar = Membership.objects.get(
        user__username="alex", organization__name=NORTHSTAR.name
    )
    procurement = Project.objects.get(name="FY26 Procurement & Payables Review")
    north = Project.objects.get(name="Manufacturing Quality Review")

    as_pm, as_viewer = client_for(alex_kestrel), client_for(alex_northstar)

    assert as_pm.get(data_url(procurement, "uploads/")).status_code == 200
    assert as_pm.get(data_url(north, "uploads/")).status_code == 404
    assert as_viewer.get(data_url(north, "uploads/")).status_code == 200
    assert as_viewer.get(data_url(procurement, "uploads/")).status_code == 404
    assert upload(as_pm, procurement, "vendors", demo_bytes("vendors")).status_code == 201
    assert upload(as_viewer, north, "vendors", demo_bytes("vendors", org="NSL")).status_code == 403


# The command -----------------------------------------------------------------------------------


def test_the_command_reports_what_it_did_and_who_can_log_in(key_dir):
    output = seed(key_dir)

    assert "Demo data rebuilt with seed 42." in output
    assert "embeddings: skipped" in output
    assert "Kestrel Supply Co.: sam, alex, jordan, kai, riley, taylor, casey" in output
    assert "Northstar Components: nora, owen, alex" in output
    assert "password: 'demo'" in output


def test_the_answer_key_is_only_rewritten_when_it_changes(key_dir):
    first = seed(key_dir)
    stamp = (key_dir / "data_checks.json").stat().st_mtime_ns
    second = seed(key_dir)

    assert "answer key: written" in first
    assert "answer key: written" not in second
    assert (key_dir / "data_checks.json").stat().st_mtime_ns == stamp


def test_no_answer_key_option_writes_nothing(key_dir):
    seed(key_dir, "--no-answer-key")

    assert not key_dir.exists()


def test_the_demo_csv_files_can_be_exported_and_uploaded_by_hand(key_dir, tmp_path):
    export = tmp_path / "csv"
    seed(key_dir, "--export-csv-dir", str(export))

    assert sorted(p.name for p in (export / "KSC").iterdir()) == [
        "hr_employees.csv",
        "payments.csv",
        "system_access.csv",
        "vendors.csv",
    ]
    exported = (export / "KSC" / "payments.csv").read_bytes()
    stored = DataUpload.objects.filter(
        project__name="Accounts Payable Controls", dataset="payments"
    ).get()
    assert stored.sha256 == __import__("hashlib").sha256(exported).hexdigest()


def test_a_negative_seed_is_refused_before_anything_changes(key_dir):
    seed(key_dir)
    before = snapshot()

    with pytest.raises(CommandError, match="--seed"):
        call_command("seed_demo", "--seed", "-1", stdout=io.StringIO())

    assert snapshot() == before


# Membership history ----------------------------------------------------------------------------


def test_every_member_starts_with_the_history_rows_the_services_write(key_dir):
    seed(key_dir)
    role, status = Membership.Role, Membership.Status

    for membership in Membership.objects.select_related("organization", "user"):
        admin = Membership.objects.get(organization=membership.organization, role=role.ADMIN)
        statuses = list(membership.status_history.order_by("id"))
        roles = list(membership.role_history.order_by("id"))

        assert (statuses[0].old_status, statuses[0].new_status) == (None, status.ACTIVE)
        assert [(r.old_role, r.new_role) for r in roles] == [(None, membership.role)]
        assert statuses[0].changed_by == roles[0].changed_by == admin
        if membership.status == status.ACTIVE:
            assert len(statuses) == 1
        else:  # inactive and leaver members were made active first, then changed
            assert [(s.old_status, s.new_status) for s in statuses[1:]] == [
                (status.ACTIVE, membership.status)
            ]


def test_history_is_recorded_by_a_member_of_the_same_organization(key_dir):
    seed(key_dir)

    for history in (
        *MembershipStatusHistory.objects.select_related("membership", "changed_by"),
        *MembershipRoleHistory.objects.select_related("membership", "changed_by"),
    ):
        assert history.changed_by.organization_id == history.membership.organization_id


# Accounts that are not demo users --------------------------------------------------------------


def test_a_real_account_with_a_demo_username_is_never_changed_or_deleted(key_dir):
    real = User.objects.create_user(
        username="sam", email="sam@company.com", password="real-password-1", first_name="Real"
    )

    with pytest.raises(CommandError, match="sam"):
        seed(key_dir)

    real.refresh_from_db()
    assert (real.email, real.first_name) == ("sam@company.com", "Real")
    assert real.check_password("real-password-1")
    assert not Organization.objects.exists()


@pytest.mark.parametrize("right", ["is_staff", "is_superuser"])
def test_an_account_with_admin_rights_is_not_treated_as_a_demo_user(key_dir, right):
    User.objects.create_user(username="nora", email="nora@northstar.demo", **{right: True})

    with pytest.raises(CommandError, match="nora"):
        seed(key_dir)

    assert getattr(User.objects.get(username="nora"), right) is True
    assert not Organization.objects.exists()


def test_a_refused_seed_leaves_the_existing_demo_world_as_it_was(key_dir):
    seed(key_dir)
    before = snapshot()
    User.objects.filter(username="kai").update(email="kai@company.com")

    with pytest.raises(CommandError, match="kai"):
        seed(key_dir)

    after = snapshot()
    assert after.pop("users") != before.pop("users")  # only kai's email was changed, by the test
    assert after == before
    assert User.objects.get(username="kai").email == "kai@company.com"


# The answer key belongs to seed 42 --------------------------------------------------------------


def run_command(*args):
    out = io.StringIO()
    call_command("seed_demo", "--skip-embeddings", *args, stdout=out)
    return out.getvalue()


def test_another_seed_does_not_overwrite_the_committed_answer_key(tmp_path, settings):
    settings.BASE_DIR = tmp_path  # so "the default folder" is a scratch one, not the real repo

    output = run_command("--seed", "7")

    assert not (tmp_path / "ai").exists()
    assert "answer key: not written" in output


def test_seed_42_writes_the_answer_key_to_the_default_folder(tmp_path, settings):
    settings.BASE_DIR = tmp_path

    output = run_command("--seed", "42")

    written = tmp_path / "ai" / "eval" / "answer_keys" / "data_checks.json"
    assert written.read_text(encoding="utf-8") == answer_key_json(42)
    assert "answer key: written" in output


def test_another_seed_writes_its_key_where_it_is_told(key_dir):
    output = run_command("--seed", "7", "--answer-key-dir", str(key_dir))

    written = (key_dir / "data_checks.json").read_text(encoding="utf-8")
    assert written == answer_key_json(7) != answer_key_json(42)
    assert "answer key: written" in output
