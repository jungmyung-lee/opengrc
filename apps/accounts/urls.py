from django.contrib.auth.views import LogoutView
from django.urls import path

from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path(
        "login/",
        views.OpenGRCLoginView.as_view(),
        name="login",
    ),
    path(
        "logout/",
        LogoutView.as_view(next_page="accounts:login"),
        name="logout",
    ),
    path(
        "post-login/",
        views.post_login,
        name="post-login",
    ),
    path(
        "organization/",
        views.organization_home,
        name="organization-home",
    ),
    path(
        "organizations/select/",
        views.organization_picker,
        name="organization-picker",
    ),
]
