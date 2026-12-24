from django.urls import path

from . import views


app_name = "correspondence"
urlpatterns = [
    path("", views.email_list, name="list"),
    path("new/", views.email_compose, name="compose"),
    path("webhook/resend/", views.resend_webhook, name="webhook"),
    path("<int:pk>/", views.email_detail, name="detail"),
    path("<int:pk>/forward/", views.retry_forward, name="retry_forward"),
]
