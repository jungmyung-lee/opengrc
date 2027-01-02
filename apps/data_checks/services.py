"""Uploading CSV files and running data checks, always on behalf of a membership.

Every function takes ``actor_membership`` and works out what that member may do from the
database, never from what the caller says. The project is looked up through
``apps.audits.services.get_project``, so a project in another organization, or one the member is
not assigned to, is a 404 before any permission is looked at. After that the role matrix decides
(403).
"""

import hashlib
import json
import os
import secrets
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.accounts.models import Membership
from apps.accounts.permissions import can_membership
from apps.audits import services as audit_services
from apps.audits.models import Project
from apps.data_checks.checks import (
    CHECK_SPECS,
    MissingDatasetError,
    normalize_params,
    run_check,
)
from apps.data_checks.enums import CheckType, Dataset
from apps.data_checks.models import DataCheckRun, DataCheckRunInput, DataUpload, FlaggedRecord
from apps.data_checks.schemas import DATASET_SPECS
from apps.data_checks.validation import ParsedRow, validate_csv

FLAG_BATCH_SIZE = 500
MAX_ORIGINAL_NAME_LENGTH = 255
MAX_RANDOM_PICK = 1000
# ``samples.random_seed`` is a 32-bit integer (docs/erd.dbml).
MAX_SEED = 2**31 - 1


def upload_root() -> Path:
    """Where accepted files are kept. Set ``DATA_UPLOAD_ROOT`` to move it (tests do)."""
    configured = getattr(settings, "DATA_UPLOAD_ROOT", None)
    return Path(configured) if configured else Path(settings.BASE_DIR) / "media" / "data_uploads"


# Access ------------------------------------------------------------------------------------


def _actor(actor_membership, permission: str) -> Membership:
    """Reload the member and check the role matrix. Raises PermissionDenied."""
    if not isinstance(actor_membership, Membership) or actor_membership.pk is None:
        raise PermissionDenied("An active membership is required.")
    actor = Membership.objects.select_related("user").filter(pk=actor_membership.pk).first()
    if actor is None or actor.status != Membership.Status.ACTIVE or not actor.user.is_active:
        raise PermissionDenied("An active membership is required.")
    if not can_membership(actor, permission):
        raise PermissionDenied("You do not have permission to perform this action.")
    return actor


def _project_for(actor_membership, project_id: int, permission: str) -> tuple[Project, Membership]:
    """The project (404 unless visible to the member), then the permission check (403)."""
    project = audit_services.get_project(actor_membership=actor_membership, project_id=project_id)
    return project, _actor(actor_membership, permission)


def require_project_access(*, actor_membership, project_id: int) -> Project:
    """For read-only endpoints that only need the project to be visible to the member."""
    project, _ = _project_for(actor_membership, project_id, "view_projects")
    return project


def require_sample_access(*, actor_membership, project_id: int) -> Project:
    """For endpoints that read upload rows to pick samples (the ``perform_tests`` permission)."""
    project, _ = _project_for(actor_membership, project_id, "perform_tests")
    return project


# Uploads -----------------------------------------------------------------------------------


def _clean_name(name: str | None) -> str:
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    return (base or "upload.csv")[:MAX_ORIGINAL_NAME_LENGTH]


def _store_file(project: Project, digest: str, content: bytes) -> str:
    """Write the file under its own hash (never its original name) and return its relative path."""
    relative = Path(str(project.organization_id)) / str(project.pk) / f"{digest}.csv"
    target = upload_root() / relative
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=target.parent, suffix=".part")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(content)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return relative.as_posix()


def _dataset_from_name(name: str) -> Dataset:
    try:
        return Dataset(name)
    except ValueError:
        allowed = ", ".join(spec.dataset.value for spec in DATASET_SPECS.values())
        raise ValidationError({"dataset": f"Unknown file type. Use one of: {allowed}."}) from None


def _new_upload(
    project: Project,
    actor: Membership,
    dataset: Dataset,
    original_name: str,
    content: bytes,
    at: datetime | None,
) -> DataUpload:
    """Validate the file and return the upload, accepted (file kept) or rejected (problems kept)."""
    digest = hashlib.sha256(content).hexdigest()
    result = validate_csv(content, dataset)
    upload = DataUpload(
        project=project,
        dataset=dataset.value,
        original_name=_clean_name(original_name),
        sha256=digest,
        uploaded_by=actor,
        uploaded_at=at or timezone.now(),
        issue_count=result.issue_count,
    )
    if result.ok:
        upload.status = DataUpload.Status.ACCEPTED
        upload.row_count = result.row_count
        upload.ignored_columns = result.ignored_columns
        upload.file_path = _store_file(project, digest, content)
    else:
        upload.status = DataUpload.Status.REJECTED
        upload.validation_errors = result.issues_as_dicts()
    return upload


def upload_dataset(
    *,
    actor_membership,
    project_id: int,
    dataset: str,
    original_name: str,
    content: bytes,
    at: datetime | None = None,
) -> DataUpload:
    """Validate one CSV file and keep it. Returns the upload, accepted or rejected.

    ``at`` is the time to record (the seed passes fixed times; everyone else leaves it out).

    A rejected upload is recorded with its problems and without a file; nothing from its rows is
    kept. An unknown dataset name raises ValidationError.
    """
    project, actor = _project_for(actor_membership, project_id, "upload_csv")
    dataset_name = _dataset_from_name(dataset)
    upload = _new_upload(project, actor, dataset_name, original_name, content, at)
    upload.save()
    return upload


def list_uploads(*, actor_membership, project_id: int):
    project, _ = _project_for(actor_membership, project_id, "view_projects")
    return list(project.data_uploads.select_related("uploaded_by__user"))


def get_upload(*, actor_membership, project_id: int, upload_id: int) -> DataUpload:
    project, _ = _project_for(actor_membership, project_id, "view_projects")
    upload = project.data_uploads.select_related("uploaded_by__user").filter(pk=upload_id).first()
    if upload is None:
        raise Http404("Upload not found.")
    return upload


def newest_accepted_uploads(project: Project) -> dict[Dataset, DataUpload]:
    """The upload each check will read: the newest accepted one of each file type."""
    newest: dict[Dataset, DataUpload] = {}
    accepted = project.data_uploads.filter(status=DataUpload.Status.ACCEPTED).order_by(
        "-uploaded_at", "-id"
    )
    for upload in accepted:
        newest.setdefault(Dataset(upload.dataset), upload)
    return newest


# Check catalog -----------------------------------------------------------------------------


def describe_datasets() -> list[dict]:
    """The files the Data tab can take: columns, types, allowed values and example rows."""
    return [
        {
            "dataset": spec.dataset.value,
            "label": spec.label,
            "filename": spec.filename,
            "required": spec.required,
            "columns": [
                {
                    "name": column.name,
                    "type": column.kind.value,
                    "blank_allowed": column.blank_ok,
                    "choices": list(column.choices) if column.choices else None,
                    "example": column.example,
                    "help": column.help,
                }
                for column in spec.columns
            ],
        }
        for spec in DATASET_SPECS.values()
    ]


def list_checks(*, actor_membership, project_id: int) -> list[dict]:
    """The six checks with the files they need and whether this project has them yet."""
    project, _ = _project_for(actor_membership, project_id, "view_projects")
    newest = newest_accepted_uploads(project)
    last_runs: dict[str, DataCheckRun] = {}
    for run in project.data_check_runs.order_by("-started_at", "-id"):
        last_runs.setdefault(run.check_type, run)

    catalog = []
    for check, spec in CHECK_SPECS.items():
        missing = [d.value for d in spec.required_datasets if d not in newest]
        last = last_runs.get(check.value)
        catalog.append(
            {
                "check": check.value,
                "label": spec.label,
                "description": spec.description,
                "primary_dataset": spec.primary_dataset.value,
                "required_datasets": [d.value for d in spec.required_datasets],
                "params": normalize_params(check, None) if spec.has_params else None,
                "ready": not missing,
                "missing_datasets": missing,
                "last_run_id": last.pk if last else None,
            }
        )
    return catalog


# Runs --------------------------------------------------------------------------------------


def _read_rows(upload: DataUpload):
    """Read a stored file again and make sure it is the one that was accepted."""
    path = upload_root() / upload.file_path
    try:
        content = path.read_bytes()
    except OSError:
        raise ValidationError(
            f"The stored {upload.dataset} file is missing. Upload it again."
        ) from None
    if hashlib.sha256(content).hexdigest() != upload.sha256:
        raise ValidationError(f"The stored {upload.dataset} file changed. Upload it again.")
    result = validate_csv(content, Dataset(upload.dataset))
    if not result.ok:  # pragma: no cover - a stored file was valid when accepted
        raise ValidationError(f"The stored {upload.dataset} file is no longer valid.")
    return result.rows


def _input_hash(uploads: dict[Dataset, DataUpload]) -> str:
    lines = sorted(f"{dataset.value}:{upload.sha256}" for dataset, upload in uploads.items())
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _check_from_name(name: str) -> CheckType:
    try:
        return CheckType(name)
    except ValueError:
        allowed = ", ".join(c.value for c in CheckType)
        raise ValidationError({"check": f"Unknown check. Use one of: {allowed}."}) from None


def _clean_params(check: CheckType, params: dict | None) -> dict:
    if params is not None and not isinstance(params, dict):
        raise ValidationError({"params": "Parameters must be a JSON object."})
    try:
        return normalize_params(check, params)
    except ValueError as error:
        raise ValidationError({"params": str(error)}) from None


def _inputs_for(project: Project, check: CheckType) -> dict[Dataset, DataUpload]:
    """The newest accepted upload of each file the check needs, or a ValidationError."""
    spec = CHECK_SPECS[check]
    newest = newest_accepted_uploads(project)
    missing = [d for d in spec.required_datasets if d not in newest]
    if missing:
        error = MissingDatasetError(check, missing)
        raise ValidationError({"check": f"{error} Upload them in the Data tab first."})
    return {dataset: newest[dataset] for dataset in spec.required_datasets}


def _flagged_record(run: DataCheckRun, upload: DataUpload, flag) -> FlaggedRecord:
    return FlaggedRecord(
        run=run,
        upload=upload,
        row_number=flag.row_number,
        record_key=flag.record_key[:255],
        reason=flag.reason,
        details=json.loads(json.dumps(flag.details)),
    )


def _store_run(
    project: Project,
    actor: Membership,
    check: CheckType,
    params: dict,
    used: dict[Dataset, DataUpload],
    flags: list,
    at: datetime | None,
) -> DataCheckRun:
    """Save the run, the files it read and its flagged rows together or not at all."""
    primary_upload = used[CHECK_SPECS[check].primary_dataset]
    with transaction.atomic():
        run = DataCheckRun.objects.create(
            project=project,
            check_type=check.value,
            params=params,
            input_hash=_input_hash(used),
            flagged_count=len(flags),
            started_by=actor,
            started_at=at or timezone.now(),
        )
        DataCheckRunInput.objects.bulk_create(
            DataCheckRunInput(run=run, upload=upload) for upload in used.values()
        )
        FlaggedRecord.objects.bulk_create(
            (_flagged_record(run, primary_upload, flag) for flag in flags),
            batch_size=FLAG_BATCH_SIZE,
        )
    return run


def run_data_check(
    *,
    actor_membership,
    project_id: int,
    check: str,
    params: dict | None = None,
    at: datetime | None = None,
) -> DataCheckRun:
    """Run one check on the newest accepted files and store the run with its flagged rows."""
    project, actor = _project_for(actor_membership, project_id, "run_data_checks")
    check_type = _check_from_name(check)
    clean_params = _clean_params(check_type, params)
    used = _inputs_for(project, check_type)
    datasets = {dataset: _read_rows(upload) for dataset, upload in used.items()}
    flags = run_check(check_type, datasets, clean_params)
    return _store_run(project, actor, check_type, clean_params, used, flags, at)


def list_runs(*, actor_membership, project_id: int, check: str | None = None):
    project, _ = _project_for(actor_membership, project_id, "view_projects")
    runs = project.data_check_runs.select_related("started_by__user")
    if check:
        runs = runs.filter(check_type=_check_from_name(check).value)
    return list(runs.prefetch_related("run_inputs__upload"))


def get_run(*, actor_membership, project_id: int, run_id: int) -> DataCheckRun:
    project, _ = _project_for(actor_membership, project_id, "view_projects")
    run = (
        project.data_check_runs.select_related("started_by__user")
        .prefetch_related("run_inputs__upload")
        .filter(pk=run_id)
        .first()
    )
    if run is None:
        raise Http404("Run not found.")
    return run


def list_flagged_records(
    *, actor_membership, project_id: int, run_id: int, limit: int = 200, offset: int = 0
) -> tuple[int, list[FlaggedRecord]]:
    """One page of a run's flagged rows (ordered by row number) and the total count."""
    run = get_run(actor_membership=actor_membership, project_id=project_id, run_id=run_id)
    queryset = run.flagged_records.order_by("row_number", "id")
    return queryset.count(), list(queryset[offset : offset + limit])


def get_flagged_record(
    *, actor_membership, project_id: int, run_id: int, flagged_id: int
) -> FlaggedRecord:
    run = get_run(actor_membership=actor_membership, project_id=project_id, run_id=run_id)
    record = run.flagged_records.filter(pk=flagged_id).first()
    if record is None:
        raise Http404("Flagged record not found.")
    return record


# Rows of an upload, for samples ---------------------------------------------------------------
#
# A sample can come from a flagged record, a random pick or a manual pick (ADR 0001 D5). These
# functions give the Sample code the rows of an accepted upload. Whoever may perform tests may
# read them; the Sample code still checks its own permission.


def _upload_for_rows(actor_membership, project_id: int, upload_id: int) -> DataUpload:
    """The accepted upload (404 if not in this project, 400 if it was rejected)."""
    project, _ = _project_for(actor_membership, project_id, "perform_tests")
    upload = project.data_uploads.filter(pk=upload_id).first()
    if upload is None:
        raise Http404("Upload not found.")
    if upload.status != DataUpload.Status.ACCEPTED:
        raise ValidationError({"upload": "This upload was rejected, so it has no rows."})
    return upload


def _plain(value):
    """A value of a parsed row as JSON (dates as YYYY-MM-DD, amounts as exact strings)."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _row_as_dict(upload: DataUpload, row: ParsedRow) -> dict:
    key_column = DATASET_SPECS[Dataset(upload.dataset)].key_column
    return {
        "row_number": row.number,
        "record_key": str(row.data[key_column])[:255],
        "values": {name: _plain(value) for name, value in row.data.items()},
    }


def list_upload_rows(
    *, actor_membership, project_id: int, upload_id: int, limit: int = 200, offset: int = 0
) -> tuple[int, list[dict]]:
    """One page of the rows of an accepted upload, by row number, and the total count."""
    upload = _upload_for_rows(actor_membership, project_id, upload_id)
    rows = _read_rows(upload)
    return len(rows), [_row_as_dict(upload, row) for row in rows[offset : offset + limit]]


def get_upload_row(*, actor_membership, project_id: int, upload_id: int, row_number: int) -> dict:
    """One row of an accepted upload. Row 1 is the header, so the first data row is 2."""
    upload = _upload_for_rows(actor_membership, project_id, upload_id)
    for row in _read_rows(upload):
        if row.number == row_number:
            return _row_as_dict(upload, row)
    raise Http404("Row not found.")


def _clean_pick(count, seed) -> tuple[int, int]:
    """Check the size and seed of a random pick; a missing seed is drawn here."""
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_RANDOM_PICK:
        raise ValidationError({"count": f"Choose a whole number from 1 to {MAX_RANDOM_PICK}."})
    if seed is None:
        seed = secrets.randbelow(MAX_SEED + 1)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
        raise ValidationError({"seed": f"The seed must be a whole number from 0 to {MAX_SEED}."})
    return count, seed


def _pick_rank(seed: int, row_number: int) -> bytes:
    return hashlib.sha256(f"{seed}:{row_number}".encode()).digest()


def pick_random_rows(
    *, actor_membership, project_id: int, upload_id: int, count: int, seed: int | None = None
) -> tuple[int, list[dict]]:
    """Pick ``count`` rows of an accepted upload at random; return ``(seed, rows)``.

    The same upload, count and seed always give the same rows, on any machine and Python
    version: rows are ranked by a SHA-256 of ``seed:row_number`` and the first ``count`` are
    kept (returned by row number). Without a seed one is drawn; the caller stores it on the
    sample so the pick can be reproduced.
    """
    upload = _upload_for_rows(actor_membership, project_id, upload_id)
    count, seed = _clean_pick(count, seed)
    rows = _read_rows(upload)
    if count > len(rows):
        raise ValidationError(
            {"count": f"The file has {len(rows)} data row(s); ask for at most that many."}
        )
    chosen = sorted(rows, key=lambda row: _pick_rank(seed, row.number))[:count]
    chosen.sort(key=lambda row: row.number)
    return seed, [_row_as_dict(upload, row) for row in chosen]
