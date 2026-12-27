from django.urls import path

from . import views


app_name = "portal"
urlpatterns = [
    path("", views.home, name="home"),
    path("matters/<int:pk>/", views.matter_detail, name="matter"),
    path("documents/<int:pk>/download/", views.document_download, name="document_download"),
    path("calendar/", views.calendar, name="calendar"),
    path("invite/<int:client_id>/", views.invite, name="invite"),
    path("access/<int:client_id>/", views.toggle_access, name="toggle_access"),
    path("password-reset/", views.password_reset, name="password_reset"),
    path("password-reset/done/", views.password_reset_done, name="password_reset_done"),
    path("password-reset/<uidb64>/<token>/", views.PortalPasswordConfirmView.as_view(), name="password_confirm"),
    path("password-reset/complete/", views.password_complete, name="password_complete"),
]
