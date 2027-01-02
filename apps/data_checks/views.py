"""The Data tab API of a project: templates, uploads, checks, runs and flagged rows.

Everything sits under ``/api/projects/<project_id>/data/``. The views only translate HTTP; the
rules (organization, assignment, role, validation) live in ``apps.data_checks.services``.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404, HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.data_checks import services
from apps.data_checks.enums import Dataset
from apps.data_checks.models import DataUpload
from apps.data_checks.serializers import (
    DataCheckRunSerializer,
    DataUploadSerializer,
    FlaggedRecordSerializer,
)
from apps.data_checks.templates import template_csv, template_filename
from apps.data_checks.validation import MAX_DATA_ROWS, MAX_REPORTED_ISSUES, MAX_UPLOAD_BYTES

DEFAULT_PAGE_SIZE = 200
MAX_PAGE_SIZE = 1000


def _raise_validation(error: DjangoValidationError):
    if hasattr(error, "message_dict"):
        detail = error.message_dict
    else:
        detail = {"non_field_errors": error.messages}
    raise DRFValidationError(detail) from error


def _list_runs(request, project_id: int) -> Response:
    try:
        runs = services.list_runs(
            actor_membership=request.membership,
            project_id=project_id,
            check=request.query_params.get("check"),
        )
    except DjangoValidationError as error:
        _raise_validation(error)
    return Response(DataCheckRunSerializer(runs, many=True).data)


def _page_params(request) -> tuple[int, int]:
    values = {}
    for name, default, maximum in (
        ("limit", DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE),
        ("offset", 0, None),
    ):
        raw = request.query_params.get(name, default)
        try:
            number = int(raw)
        except (TypeError, ValueError):
            raise DRFValidationError({name: "Must be a whole number."}) from None
        if number < 0 or (name == "limit" and number < 1):
            raise DRFValidationError({name: "Must be a positive whole number."})
        values[name] = min(number, maximum) if maximum else number
    return values["limit"], values["offset"]


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dataset_catalog(request, project_id):
    """The file types of the Data tab with their columns, and the upload limits."""
    services.require_project_access(actor_membership=request.membership, project_id=project_id)
    return Response(
        {
            "datasets": services.describe_datasets(),
            "limits": {
                "max_upload_bytes": MAX_UPLOAD_BYTES,
                "max_data_rows": MAX_DATA_ROWS,
                "max_reported_issues": MAX_REPORTED_ISSUES,
            },
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dataset_template(request, project_id, dataset):
    """Download the header and one example row of a file type as a CSV file."""
    services.require_project_access(actor_membership=request.membership, project_id=project_id)
    try:
        dataset_name = Dataset(dataset)
    except ValueError:
        raise Http404("Unknown file type.") from None
    response = HttpResponse(template_csv(dataset_name), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{template_filename(dataset_name)}"'
    return response


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def upload_list_create(request, project_id):
    """List uploads (newest first), or upload one CSV file as multipart ``dataset`` + ``file``."""
    if request.method == "GET":
        uploads = services.list_uploads(actor_membership=request.membership, project_id=project_id)
        return Response(DataUploadSerializer(uploads, many=True).data)

    dataset = (request.data.get("dataset") or "").strip()
    uploaded = request.FILES.get("file")
    errors = {}
    if not dataset:
        errors["dataset"] = ["Choose which file this is."]
    if uploaded is None:
        errors["file"] = ["Choose a CSV file to upload."]
    if errors:
        raise DRFValidationError(errors)

    try:
        upload = services.upload_dataset(
            actor_membership=request.membership,
            project_id=project_id,
            dataset=dataset,
            original_name=uploaded.name,
            content=uploaded.read(MAX_UPLOAD_BYTES + 1),
        )
    except DjangoValidationError as error:
        _raise_validation(error)

    data = DataUploadSerializer(upload).data
    if upload.status == DataUpload.Status.REJECTED:
        first = (upload.validation_errors or [{}])[0].get("message", "The file is not valid.")
        return Response(
            {"detail": f"The file was rejected. {first}", "upload": data},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return Response(data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def upload_detail(request, project_id, upload_id):
    upload = services.get_upload(
        actor_membership=request.membership, project_id=project_id, upload_id=upload_id
    )
    return Response(DataUploadSerializer(upload).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def upload_rows(request, project_id, upload_id):
    """One page of the rows of an accepted upload, to pick samples from.

    ``{"count", "limit", "offset", "results": [{"row_number", "record_key", "values"}]}``.
    """
    services.require_sample_access(actor_membership=request.membership, project_id=project_id)
    limit, offset = _page_params(request)
    try:
        count, rows = services.list_upload_rows(
            actor_membership=request.membership,
            project_id=project_id,
            upload_id=upload_id,
            limit=limit,
            offset=offset,
        )
    except DjangoValidationError as error:
        _raise_validation(error)
    return Response({"count": count, "limit": limit, "offset": offset, "results": rows})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def check_list(request, project_id):
    """The six checks, the files each needs, and whether this project can run it now."""
    return Response(
        services.list_checks(actor_membership=request.membership, project_id=project_id)
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def run_list_create(request, project_id):
    """List runs (``?check=`` filters), or run a check: JSON ``{"check": "...", "params": {}}``."""
    if request.method == "GET":
        return _list_runs(request, project_id)

    check = request.data.get("check")
    if not isinstance(check, str) or not check.strip():
        raise DRFValidationError({"check": ["Choose a check to run."]})
    try:
        run = services.run_data_check(
            actor_membership=request.membership,
            project_id=project_id,
            check=check.strip(),
            params=request.data.get("params"),
        )
    except DjangoValidationError as error:
        _raise_validation(error)
    run = services.get_run(
        actor_membership=request.membership, project_id=project_id, run_id=run.pk
    )
    return Response(DataCheckRunSerializer(run).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def run_detail(request, project_id, run_id):
    run = services.get_run(
        actor_membership=request.membership, project_id=project_id, run_id=run_id
    )
    return Response(DataCheckRunSerializer(run).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def flagged_list(request, project_id, run_id):
    """One page of flagged rows of a run: ``{"count", "limit", "offset", "results"}``."""
    limit, offset = _page_params(request)
    count, records = services.list_flagged_records(
        actor_membership=request.membership,
        project_id=project_id,
        run_id=run_id,
        limit=limit,
        offset=offset,
    )
    return Response(
        {
            "count": count,
            "limit": limit,
            "offset": offset,
            "results": FlaggedRecordSerializer(records, many=True).data,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def flagged_detail(request, project_id, run_id, flagged_id):
    record = services.get_flagged_record(
        actor_membership=request.membership,
        project_id=project_id,
        run_id=run_id,
        flagged_id=flagged_id,
    )
    return Response(FlaggedRecordSerializer(record).data)
