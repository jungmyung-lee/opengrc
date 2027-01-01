from django.urls import include, path

from apps.api import audit_views, views

app_name = "api"

urlpatterns = [
    path("health/", views.health_check, name="health"),
    path("me/", views.current_user, name="me"),
    path("csrf/", views.csrf_cookie, name="csrf"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path(
        "organizations/switch/",
        views.switch_organization,
        name="switch-organization",
    ),
    path(
        "project-types/",
        views.project_type_list_create,
        name="project-type-list",
    ),
    path(
        "project-types/<int:project_type_id>/",
        views.project_type_detail,
        name="project-type-detail",
    ),
    path(
        "projects/",
        views.project_list_create,
        name="project-list",
    ),
    path(
        "projects/<int:project_id>/",
        views.project_detail,
        name="project-detail",
    ),
    path("projects/<int:project_id>/data/", include("apps.data_checks.api_urls")),
    path(
        "projects/<int:project_id>/assignments/",
        views.project_assignment_list_create,
        name="project-assignment-list",
    ),
    path(
        "projects/<int:project_id>/assignments/<int:assignment_id>/revoke/",
        views.project_assignment_revoke,
        name="project-assignment-revoke",
    ),
    path(
        "members/",
        views.member_list,
        name="member-list",
    ),
    path(
        "members/<int:membership_id>/role/",
        views.member_role_update,
        name="member-role-update",
    ),
    path(
        "members/<int:membership_id>/status/",
        views.member_status_update,
        name="member-status-update",
    ),
    path(
        "members/<int:membership_id>/rehire/",
        views.member_rehire,
        name="member-rehire",
    ),
    path(
        "members/<int:membership_id>/history/",
        views.member_history,
        name="member-history",
    ),
    # Objectives
    path(
        "projects/<int:project_id>/objectives/",
        audit_views.objective_list_create,
        name="objective-list",
    ),
    path(
        "projects/<int:project_id>/objectives/<int:objective_id>/",
        audit_views.objective_detail,
        name="objective-detail",
    ),
    # Risks
    path(
        "projects/<int:project_id>/risks/",
        audit_views.risk_list_create,
        name="risk-list",
    ),
    path(
        "projects/<int:project_id>/risks/<int:risk_id>/",
        audit_views.risk_detail,
        name="risk-detail",
    ),
    # Controls
    path(
        "projects/<int:project_id>/controls/",
        audit_views.control_list_create,
        name="control-list",
    ),
    path(
        "projects/<int:project_id>/controls/<int:control_id>/",
        audit_views.control_detail,
        name="control-detail",
    ),
    # Risk-Control Links
    path(
        "projects/<int:project_id>/risk-controls/",
        audit_views.risk_control_list_create,
        name="risk-control-list",
    ),
    path(
        "projects/<int:project_id>/risk-controls/<int:link_id>/",
        audit_views.risk_control_delete,
        name="risk-control-delete",
    ),
    # Control Tests
    path(
        "projects/<int:project_id>/control-tests/",
        audit_views.control_test_list_create,
        name="control-test-list",
    ),
    path(
        "projects/<int:project_id>/control-tests/<int:control_test_id>/",
        audit_views.control_test_detail,
        name="control-test-detail",
    ),
    path(
        "projects/<int:project_id>/control-tests/<int:control_test_id>/start/",
        audit_views.control_test_start,
        name="control-test-start",
    ),
    path(
        "projects/<int:project_id>/control-tests/<int:control_test_id>/submit/",
        audit_views.control_test_submit,
        name="control-test-submit",
    ),
    # Test Sign-offs
    path(
        "projects/<int:project_id>/control-tests/<int:control_test_id>/signoffs/",
        audit_views.test_signoff_list_create,
        name="test-signoff-list",
    ),
    # Samples
    path(
        "projects/<int:project_id>/control-tests/<int:control_test_id>/samples/",
        audit_views.sample_list_create,
        name="sample-list",
    ),
    path(
        "projects/<int:project_id>/samples/<int:sample_id>/",
        audit_views.sample_detail,
        name="sample-detail",
    ),
    # Evidence
    path(
        "projects/<int:project_id>/samples/<int:sample_id>/evidence/",
        audit_views.evidence_list_create,
        name="evidence-list",
    ),
    path(
        "projects/<int:project_id>/evidence/<int:evidence_id>/",
        audit_views.evidence_detail,
        name="evidence-detail",
    ),
    path(
        "projects/<int:project_id>/evidence/<int:evidence_id>/download/",
        audit_views.evidence_download,
        name="evidence-download",
    ),
]
