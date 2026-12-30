from apps.accounts.models import Membership

ROLE_PERMISSIONS = {
    Membership.Role.ADMIN: {
        "manage_users",
        "manage_memberships",
        "manage_organization_settings",
        "manage_projects",
        "manage_project_types",
        "view_project_types",
        "view_projects",
        "create_projects",
        "assign_project_team",
        "plan_objectives",
        "manage_risks_controls",
        "upload_csv",
        "run_data_checks",
        "perform_tests",
        "upload_test_evidence",
        "write_issues",
        "review_issues",
        "approve_signoffs",
        "create_actions",
        "assign_action_owners",
        "verify_actions",
        "close_actions",
        "export_reports",
        "view_issues_actions",
        "reply_on_actions",
        "upload_action_evidence",
        "update_assigned_actions",
        "view_ai_run_log",
        "view_change_history",
    },
    Membership.Role.PROJECT_MANAGER: {
        "view_projects",
        "create_projects",
        "manage_projects",
        "view_project_types",
        "assign_project_team",
        "plan_objectives",
        "manage_risks_controls",
        "upload_csv",
        "run_data_checks",
        "review_issues",
        "approve_signoffs",
        "create_actions",
        "assign_action_owners",
        "verify_actions",
        "close_actions",
        "export_reports",
        "view_issues_actions",
        "view_ai_run_log",
        "view_change_history",
    },
    Membership.Role.AUDITOR: {
        "view_projects",
        "view_project_types",
        "manage_risks_controls",
        "upload_csv",
        "run_data_checks",
        "perform_tests",
        "upload_test_evidence",
        "write_issues",
        "create_actions",
        "verify_actions",
        "close_actions",
        "export_reports",
        "view_issues_actions",
        "view_ai_run_log",
        "view_change_history",
    },
    Membership.Role.VIEWER: {
        "view_projects",
        "view_project_types",
        "export_reports",
        "view_issues_actions",
    },
    Membership.Role.BUSINESS_USER: set(),
}


BUSINESS_USER_OWNED_ACTIONS = {
    "view_issues_actions",
    "reply_on_actions",
    "upload_action_evidence",
    "update_assigned_actions",
}


def can_membership(membership, action, resource=None):
    """
    Check whether an active membership can perform an action.

    This is the shared permission policy used by both request-level
    authorization and service-layer authorization.
    """
    if membership is None or membership.pk is None:
        return False

    if membership.status != Membership.Status.ACTIVE:
        return False

    if not membership.user.is_active:
        return False

    # Users cannot approve their own work, including Admins.
    if action == "approve_signoffs":
        if resource is None:
            return False

        performed_by_id = getattr(resource, "performed_by_id", None)

        if performed_by_id is None or performed_by_id == membership.pk:
            return False

    # Business Users can access only their own assigned resources.
    if membership.role == Membership.Role.BUSINESS_USER:
        if action not in BUSINESS_USER_OWNED_ACTIONS:
            return False

        if resource is None:
            return False

        return getattr(resource, "assignee_id", None) == membership.pk

    return action in ROLE_PERMISSIONS.get(membership.role, set())


def can(request, action, resource=None):
    """
    Check whether the current organization membership
    is allowed to perform an action.

    Deny by default.
    """

    user = getattr(request, "user", None)
    organization = getattr(request, "organization", None)
    request_membership = getattr(request, "membership", None)

    # Require an authenticated and active user.
    if user is None or not user.is_authenticated or not user.is_active:
        return False

    # Require a valid organization context.
    if (
        organization is None
        or organization.pk is None
        or request_membership is None
        or request_membership.pk is None
    ):
        return False

    # Fetch the current membership from the database.
    # Do not trust potentially stale role or status values
    # attached to the request.
    membership = (
        Membership.objects.filter(
            pk=request_membership.pk,
            user_id=user.pk,
            organization_id=organization.pk,
            status=Membership.Status.ACTIVE,
        )
        .select_related("user")
        .first()
    )

    if membership is None:
        return False

    return can_membership(membership, action, resource)
