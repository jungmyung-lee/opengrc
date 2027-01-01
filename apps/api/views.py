import json

from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts import services as account_services
from apps.accounts.middleware import ACTIVE_ORGANIZATION_SESSION_KEY
from apps.accounts.models import (
    Membership,
    MembershipRoleHistory,
    MembershipStatusHistory,
)
from apps.accounts.permissions import can
from apps.api.serializers import (
    MembershipRehireSerializer,
    MembershipRoleHistorySerializer,
    MembershipRoleUpdateSerializer,
    MembershipSerializer,
    MembershipStatusHistorySerializer,
    MembershipStatusUpdateSerializer,
    ProjectAssignmentCreateSerializer,
    ProjectAssignmentRevokeSerializer,
    ProjectAssignmentSerializer,
    ProjectSerializer,
    ProjectTypeSerializer,
)
from apps.audits import services
from apps.audits.models import ProjectAssignment


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response({"status": "ok"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def current_user(request):
    # Fetch only the user's currently active memberships.
    memberships = list(
        Membership.objects.filter(
            user=request.user,
            status=Membership.Status.ACTIVE,
        )
        .select_related("organization")
        .order_by("pk")
    )

    membership_data = [
        {
            "id": membership.pk,
            "organization": {
                "id": membership.organization.pk,
                "name": membership.organization.name,
            },
            "role": membership.role,
        }
        for membership in memberships
    ]

    # Use the organization context already verified by TenantContextMiddleware.
    active_membership = next(
        (
            membership
            for membership in memberships
            if request.membership is not None and membership.pk == request.membership.pk
        ),
        None,
    )

    active_organization = None

    if active_membership is not None:
        active_organization = {
            "id": active_membership.organization.pk,
            "name": active_membership.organization.name,
            "membership_id": active_membership.pk,
            "role": active_membership.role,
        }

    return Response(
        {
            "user": {
                "id": request.user.pk,
                "username": request.user.username,
                "email": request.user.email,
            },
            "memberships": membership_data,
            "active_organization": active_organization,
        }
    )


@require_GET
@ensure_csrf_cookie
def csrf_cookie(request):
    """Set the CSRF cookie for the frontend API client."""
    return JsonResponse({"detail": "CSRF cookie set."})


@require_POST
@csrf_protect
def login_view(request):
    """Authenticate a user and establish a Django session."""

    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"detail": "Invalid JSON request body."},
            status=400,
        )

    if not isinstance(payload, dict):
        return JsonResponse(
            {"detail": "Request body must be a JSON object."},
            status=400,
        )

    username = payload.get("username")
    password = payload.get("password")

    if (
        not isinstance(username, str)
        or not username.strip()
        or not isinstance(password, str)
        or not password
    ):
        return JsonResponse(
            {"detail": "Username and password are required."},
            status=400,
        )

    user = authenticate(
        request,
        username=username.strip(),
        password=password,
    )

    if user is None:
        return JsonResponse(
            {"detail": "Invalid username or password."},
            status=401,
        )

    login(request, user)

    return JsonResponse({"detail": "Login successful."})


@require_POST
@csrf_protect
def logout_view(request):
    """Clear the current authenticated session."""
    logout(request)

    return JsonResponse({"detail": "Logout successful."})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def switch_organization(request):
    """Switch the authenticated user's active organization."""

    # Validate the request body.
    if not isinstance(request.data, dict):
        return Response(
            {"detail": "A valid organization_id is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    raw_organization_id = request.data.get("organization_id")

    # Accept a positive integer or a string containing a positive integer.
    if isinstance(raw_organization_id, bool):
        organization_id = None
    elif isinstance(raw_organization_id, int):
        organization_id = raw_organization_id
    elif isinstance(raw_organization_id, str) and raw_organization_id.strip().isdigit():
        organization_id = int(raw_organization_id.strip())
    else:
        organization_id = None

    if organization_id is None or organization_id <= 0:
        return Response(
            {"detail": "A valid organization_id is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Resolve membership using the authenticated user.
    # Never trust an organization ID without checking membership ownership.
    membership = (
        Membership.objects.filter(
            user=request.user,
            organization_id=organization_id,
            status=Membership.Status.ACTIVE,
        )
        .select_related("organization")
        .first()
    )

    if membership is None:
        return Response(
            {"detail": "Not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Store only the organization ID belonging to the verified membership.
    request.session[ACTIVE_ORGANIZATION_SESSION_KEY] = membership.organization_id

    return Response(
        {
            "detail": "Organization switched.",
            "active_organization": {
                "id": membership.organization.pk,
                "name": membership.organization.name,
                "membership_id": membership.pk,
                "role": membership.role,
            },
        },
        status=status.HTTP_200_OK,
    )


def _raise_api_validation_error(exc):
    """
    Convert Django validation errors into DRF validation responses.
    """
    if hasattr(exc, "message_dict"):
        detail = exc.message_dict
    else:
        detail = {"non_field_errors": exc.messages}

    raise DRFValidationError(detail) from exc


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def project_type_list_create(request):
    """
    List or create ProjectTypes in the active organization.
    """

    if request.method == "GET":
        project_types = services.list_project_types(
            actor_membership=request.membership,
        )

        serializer = ProjectTypeSerializer(
            project_types,
            many=True,
        )

        return Response(serializer.data)

    serializer = ProjectTypeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        project_type = services.create_project_type(
            actor_membership=request.membership,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    response_serializer = ProjectTypeSerializer(project_type)

    return Response(
        response_serializer.data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def project_type_detail(request, project_type_id):
    """
    Retrieve or update a ProjectType in the active organization.
    """

    if request.method == "GET":
        project_type = services.get_project_type(
            actor_membership=request.membership,
            project_type_id=project_type_id,
        )

        serializer = ProjectTypeSerializer(project_type)

        return Response(serializer.data)

    serializer = ProjectTypeSerializer(
        data=request.data,
        partial=True,
    )
    serializer.is_valid(raise_exception=True)

    try:
        project_type = services.update_project_type(
            actor_membership=request.membership,
            project_type_id=project_type_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    response_serializer = ProjectTypeSerializer(project_type)

    return Response(response_serializer.data)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def project_list_create(request):
    """List or create projects in the active organization."""

    if request.method == "GET":
        projects = services.list_projects(
            actor_membership=request.membership,
        )

        serializer = ProjectSerializer(projects, many=True)
        return Response(serializer.data)

    serializer = ProjectSerializer(
        data=request.data,
        context={"request": request},
    )

    serializer.is_valid(raise_exception=True)

    try:
        project = services.create_project(
            actor_membership=request.membership,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        ProjectSerializer(project).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def project_detail(request, project_id):
    """Retrieve or update an accessible project."""

    if request.method == "GET":
        project = services.get_project(
            actor_membership=request.membership,
            project_id=project_id,
        )

        return Response(ProjectSerializer(project).data)

    serializer = ProjectSerializer(
        data=request.data,
        partial=True,
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)

    try:
        project = services.update_project(
            actor_membership=request.membership,
            project_id=project_id,
            **serializer.validated_data,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ProjectSerializer(project).data)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def project_assignment_list_create(request, project_id):
    """List assignment history or assign a member to a project."""

    if request.method == "GET":
        assignments = services.list_project_assignments(
            actor_membership=request.membership,
            project_id=project_id,
        )

        serializer = ProjectAssignmentSerializer(
            assignments,
            many=True,
        )

        return Response(serializer.data)

    # Only POST needs the project object.
    project = services.get_project(
        actor_membership=request.membership,
        project_id=project_id,
    )

    serializer = ProjectAssignmentCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    membership = (
        Membership.objects.filter(
            pk=serializer.validated_data["membership_id"],
            organization_id=request.membership.organization_id,
        )
        .select_related("user")
        .first()
    )

    if membership is None:
        raise Http404("Member not found.")

    try:
        assignment = services.assign_project_member(
            actor_membership=request.membership,
            project=project,
            target_membership=membership,
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(
        ProjectAssignmentSerializer(assignment).data,
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def project_assignment_revoke(request, project_id, assignment_id):
    """Revoke an assignment while preserving its history."""

    project = services.get_project(
        actor_membership=request.membership,
        project_id=project_id,
    )

    serializer = ProjectAssignmentRevokeSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    assignment = (
        ProjectAssignment.objects.filter(
            pk=assignment_id,
            project=project,
        )
        .select_related("membership__user")
        .first()
    )

    if assignment is None:
        raise Http404("Assignment not found.")

    try:
        revoked_assignment = services.revoke_project_member(
            actor_membership=request.membership,
            project=project,
            target_membership=assignment.membership,
            assignment_id=assignment.pk,
            reason=serializer.validated_data.get("reason", ""),
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(ProjectAssignmentSerializer(revoked_assignment).data)


def _get_organization_membership(request, membership_id):
    """
    Retrieve a membership belonging to the active organization.

    A membership from another organization is deliberately
    indistinguishable from a nonexistent membership.
    """
    membership = (
        Membership.objects.filter(
            pk=membership_id,
            organization_id=request.membership.organization_id,
        )
        .select_related("user", "organization")
        .first()
    )

    if membership is None:
        raise Http404("Member not found.")

    return membership


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def member_list(request):
    """List all memberships in the active organization."""

    if not can(request, "manage_memberships"):
        raise PermissionDenied("Only Admins can manage memberships.")

    memberships = (
        Membership.objects.filter(
            organization_id=request.membership.organization_id,
        )
        .select_related("user")
        .order_by("pk")
    )

    serializer = MembershipSerializer(memberships, many=True)

    return Response(serializer.data)


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def member_role_update(request, membership_id):
    """Change a member's role."""

    if not can(request, "manage_memberships"):
        raise PermissionDenied("Only active Admins can manage memberships.")

    target_membership = _get_organization_membership(
        request,
        membership_id,
    )

    serializer = MembershipRoleUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        membership = account_services.change_membership_role(
            actor_membership=request.membership,
            target_membership=target_membership,
            new_role=serializer.validated_data["role"],
            reason=serializer.validated_data["reason"],
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(MembershipSerializer(membership).data)


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def member_status_update(request, membership_id):
    """Change a member's status."""

    if not can(request, "manage_memberships"):
        raise PermissionDenied("Only active Admins can manage memberships.")

    target_membership = _get_organization_membership(
        request,
        membership_id,
    )

    serializer = MembershipStatusUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        membership = account_services.change_membership_status(
            actor_membership=request.membership,
            target_membership=target_membership,
            new_status=serializer.validated_data["status"],
            reason=serializer.validated_data["reason"],
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(MembershipSerializer(membership).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def member_rehire(request, membership_id):
    """Rehire a membership with LEAVER status."""

    if not can(request, "manage_memberships"):
        raise PermissionDenied("Only active Admins can manage memberships.")

    target_membership = _get_organization_membership(
        request,
        membership_id,
    )

    serializer = MembershipRehireSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        membership = account_services.rehire_membership(
            actor_membership=request.membership,
            target_membership=target_membership,
            reason=serializer.validated_data["reason"],
        )
    except DjangoValidationError as exc:
        _raise_api_validation_error(exc)

    return Response(MembershipSerializer(membership).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def member_history(request, membership_id):
    """Return combined chronological role and status history."""

    if not can(request, "manage_memberships"):
        raise PermissionDenied("Only Admins can view membership history.")

    membership = _get_organization_membership(
        request,
        membership_id,
    )

    role_history = MembershipRoleHistory.objects.filter(
        membership=membership,
    ).select_related("changed_by__user")

    status_history = MembershipStatusHistory.objects.filter(
        membership=membership,
    ).select_related("changed_by__user")

    history = []

    for entry in role_history:
        history.append(
            {
                "timestamp": entry.created_at,
                "type": "role",
                "data": entry,
            }
        )

    for entry in status_history:
        history.append(
            {
                "timestamp": entry.created_at,
                "type": "status",
                "data": entry,
            }
        )

    history.sort(
        key=lambda entry: entry["timestamp"],
        reverse=True,
    )

    response_data = []

    for entry in history:
        serializer_class = (
            MembershipRoleHistorySerializer
            if entry["type"] == "role"
            else MembershipStatusHistorySerializer
        )

        response_data.append(
            {
                **serializer_class(entry["data"]).data,
                "type": entry["type"],
            }
        )

    return Response(response_data)
