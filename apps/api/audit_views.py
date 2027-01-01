from django.core.exceptions import PermissionDenied, SuspiciousFileOperation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import FileResponse, Http404
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import can_membership
from apps.api.audit_serializers import (
    ControlSerializer,
    ControlTestSerializer,
    EvidenceSerializer,
    EvidenceUploadSerializer,
    ObjectiveSerializer,
    RiskControlSerializer,
    RiskSerializer,
    SampleSerializer,
    TestSignoffSerializer,
)
from apps.audits import planning_services, testing_services
from apps.audits.models import Control, ControlTest, Objective, Risk, Sample
from apps.audits.planning_services import ConflictError


def _raise_api_validation_error(exc):
    if hasattr(exc, "message_dict"):
        detail = exc.message_dict
    else:
        detail = {"non_field_errors": exc.messages}
    raise DRFValidationError(detail) from exc


def _parse_optional_int_param(request, param_name):
    raw = request.query_params.get(param_name)
    if raw is None or raw == "":
        return None
    if not raw.isdigit():
        raise DRFValidationError({param_name: "Must be a positive integer."})
    value = int(raw)
    if value <= 0:
        raise DRFValidationError({param_name: "Must be a positive integer."})
    return value


# ---------- Objectives ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def objective_list_create(request, project_id):
    if request.method == "GET":
        objectives = planning_services.list_objectives(
            actor_membership=request.membership,
            project_id=project_id,
        )
        return Response(ObjectiveSerializer(objectives, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="plan_objectives",
    )

    serializer = ObjectiveSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        objective = planning_services.create_objective(
            actor_membership=request.membership,
            project_id=project.pk,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        ObjectiveSerializer(objective).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def objective_detail(request, project_id, objective_id):
    if request.method == "GET":
        objective = planning_services.get_objective(
            actor_membership=request.membership,
            project_id=project_id,
            objective_id=objective_id,
        )
        return Response(ObjectiveSerializer(objective).data)

    if request.method == "DELETE":
        try:
            planning_services.delete_objective(
                actor_membership=request.membership,
                project_id=project_id,
                objective_id=objective_id,
            )
        except ConflictError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="plan_objectives",
    )
    if not Objective.objects.filter(pk=objective_id, project=project).exists():
        raise Http404("Objective not found.")

    serializer = ObjectiveSerializer(data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)

    try:
        objective = planning_services.update_objective(
            actor_membership=request.membership,
            project_id=project.pk,
            objective_id=objective_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ObjectiveSerializer(objective).data)


# ---------- Risks ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def risk_list_create(request, project_id):
    if request.method == "GET":
        objective_id = _parse_optional_int_param(request, "objective_id")
        risks = planning_services.list_risks(
            actor_membership=request.membership,
            project_id=project_id,
            objective_id=objective_id,
        )
        return Response(RiskSerializer(risks, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="manage_risks_controls",
    )

    serializer = RiskSerializer(
        data=request.data,
        context={"project_id": project.pk},
    )
    serializer.is_valid(raise_exception=True)

    try:
        risk = planning_services.create_risk(
            actor_membership=request.membership,
            project_id=project.pk,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        RiskSerializer(risk).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def risk_detail(request, project_id, risk_id):
    if request.method == "GET":
        risk = planning_services.get_risk(
            actor_membership=request.membership,
            project_id=project_id,
            risk_id=risk_id,
        )
        return Response(RiskSerializer(risk).data)

    if request.method == "DELETE":
        try:
            planning_services.delete_risk(
                actor_membership=request.membership,
                project_id=project_id,
                risk_id=risk_id,
            )
        except ConflictError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="manage_risks_controls",
    )
    if not Risk.objects.filter(pk=risk_id, objective__project=project).exists():
        raise Http404("Risk not found.")

    serializer = RiskSerializer(
        data=request.data,
        partial=True,
        context={"project_id": project.pk},
    )
    serializer.is_valid(raise_exception=True)

    try:
        risk = planning_services.update_risk(
            actor_membership=request.membership,
            project_id=project.pk,
            risk_id=risk_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(RiskSerializer(risk).data)


# ---------- Controls ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def control_list_create(request, project_id):
    if request.method == "GET":
        controls = planning_services.list_controls(
            actor_membership=request.membership,
            project_id=project_id,
        )
        return Response(ControlSerializer(controls, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="manage_risks_controls",
    )

    serializer = ControlSerializer(
        data=request.data,
        context={"organization_id": project.organization_id},
    )
    serializer.is_valid(raise_exception=True)

    try:
        control = planning_services.create_control(
            actor_membership=request.membership,
            project_id=project.pk,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        ControlSerializer(control).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def control_detail(request, project_id, control_id):
    if request.method == "GET":
        control = planning_services.get_control(
            actor_membership=request.membership,
            project_id=project_id,
            control_id=control_id,
        )
        return Response(ControlSerializer(control).data)

    if request.method == "DELETE":
        try:
            planning_services.delete_control(
                actor_membership=request.membership,
                project_id=project_id,
                control_id=control_id,
            )
        except ConflictError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="manage_risks_controls",
    )
    if not Control.objects.filter(pk=control_id, project=project).exists():
        raise Http404("Control not found.")

    serializer = ControlSerializer(
        data=request.data,
        partial=True,
        context={"organization_id": project.organization_id},
    )
    serializer.is_valid(raise_exception=True)

    try:
        control = planning_services.update_control(
            actor_membership=request.membership,
            project_id=project.pk,
            control_id=control_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ControlSerializer(control).data)


# ---------- Risk-Control Links ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def risk_control_list_create(request, project_id):
    if request.method == "GET":
        risk_id = _parse_optional_int_param(request, "risk_id")
        control_id = _parse_optional_int_param(request, "control_id")
        links = planning_services.list_risk_controls(
            actor_membership=request.membership,
            project_id=project_id,
            risk_id=risk_id,
            control_id=control_id,
        )
        return Response(RiskControlSerializer(links, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="manage_risks_controls",
    )

    serializer = RiskControlSerializer(
        data=request.data,
        context={"project_id": project.pk},
    )
    serializer.is_valid(raise_exception=True)

    try:
        link = planning_services.link_risk_control(
            actor_membership=request.membership,
            project_id=project.pk,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        RiskControlSerializer(link).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def risk_control_delete(request, project_id, link_id):
    planning_services.unlink_risk_control(
        actor_membership=request.membership,
        project_id=project_id,
        link_id=link_id,
    )
    return Response(status=status.HTTP_204_NO_CONTENT)


# ---------- Control Tests ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def control_test_list_create(request, project_id):
    if request.method == "GET":
        control_id = _parse_optional_int_param(request, "control_id")
        test_status = request.query_params.get("status") or None
        control_tests = testing_services.list_control_tests(
            actor_membership=request.membership,
            project_id=project_id,
            control_id=control_id,
            status=test_status,
        )
        return Response(ControlTestSerializer(control_tests, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="perform_tests",
    )

    serializer = ControlTestSerializer(
        data=request.data,
        context={"project_id": project.pk},
    )
    serializer.is_valid(raise_exception=True)

    try:
        control_test = testing_services.create_control_test(
            actor_membership=request.membership,
            project_id=project.pk,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        ControlTestSerializer(control_test).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def control_test_detail(request, project_id, control_test_id):
    if request.method == "GET":
        control_test = testing_services.get_control_test(
            actor_membership=request.membership,
            project_id=project_id,
            control_test_id=control_test_id,
        )
        return Response(ControlTestSerializer(control_test).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="perform_tests",
    )
    if not ControlTest.objects.filter(pk=control_test_id, control__project=project).exists():
        raise Http404("Control test not found.")

    serializer = ControlTestSerializer(
        data=request.data,
        partial=True,
        context={"project_id": project.pk},
    )
    serializer.is_valid(raise_exception=True)

    try:
        control_test = testing_services.update_control_test(
            actor_membership=request.membership,
            project_id=project.pk,
            control_test_id=control_test_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ControlTestSerializer(control_test).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def control_test_start(request, project_id, control_test_id):
    try:
        control_test = testing_services.start_control_test(
            actor_membership=request.membership,
            project_id=project_id,
            control_test_id=control_test_id,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ControlTestSerializer(control_test).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def control_test_submit(request, project_id, control_test_id):
    try:
        control_test = testing_services.submit_control_test(
            actor_membership=request.membership,
            project_id=project_id,
            control_test_id=control_test_id,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ControlTestSerializer(control_test).data)


# ---------- Samples ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def sample_list_create(request, project_id, control_test_id):
    if request.method == "GET":
        samples = testing_services.list_samples(
            actor_membership=request.membership,
            project_id=project_id,
            control_test_id=control_test_id,
        )
        return Response(SampleSerializer(samples, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="perform_tests",
    )
    if not ControlTest.objects.filter(pk=control_test_id, control__project=project).exists():
        raise Http404("Control test not found.")

    serializer = SampleSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        sample = testing_services.create_sample(
            actor_membership=request.membership,
            project_id=project.pk,
            control_test_id=control_test_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        SampleSerializer(sample).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def sample_detail(request, project_id, sample_id):
    if request.method == "GET":
        sample = testing_services.get_sample(
            actor_membership=request.membership,
            project_id=project_id,
            sample_id=sample_id,
        )
        return Response(SampleSerializer(sample).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="perform_tests",
    )
    if not Sample.objects.filter(pk=sample_id, control_test__control__project=project).exists():
        raise Http404("Sample not found.")

    serializer = SampleSerializer(data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)

    try:
        sample = testing_services.update_sample(
            actor_membership=request.membership,
            project_id=project.pk,
            sample_id=sample_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(SampleSerializer(sample).data)


# ---------- Evidence ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def evidence_list_create(request, project_id, sample_id):
    if request.method == "GET":
        items = testing_services.list_evidence(
            actor_membership=request.membership,
            project_id=project_id,
            sample_id=sample_id,
        )
        return Response(EvidenceSerializer(items, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="upload_test_evidence",
    )
    if not Sample.objects.filter(pk=sample_id, control_test__control__project=project).exists():
        raise Http404("Sample not found.")

    serializer = EvidenceUploadSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        evidence = testing_services.upload_evidence(
            actor_membership=request.membership,
            project_id=project.pk,
            sample_id=sample_id,
            uploaded_file=serializer.validated_data["file"],
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        EvidenceSerializer(evidence).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def evidence_detail(request, project_id, evidence_id):
    evidence = testing_services.get_evidence(
        actor_membership=request.membership,
        project_id=project_id,
        evidence_id=evidence_id,
    )
    return Response(EvidenceSerializer(evidence).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def evidence_download(request, project_id, evidence_id):
    evidence = testing_services.get_evidence(
        actor_membership=request.membership,
        project_id=project_id,
        evidence_id=evidence_id,
    )
    try:
        file_handle = evidence.file.open("rb")
    except (FileNotFoundError, OSError, SuspiciousFileOperation) as exc:
        raise Http404("Evidence file not found.") from exc

    response = FileResponse(
        file_handle,
        as_attachment=True,
        filename=evidence.original_name,
        content_type=evidence.content_type or "application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------- Test Sign-off ----------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def test_signoff_list_create(request, project_id, control_test_id):
    if request.method == "GET":
        signoffs = testing_services.list_test_signoffs(
            actor_membership=request.membership,
            project_id=project_id,
            control_test_id=control_test_id,
        )
        return Response(TestSignoffSerializer(signoffs, many=True).data)

    project = planning_services.authorize_project_action(
        actor_membership=request.membership,
        project_id=project_id,
        permission="view_projects",
    )
    control_test = ControlTest.objects.filter(pk=control_test_id, control__project=project).first()
    if control_test is None:
        raise Http404("Control test not found.")
    if not can_membership(request.membership, "approve_signoffs", control_test):
        raise PermissionDenied("You cannot approve or sign off this control test.")

    serializer = TestSignoffSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        signoff = testing_services.create_test_signoff(
            actor_membership=request.membership,
            project_id=project.pk,
            control_test_id=control_test_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        TestSignoffSerializer(signoff).data,
        status=status.HTTP_201_CREATED,
    )
