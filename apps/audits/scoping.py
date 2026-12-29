from django.shortcuts import get_object_or_404

from apps.accounts.models import Membership
from apps.accounts.permissions import can
from apps.accounts.scoping import organization_scoped_queryset
from apps.audits.models import Project


def accessible_project_queryset(request):
    """
    Return projects the current membership is allowed to view.

    Admins see all projects in their active organization.
    Other permitted roles see only projects assigned to them.
    """

    queryset = organization_scoped_queryset(
        request,
        Project.objects.all(),
    )

    # Reuse the centralized role permission matrix.
    if not can(request, "view_projects"):
        return queryset.none()

    # Refresh membership role and status from the database.
    membership = (
        Membership.objects.filter(
            pk=request.membership.pk,
            user_id=request.user.pk,
            organization_id=request.organization.pk,
            status=Membership.Status.ACTIVE,
        )
        .only("pk", "role")
        .first()
    )

    if membership is None:
        return queryset.none()

    # Admins can see all projects in the active organization.
    if membership.role == Membership.Role.ADMIN:
        return queryset

    # Other permitted roles can see only their assigned projects.
    return queryset.filter(
        assignments__membership_id=membership.pk,
        assignments__revoked_at__isnull=True,
    ).distinct()


def get_accessible_project_or_404(request, project_id):
    """
    Retrieve a project only if the current membership can access it.

    Returns 404 for unassigned or cross-organization projects.
    """
    return get_object_or_404(
        accessible_project_queryset(request),
        pk=project_id,
    )
