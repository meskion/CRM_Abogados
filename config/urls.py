from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView

from accounts.views import DemoLoginView, dashboard, health_check


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health"),
    path("login/", DemoLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", dashboard, name="dashboard"),
    path("administration/", include("accounts.urls")),
    path("clients/", include("clients.urls")),
    path("matters/", include("matters.urls")),
    path("documents/", include("documents.urls")),
    path("agenda/", include("agenda.urls")),
    path("budgets/", include("budgets.urls")),
    path("portal/", include("portal.urls")),
    path("correspondence/", include("correspondence.urls")),
    path("assistant/", include("ai_assistant.urls")),
]
