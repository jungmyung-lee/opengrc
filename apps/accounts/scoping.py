from django.shortcuts import get_object_or_404

from apps.accounts.models import Membership


def organization_scoped_queryset(
    request,
    queryset,
    *,
    organization_lookup="organization",
):
    """
    Restrict a queryset to the request's verified active organization.

    organization_lookup:
        "organization"           Direct organization ownership.
        "project__organization"  Ownership through a project.
    """

    user = getattr(request, "user", None)
    membership = getattr(request, "membership", None)
    organization = getattr(request, "organization", None)

    # Require an authenticated and active user.
    if user is None or not user.is_authenticated or not user.is_active:
        return queryset.none()

    # Require valid tenant context.
    if (
        membership is None
        or membership.pk is None
        or organization is None
        or organization.pk is None
    ):
        return queryset.none()

    if not isinstance(organization_lookup, str) or not organization_lookup:
        raise ValueError("A valid organization_lookup is required.")

    # Revalidate membership against the database.
    # This catches revoked or modified memberships even when
    # request.membership contains stale data.
    verified_membership = (
        Membership.objects.filter(
            pk=membership.pk,
            user_id=user.pk,
            organization_id=organization.pk,
            status=Membership.Status.ACTIVE,
        )
        .only("pk")
        .first()
    )

    if verified_membership is None:
        return queryset.none()

    # Apply organization-level filtering.
    lookup = f"{organization_lookup}__pk"

    return queryset.filter(**{lookup: organization.pk})


def get_organization_scoped_object_or_404(
    request,
    queryset,
    *,
    organization_lookup="organization",
    **filters,
):
    """
    Retrieve an object only within the current organization.
    Returns 404 when the object is outside the tenant boundary.
    """

    scoped_queryset = organization_scoped_queryset(
        request,
        queryset,
        organization_lookup=organization_lookup,
    )

    return get_object_or_404(scoped_queryset, **filters)
