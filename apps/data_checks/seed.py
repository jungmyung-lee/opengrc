"""Build the demo world: ``python manage.py seed_demo --seed 42``.

The command rebuilds the two demo organizations from scratch, so running it twice gives the same
content and never doubles anything. All randomness comes from the seed and all recorded times are
fixed (never ``now()``), so two runs differ only in database ids, password salts and the
automatic created/updated stamps.

Organizations, project types, projects, assignments, uploads and check runs are created through
the same services the API uses, so the seed also proves those paths work. There is no add-member
service yet, so members are created directly with the same first history rows the services
write (status ``None`` to ACTIVE, role ``None`` to its role, changed by the Admin); switch to the
service when it exists.

Only the two demo organizations and the demo users are ever changed or deleted. A demo user is
an account with a username from ``seed_data.PEOPLE`` and an email ending in ``.demo``. If a real
account already has one of those usernames, the seed stops before changing anything.
"""

import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.db.models.deletion import ProtectedError

from apps.accounts import services as account_services
from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
    Organization,
    User,
)
from apps.audits import services as audit_services
from apps.data_checks import services
from apps.data_checks.demo_data import (
    ANSWER_KEY_PATH,
    DemoDataset,
    answer_key_json,
    generate_demo_dataset,
)
from apps.data_checks.enums import CheckType
from apps.data_checks.schemas import REQUIRED_DATASETS
from apps.data_checks.seed_data import (
    DEFAULT_PASSWORD,
    DEMO_EMAIL_SUFFIX,
    DEMO_ORGANIZATION_NAMES,
    DEMO_USERNAMES,
    ORGANIZATIONS,
    PEOPLE,
    OrganizationSeed,
    ProjectSeed,
    project_type_config,
)

# Recorded times: the data of each project is "uploaded" on the first day, checks run later.
FIRST_UPLOAD_DAY = datetime(2026, 3, 16, 9, 0, tzinfo=UTC)
DAYS_BETWEEN_PROJECTS = 21
MAX_DELETE_DEPTH = 25


class SeedError(Exception):
    """The seed cannot run without changing something that is not demo data."""


@dataclass
class SeedResult:
    seed: int
    organizations: dict[str, int] = field(default_factory=dict)
    users: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    answer_key_written: bool = False
    exported_to: str | None = None


# Wiping ------------------------------------------------------------------------------------


def _delete_all(queryset, depth=0):
    """Delete rows, first deleting whatever other rows still protect them (PROTECT keys)."""
    if depth > MAX_DELETE_DEPTH:
        raise RuntimeError("Could not clear the old demo data: protected rows form a cycle.")
    try:
        queryset.delete()
    except ProtectedError as error:
        blockers = defaultdict(set)
        for row in error.protected_objects:
            blockers[type(row)].add(row.pk)
        for model, pks in blockers.items():
            _delete_all(model._default_manager.filter(pk__in=pks), depth + 1)
        _delete_all(queryset, depth + 1)


def _is_demo_account(user: User) -> bool:
    """A demo account has a ``.demo`` email and no staff or superuser rights."""
    has_demo_email = user.email.lower().endswith(DEMO_EMAIL_SUFFIX)
    return has_demo_email and not (user.is_staff or user.is_superuser)


def refuse_real_accounts() -> None:
    """Raise ``SeedError`` if a demo username belongs to an account that is not a demo user."""
    taken = [
        user.username
        for user in User.objects.filter(username__in=DEMO_USERNAMES).order_by("username")
        if not _is_demo_account(user)
    ]
    if taken:
        raise SeedError(
            "These usernames belong to accounts that are not demo users, so seed_demo will not "
            f"change or delete them: {', '.join(taken)}. Rename or remove those accounts first."
        )


def wipe_demo_data() -> list[int]:
    """Delete the demo organizations and everything in them. Returns their old ids.

    Their uploaded files are removed later by ``remove_old_files``, once the new data is saved,
    so a failed seed cannot leave the database pointing at deleted files.
    """
    refuse_real_accounts()
    old_ids = list(
        Organization.objects.filter(name__in=DEMO_ORGANIZATION_NAMES).values_list("pk", flat=True)
    )
    if old_ids:
        _delete_all(Organization.objects.filter(pk__in=old_ids))
    # A demo user that still belongs to some other organization is kept (and refreshed below).
    _delete_all(User.objects.filter(username__in=DEMO_USERNAMES, memberships__isnull=True))
    return old_ids


def remove_old_files(organization_ids: list[int]) -> None:
    for organization_id in organization_ids:
        shutil.rmtree(services.upload_root() / str(organization_id), ignore_errors=True)


# Building ----------------------------------------------------------------------------------


def _ensure_users(password_hash: str) -> dict[str, User]:
    users = {}
    for username, person in PEOPLE.items():
        user, _ = User.objects.update_or_create(
            username=username,
            defaults={
                "first_name": person.first_name,
                "last_name": person.last_name,
                "email": person.email,
                "password": password_hash,
                "is_active": True,
                "is_staff": False,
                "is_superuser": False,
            },
        )
        users[username] = user
    return users


def _join(user: User, organization: Organization, role: str, admin: Membership) -> Membership:
    """Add an active member with the first history rows that the real services write."""
    membership = Membership.objects.create(
        user=user, organization=organization, role=role, status=Membership.Status.ACTIVE
    )
    MembershipStatusHistory.objects.create(
        membership=membership,
        old_status=None,
        new_status=Membership.Status.ACTIVE,
        changed_by=admin,
        reason="Demo data: joined",
    )
    MembershipRoleHistory.objects.create(
        membership=membership,
        old_role=None,
        new_role=role,
        changed_by=admin,
        reason="Demo data: joined",
    )
    return membership


def _create_members(
    spec: OrganizationSeed, users: dict[str, User], organization: Organization, admin: Membership
) -> dict[str, Membership]:
    """Everyone joins as active; inactive and leaver members then get their status history."""
    members = {spec.admin: admin}
    for member in spec.members:
        members[member.username] = _join(users[member.username], organization, member.role, admin)
    for member in spec.members:
        if member.status != Membership.Status.ACTIVE:
            account_services.change_membership_status(
                actor_membership=admin,
                target_membership=members[member.username],
                new_status=member.status,
                reason="Demo data: " + member.status.lower(),
            )
    return members


def _create_project_types(spec: OrganizationSeed, admin: Membership) -> dict:
    return {
        name: audit_services.create_project_type(
            actor_membership=admin, name=name, **project_type_config(name)
        )
        for name in spec.project_types
    }


def _create_project(
    project_spec: ProjectSeed, project_types: dict, members: dict[str, Membership], admin
):
    project = audit_services.create_project(
        actor_membership=members[project_spec.created_by],
        project_type=project_types[project_spec.project_type],
        name=project_spec.name,
        status=project_spec.status,
        period_start=project_spec.period_start,
        period_end=project_spec.period_end,
        custom_fields=project_spec.custom_fields,
    )
    for username in project_spec.members:
        audit_services.assign_project_member(
            actor_membership=admin, project=project, target_membership=members[username]
        )
    return project


def _build_organization(
    spec: OrganizationSeed, users: dict[str, User], dataset: DemoDataset, offset_days: int
) -> tuple[Organization, int]:
    organization, admin = account_services.create_organization_with_admin(
        name=spec.name, admin_user=users[spec.admin]
    )
    members = _create_members(spec, users, organization, admin)
    project_types = _create_project_types(spec, admin)

    uploads = 0
    for number, project_spec in enumerate(spec.projects):
        project = _create_project(project_spec, project_types, members, admin)
        if project_spec.data:
            day = FIRST_UPLOAD_DAY + timedelta(days=offset_days + number * DAYS_BETWEEN_PROJECTS)
            uploads += _load_project_data(
                project_spec, project.pk, members[project_spec.data_by], dataset, day
            )
    return organization, uploads


def _load_project_data(
    spec: ProjectSeed, project_id: int, actor: Membership, dataset: DemoDataset, day: datetime
) -> int:
    """Upload the four demo files and, for ``checked`` projects, run the six checks."""
    for step, dataset_name in enumerate(REQUIRED_DATASETS):
        upload = services.upload_dataset(
            actor_membership=actor,
            project_id=project_id,
            dataset=dataset_name.value,
            original_name=f"{dataset_name.value}.csv",
            content=dataset.csv_bytes(dataset_name),
            at=day + timedelta(minutes=step * 2),
        )
        if upload.status != upload.Status.ACCEPTED:  # pragma: no cover - generator self-checks
            raise RuntimeError(
                f"Demo file {dataset_name.value} was rejected: {upload.validation_errors}"
            )
    if spec.data == "checked":
        for step, check in enumerate(CheckType):
            services.run_data_check(
                actor_membership=actor,
                project_id=project_id,
                check=check.value,
                at=day + timedelta(hours=2, minutes=step * 3),
            )
    return len(REQUIRED_DATASETS)


# Entry point -------------------------------------------------------------------------------


def _count_rows(result: SeedResult, user_total: int, upload_total: int) -> dict[str, int]:
    return {
        "organizations": len(ORGANIZATIONS),
        "users": user_total,
        "memberships": Membership.objects.filter(
            organization_id__in=result.organizations.values()
        ).count(),
        "uploads": upload_total,
    }


def _rebuild(datasets: dict[str, DemoDataset], password_hash: str, result: SeedResult) -> list[int]:
    """Replace the demo data in one transaction. Returns the old organization ids."""
    with transaction.atomic():
        old_organization_ids = wipe_demo_data()
        users = _ensure_users(password_hash)
        total_uploads = 0
        for index, spec in enumerate(ORGANIZATIONS):
            organization, uploads = _build_organization(
                spec, users, datasets[spec.code], offset_days=index * 7
            )
            result.organizations[spec.name] = organization.pk
            total_uploads += uploads
        result.users = list(users)
        result.counts = _count_rows(result, len(users), total_uploads)
    return old_organization_ids


def seed_demo(
    *,
    seed: int = 42,
    password: str = DEFAULT_PASSWORD,
    answer_key_dir: Path | None = None,
    export_csv_dir: Path | None = None,
) -> SeedResult:
    """Rebuild the demo organizations. The caller decides about embeddings (none are needed yet)."""
    datasets = {
        spec.code: generate_demo_dataset(seed, spec.code, scale=spec.data_scale)
        for spec in ORGANIZATIONS
    }
    result = SeedResult(seed=seed)
    old_organization_ids = _rebuild(datasets, make_password(password), result)

    remove_old_files(old_organization_ids)
    if answer_key_dir is not None:
        result.answer_key_written = _write_answer_key(answer_key_dir, seed)
    if export_csv_dir is not None:
        _export_csv(export_csv_dir, datasets)
        result.exported_to = str(export_csv_dir)
    return result


def _write_answer_key(directory: Path, seed: int) -> bool:
    """Write the planted rows to the scorer's folder; only touch the file if it changed."""
    target = Path(directory) / Path(ANSWER_KEY_PATH).name
    text = answer_key_json(seed)
    if target.exists() and target.read_text(encoding="utf-8") == text:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return True


def _export_csv(directory: Path, datasets: dict[str, DemoDataset]) -> None:
    for code, dataset in datasets.items():
        folder = Path(directory) / code
        folder.mkdir(parents=True, exist_ok=True)
        for name, text in dataset.files.items():
            (folder / f"{name.value}.csv").write_text(text, encoding="utf-8", newline="")
