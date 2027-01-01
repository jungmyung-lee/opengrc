import hashlib
import io
import json
from pathlib import PurePosixPath, PureWindowsPath

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone
from docx import Document
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from apps.accounts.permissions import can_membership
from apps.audits.models import (
    Control,
    ControlTest,
    Evidence,
    Sample,
    TestSignoff,
)
from apps.audits.planning_services import _get_project_for_actor
from apps.audits.services import _get_authorized_actor

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"

_ALLOWED_MIME_TYPES = {
    ".txt": {"text/plain"},
    ".csv": {"text/csv", "application/csv", "text/plain"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
    },
    ".pdf": {"application/pdf"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
}

_CANONICAL_MIME_TYPES = {
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def _sanitize_original_name(raw_name):
    if not isinstance(raw_name, str):
        raise ValidationError({"file": "Invalid filename."})
    if "\x00" in raw_name:
        raise ValidationError({"file": "Invalid filename."})
    # Strip both POSIX and Windows directory components.
    name = PurePosixPath(raw_name).name
    name = PureWindowsPath(name).name
    name = name.strip()
    if not name or name in {".", ".."}:
        raise ValidationError({"file": "Invalid filename."})
    return name[:255]


def _inspect_and_extract_evidence(raw_bytes, ext, client_content_type):
    """Validate uploaded file bytes, MIME type, and determine readability."""
    allowed_exts = set(settings.EVIDENCE_ALLOWED_EXTENSIONS)
    if ext not in allowed_exts:
        raise ValidationError({"file": f"Unsupported file extension '{ext or '(none)'}'."})

    normalized_mime = (client_content_type or "").split(";", 1)[0].strip().lower()
    if (
        normalized_mime
        and normalized_mime != "application/octet-stream"
        and normalized_mime not in _ALLOWED_MIME_TYPES[ext]
    ):
        raise ValidationError(
            {"file": f"Content type '{normalized_mime}' does not match file extension '{ext}'."}
        )

    if ext == ".png":
        if not raw_bytes.startswith(_PNG_MAGIC):
            raise ValidationError({"file": "Uploaded file is not a valid PNG image."})
        return Evidence.Readability.MANUAL_REVIEW_ONLY, ""

    if ext in {".jpg", ".jpeg"}:
        if not raw_bytes.startswith(_JPEG_MAGIC):
            raise ValidationError({"file": "Uploaded file is not a valid JPEG image."})
        return Evidence.Readability.MANUAL_REVIEW_ONLY, ""

    if ext == ".pdf":
        if not raw_bytes.startswith(_PDF_MAGIC):
            raise ValidationError({"file": "Uploaded file is not a valid PDF document."})
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            if reader.is_encrypted:
                return Evidence.Readability.MANUAL_REVIEW_ONLY, ""
            text_parts = []
            for page in reader.pages:
                extracted = page.extract_text() or ""
                if extracted.strip():
                    text_parts.append(extracted.strip())
            combined = "\n\n".join(text_parts)
        except (PdfReadError, ValueError, OSError, Exception) as exc:
            raise ValidationError({"file": "Uploaded PDF could not be parsed."}) from exc

        if combined:
            return Evidence.Readability.MACHINE_READABLE, combined
        return Evidence.Readability.MANUAL_REVIEW_ONLY, ""

    if ext == ".docx":
        if not raw_bytes.startswith(_ZIP_MAGIC):
            raise ValidationError({"file": "Uploaded file is not a valid DOCX document."})
        try:
            doc = Document(io.BytesIO(raw_bytes))
            parts = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(
                        cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()
                    )
                    if row_text:
                        parts.append(row_text)
            combined = "\n".join(parts)
        except Exception as exc:
            raise ValidationError({"file": "Uploaded DOCX document could not be parsed."}) from exc

        if combined:
            return Evidence.Readability.MACHINE_READABLE, combined
        return Evidence.Readability.MANUAL_REVIEW_ONLY, ""

    # .txt or .csv
    if b"\x00" in raw_bytes:
        raise ValidationError({"file": "Text/CSV file must not contain binary null bytes."})
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationError({"file": "Text/CSV file must be valid UTF-8."}) from exc

    if text.strip():
        return Evidence.Readability.MACHINE_READABLE, text
    return Evidence.Readability.MANUAL_REVIEW_ONLY, ""


def _ensure_test_is_editable(control_test):
    if not control_test.is_editable:
        raise ValidationError(
            {
                "status": (
                    f"Control test in status '{control_test.status}' is read-only "
                    "and cannot be modified."
                )
            }
        )


def _ensure_test_in_progress(control_test):
    if control_test.status != ControlTest.Status.IN_PROGRESS:
        raise ValidationError(
            {
                "status": (
                    "Samples and evidence can only be modified while "
                    "the control test is in progress."
                )
            }
        )


def _ensure_performer_owns_test(control_test, actor):
    if control_test.performed_by_id is None or control_test.performed_by_id != actor.pk:
        raise PermissionDenied("Only the recorded performer can modify this control test.")


def _validate_json_value(value, field_name):
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError({field_name: "Must contain valid JSON data."}) from exc


# ---------- Control Tests ----------


def list_control_tests(
    *,
    actor_membership,
    project_id,
    control_id=None,
    status=None,
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    queryset = (
        ControlTest.objects.filter(control__project=project)
        .select_related("control", "performed_by__user")
        .order_by("pk")
    )
    if control_id is not None:
        queryset = queryset.filter(control_id=control_id)
    if status is not None:
        queryset = queryset.filter(status=status)
    return queryset


def get_control_test(*, actor_membership, project_id, control_test_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    control_test = (
        ControlTest.objects.filter(pk=control_test_id, control__project=project)
        .select_related("control", "performed_by__user")
        .first()
    )
    if control_test is None:
        raise Http404("Control test not found.")
    return control_test


@transaction.atomic
def create_control_test(
    *,
    actor_membership,
    project_id,
    control,
    round="",
    test_steps=None,
    conclusion="",
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="perform_tests",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    control_id = control.pk if isinstance(control, Control) else control
    verified_control = Control.objects.filter(pk=control_id, project=project).first()
    if verified_control is None:
        raise Http404("Control not found.")

    if test_steps is None:
        test_steps = []
    if not isinstance(test_steps, list):
        raise ValidationError({"test_steps": "Test steps must be a JSON list."})
    _validate_json_value(test_steps, "test_steps")

    control_test = ControlTest(
        control=verified_control,
        round="" if round is None else str(round).strip(),
        test_steps=test_steps,
        status=ControlTest.Status.DRAFT,
        conclusion="" if conclusion is None else str(conclusion).strip(),
        performed_by=actor,
    )
    control_test.full_clean()
    control_test.save()
    return control_test


@transaction.atomic
def update_control_test(*, actor_membership, project_id, control_test_id, **fields):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="perform_tests",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    allowed_fields = {"round", "test_steps", "conclusion"}
    unknown_fields = set(fields) - allowed_fields
    if unknown_fields:
        raise ValidationError(
            {"fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"}
        )

    control_test = (
        ControlTest.objects.select_for_update()
        .filter(pk=control_test_id, control__project=project)
        .first()
    )
    if control_test is None:
        raise Http404("Control test not found.")

    _ensure_performer_owns_test(control_test, actor)
    _ensure_test_is_editable(control_test)

    if not fields:
        return control_test

    if "round" in fields:
        fields["round"] = "" if fields["round"] is None else str(fields["round"]).strip()
    if "conclusion" in fields:
        fields["conclusion"] = (
            "" if fields["conclusion"] is None else str(fields["conclusion"]).strip()
        )
    if "test_steps" in fields:
        if not isinstance(fields["test_steps"], list):
            raise ValidationError({"test_steps": "Test steps must be a JSON list."})
        _validate_json_value(fields["test_steps"], "test_steps")

    for field, value in fields.items():
        setattr(control_test, field, value)

    control_test.full_clean()
    control_test.save()
    return control_test


@transaction.atomic
def start_control_test(*, actor_membership, project_id, control_test_id):
    """Transition a control test from draft or returned to in_progress.

    A draft test can only be started by its recorded performer.
    A returned test may be explicitly taken over by another authorized active tester,
    atomically updating ``performed_by`` to the new performer.
    """
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="perform_tests",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    control_test = (
        ControlTest.objects.select_for_update()
        .filter(pk=control_test_id, control__project=project)
        .first()
    )
    if control_test is None:
        raise Http404("Control test not found.")

    if control_test.status == ControlTest.Status.DRAFT:
        _ensure_performer_owns_test(control_test, actor)
    elif control_test.status == ControlTest.Status.RETURNED:
        control_test.performed_by = actor
    else:
        raise ValidationError(
            {"status": (f"Cannot move control test from '{control_test.status}' to 'in_progress'.")}
        )

    control_test.status = ControlTest.Status.IN_PROGRESS
    control_test.full_clean()
    control_test.save(update_fields=["status", "performed_by"])
    return control_test


@transaction.atomic
def submit_control_test(*, actor_membership, project_id, control_test_id):
    """Transition an in_progress control test to submitted."""
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="perform_tests",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    control_test = (
        ControlTest.objects.select_for_update()
        .filter(pk=control_test_id, control__project=project)
        .first()
    )
    if control_test is None:
        raise Http404("Control test not found.")

    _ensure_performer_owns_test(control_test, actor)

    if control_test.status != ControlTest.Status.IN_PROGRESS:
        raise ValidationError(
            {"status": f"Cannot submit control test from status '{control_test.status}'."}
        )

    control_test.status = ControlTest.Status.SUBMITTED
    control_test.submitted_at = timezone.now()
    control_test.full_clean()
    control_test.save(update_fields=["status", "submitted_at"])
    return control_test


# ---------- Samples ----------


def list_samples(*, actor_membership, project_id, control_test_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    control_test = ControlTest.objects.filter(pk=control_test_id, control__project=project).first()
    if control_test is None:
        raise Http404("Control test not found.")
    return (
        Sample.objects.filter(control_test=control_test)
        .select_related("created_by__user")
        .order_by("pk")
    )


def get_sample(*, actor_membership, project_id, sample_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    sample = (
        Sample.objects.filter(pk=sample_id, control_test__control__project=project)
        .select_related("control_test", "created_by__user")
        .first()
    )
    if sample is None:
        raise Http404("Sample not found.")
    return sample


@transaction.atomic
def create_sample(
    *,
    actor_membership,
    project_id,
    control_test_id,
    source,
    random_seed=None,
    reference="",
    record_snapshot=None,
    result=Sample.Result.NOT_TESTED,
    notes="",
):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="perform_tests",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    control_test = (
        ControlTest.objects.select_for_update()
        .filter(pk=control_test_id, control__project=project)
        .first()
    )
    if control_test is None:
        raise Http404("Control test not found.")

    _ensure_performer_owns_test(control_test, actor)
    _ensure_test_in_progress(control_test)

    if record_snapshot is not None:
        _validate_json_value(record_snapshot, "record_snapshot")

    sample = Sample(
        control_test=control_test,
        source=source,
        random_seed=random_seed,
        reference="" if reference is None else str(reference).strip(),
        record_snapshot=record_snapshot,
        result=result,
        notes="" if notes is None else str(notes).strip(),
        created_by=actor,
    )
    try:
        with transaction.atomic():
            sample.full_clean()
            sample.save()
    except IntegrityError as exc:
        raise ValidationError({"non_field_errors": ["Invalid sample configuration."]}) from exc

    return sample


@transaction.atomic
def update_sample(*, actor_membership, project_id, sample_id, **fields):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="perform_tests",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    allowed_fields = {
        "source",
        "random_seed",
        "reference",
        "record_snapshot",
        "result",
        "notes",
    }
    unknown_fields = set(fields) - allowed_fields
    if unknown_fields:
        raise ValidationError(
            {"fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"}
        )

    sample = (
        Sample.objects.select_for_update()
        .select_related("control_test")
        .filter(pk=sample_id, control_test__control__project=project)
        .first()
    )
    if sample is None:
        raise Http404("Sample not found.")

    _ensure_performer_owns_test(sample.control_test, actor)
    _ensure_test_in_progress(sample.control_test)

    if not fields:
        return sample

    if "reference" in fields:
        fields["reference"] = (
            "" if fields["reference"] is None else str(fields["reference"]).strip()
        )
    if "notes" in fields:
        fields["notes"] = "" if fields["notes"] is None else str(fields["notes"]).strip()
    if "record_snapshot" in fields and fields["record_snapshot"] is not None:
        _validate_json_value(fields["record_snapshot"], "record_snapshot")

    for field, value in fields.items():
        setattr(sample, field, value)

    try:
        with transaction.atomic():
            sample.full_clean()
            sample.save()
    except IntegrityError as exc:
        raise ValidationError({"non_field_errors": ["Invalid sample configuration."]}) from exc

    return sample


# ---------- Evidence ----------


def list_evidence(*, actor_membership, project_id, sample_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    sample = Sample.objects.filter(pk=sample_id, control_test__control__project=project).first()
    if sample is None:
        raise Http404("Sample not found.")
    return Evidence.objects.filter(sample=sample).select_related("uploaded_by__user").order_by("pk")


def get_evidence(*, actor_membership, project_id, evidence_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    evidence = (
        Evidence.objects.filter(
            pk=evidence_id,
            sample__control_test__control__project=project,
        )
        .select_related("sample__control_test", "uploaded_by__user")
        .first()
    )
    if evidence is None:
        raise Http404("Evidence not found.")
    return evidence


@transaction.atomic
def upload_evidence(*, actor_membership, project_id, sample_id, uploaded_file):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="upload_test_evidence",
        lock_organization=True,
    )
    project = _get_project_for_actor(actor, project_id, lock=True)

    sample = (
        Sample.objects.select_for_update()
        .select_related("control_test")
        .filter(pk=sample_id, control_test__control__project=project)
        .first()
    )
    if sample is None:
        raise Http404("Sample not found.")

    _ensure_performer_owns_test(sample.control_test, actor)
    _ensure_test_in_progress(sample.control_test)

    if uploaded_file is None:
        raise ValidationError({"file": "A file is required."})

    max_bytes = settings.EVIDENCE_MAX_UPLOAD_BYTES
    if uploaded_file.size is not None and uploaded_file.size > max_bytes:
        raise ValidationError(
            {"file": f"File exceeds the maximum allowed size of {max_bytes} bytes."}
        )

    original_name = _sanitize_original_name(uploaded_file.name)
    ext = PurePosixPath(original_name).suffix.lower()

    raw_bytes = uploaded_file.read(max_bytes + 1)
    if len(raw_bytes) == 0:
        raise ValidationError({"file": "Uploaded file is empty."})
    if len(raw_bytes) > max_bytes:
        raise ValidationError(
            {"file": f"File exceeds the maximum allowed size of {max_bytes} bytes."}
        )

    readability, extracted_text = _inspect_and_extract_evidence(
        raw_bytes,
        ext,
        getattr(uploaded_file, "content_type", ""),
    )

    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    evidence = Evidence(
        sample=sample,
        original_name=original_name,
        content_type=_CANONICAL_MIME_TYPES.get(ext, "application/octet-stream"),
        size_bytes=len(raw_bytes),
        sha256=sha256_hex,
        readability=readability,
        extracted_text=extracted_text,
        uploaded_by=actor,
    )

    storage_name = None
    try:
        evidence.file.save(original_name, ContentFile(raw_bytes), save=False)
        storage_name = evidence.file.name
        evidence.full_clean()
        evidence.save()
    except Exception:
        if storage_name:
            evidence.file.storage.delete(storage_name)
        raise

    return evidence


# ---------- Test Sign-off ----------


def list_test_signoffs(*, actor_membership, project_id, control_test_id):
    actor = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
    )
    project = _get_project_for_actor(actor, project_id)
    control_test = ControlTest.objects.filter(pk=control_test_id, control__project=project).first()
    if control_test is None:
        raise Http404("Control test not found.")
    return (
        TestSignoff.objects.filter(control_test=control_test)
        .select_related("signed_by__user")
        .order_by("-signed_at", "-pk")
    )


@transaction.atomic
def create_test_signoff(
    *,
    actor_membership,
    project_id,
    control_test_id,
    decision,
    comment="",
):
    # First verify tenant/project visibility so foreign/unassigned tests return 404.
    viewer = _get_authorized_actor(
        actor_membership=actor_membership,
        permission="view_projects",
        lock_organization=True,
    )
    project = _get_project_for_actor(viewer, project_id, lock=True)

    control_test = (
        ControlTest.objects.select_for_update()
        .filter(pk=control_test_id, control__project=project)
        .first()
    )
    if control_test is None:
        raise Http404("Control test not found.")

    # Enforce centralized sign-off permission including no self-approval (Admin included).
    if not can_membership(viewer, "approve_signoffs", control_test):
        raise PermissionDenied("You cannot approve or sign off this control test.")

    if control_test.status != ControlTest.Status.SUBMITTED:
        raise ValidationError(
            {
                "status": (
                    f"Only submitted control tests can be signed off "
                    f"(current status: '{control_test.status}')."
                )
            }
        )

    if decision not in TestSignoff.Decision.values:
        raise ValidationError({"decision": "Invalid sign-off decision."})

    signoff = TestSignoff(
        control_test=control_test,
        signed_by=viewer,
        decision=decision,
        comment="" if comment is None else str(comment).strip(),
    )
    signoff.full_clean()
    signoff.save()

    new_status = (
        ControlTest.Status.SIGNED_OFF
        if decision == TestSignoff.Decision.APPROVED
        else ControlTest.Status.RETURNED
    )
    control_test.status = new_status
    control_test.save(update_fields=["status"])

    return signoff
