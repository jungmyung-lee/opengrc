from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.decorators import organization_required
from apps.accounts.middleware import ACTIVE_ORGANIZATION_SESSION_KEY
from apps.accounts.models import Membership


class OpenGRCLoginView(LoginView):
    template_name = "accounts/login.html"

    def get_success_url(self):
        return reverse("accounts:post-login")


@login_required
def post_login(request):
    if not request.user.is_active:
        return render(
            request,
            "accounts/access_denied.html",
            status=403,
        )

    active_count = Membership.objects.filter(
        user=request.user,
        status=Membership.Status.ACTIVE,
    ).count()

    if active_count == 0:
        return render(
            request,
            "accounts/access_denied.html",
            status=403,
        )

    if request.membership is None:
        return redirect("accounts:organization-picker")

    return redirect("accounts:organization-home")


@organization_required
def organization_home(request):
    return render(
        request,
        "accounts/organization_home.html",
        {
            "organization": request.organization,
            "membership": request.membership,
        },
    )


@login_required
def organization_picker(request):
    if not request.user.is_active:
        raise Http404

    active_memberships = (
        Membership.objects.filter(
            user=request.user,
            status=Membership.Status.ACTIVE,
        )
        .select_related("organization")
        .order_by("organization__name")
    )

    if request.method == "POST":
        raw_membership_id = request.POST.get("membership_id")

        try:
            membership_id = int(raw_membership_id)
        except (TypeError, ValueError) as exc:
            raise Http404("Invalid membership.") from exc

        membership = get_object_or_404(
            active_memberships,
            pk=membership_id,
        )

        request.session[ACTIVE_ORGANIZATION_SESSION_KEY] = membership.organization_id

        return redirect("accounts:organization-home")

    return render(
        request,
        "accounts/organization_picker.html",
        {
            "memberships": active_memberships,
            "selected_membership_id": (request.membership.pk if request.membership else None),
        },
    )
