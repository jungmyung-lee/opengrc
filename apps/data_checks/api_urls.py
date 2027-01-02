"""API routes of the Data tab, included by ``apps.api.urls`` under ``projects/<id>/data/``."""

from django.urls import path

from apps.data_checks import views

urlpatterns = [
    path("datasets/", views.dataset_catalog, name="data-datasets"),
    path("datasets/<str:dataset>/template/", views.dataset_template, name="data-template"),
    path("uploads/", views.upload_list_create, name="data-upload-list"),
    path("uploads/<int:upload_id>/", views.upload_detail, name="data-upload-detail"),
    path("uploads/<int:upload_id>/rows/", views.upload_rows, name="data-upload-rows"),
    path("checks/", views.check_list, name="data-check-list"),
    path("runs/", views.run_list_create, name="data-run-list"),
    path("runs/<int:run_id>/", views.run_detail, name="data-run-detail"),
    path("runs/<int:run_id>/flagged/", views.flagged_list, name="data-flagged-list"),
    path(
        "runs/<int:run_id>/flagged/<int:flagged_id>/",
        views.flagged_detail,
        name="data-flagged-detail",
    ),
]
