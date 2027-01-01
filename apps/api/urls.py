from django.urls import include, path

from apps.api import views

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
    path("projects/<int:project_id>/data/", include("apps.data_checks.api_urls")),
]
