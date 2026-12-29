from apps.accounts.models import Membership

ACTIVE_ORGANIZATION_SESSION_KEY = "active_organization_id"


class TenantContextMiddleware:
    """
    Resolve the authenticated user's active organization
    and attach the verified membership to the request.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Default to no organization context.
        request.organization = None
        request.membership = None

        user = request.user

        # Anonymous or disabled users cannot access tenant context.
        if not user.is_authenticated or not user.is_active:
            request.session.pop(ACTIVE_ORGANIZATION_SESSION_KEY, None)
            return self.get_response(request)

        # Always fetch current memberships from the database.
        memberships = list(
            Membership.objects.filter(
                user_id=user.pk,
                status=Membership.Status.ACTIVE,
            )
            .select_related("organization")
            .order_by("pk")
        )

        membership = None

        if len(memberships) == 1:
            # A single active membership means automatic selection.
            membership = memberships[0]

        elif len(memberships) > 1:
            # Multiple memberships require an explicit selection.
            selected_organization_id = request.session.get(ACTIVE_ORGANIZATION_SESSION_KEY)

            try:
                selected_organization_id = int(selected_organization_id)
            except (TypeError, ValueError):
                selected_organization_id = None

            membership = next(
                (item for item in memberships if item.organization_id == selected_organization_id),
                None,
            )

        if membership is not None:
            request.membership = membership
            request.organization = membership.organization

            # Store the verified selection.
            request.session[ACTIVE_ORGANIZATION_SESSION_KEY] = membership.organization_id
        else:
            # Clear invalid, inactive or stale selections.
            request.session.pop(ACTIVE_ORGANIZATION_SESSION_KEY, None)

        return self.get_response(request)
