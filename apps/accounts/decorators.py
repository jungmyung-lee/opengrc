from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from apps.accounts.models import Membership


def organization_required(view_func):
    """
    Require an authenticated user with a verified active
    membership in the selected organization.
    """

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = request.user

        # Anonymous users must authenticate first.
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        # Disabled accounts cannot access the application.
        if not user.is_active:
            return HttpResponseForbidden("Your account is inactive.")

        active_memberships = Membership.objects.filter(
            user_id=user.pk,
            status=Membership.Status.ACTIVE,
        )

        membership = getattr(request, "membership", None)
        organization = getattr(request, "organization", None)

        # No context: distinguish between users who need
        # organization selection and users with no access.
        if membership is None or organization is None:
            if active_memberships.count() > 1:
                return redirect("accounts:organization-picker")

            return HttpResponseForbidden("No active organization context.")

        # Verify the membership against the database.
        # Never trust the objects attached to the request alone.
        verified_membership = (
            active_memberships.filter(
                pk=membership.pk,
                organization_id=organization.pk,
            )
            .select_related("organization")
            .first()
        )

        if verified_membership is None:
            return HttpResponseForbidden("Invalid organization membership.")

        # Replace request objects with freshly verified records.
        request.membership = verified_membership
        request.organization = verified_membership.organization

        return view_func(request, *args, **kwargs)

    return wrapper
