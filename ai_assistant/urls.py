from django.urls import path

from . import views


app_name = "ai_assistant"
urlpatterns = [
    path("", views.assistant, name="home"),
    path("matters/", views.matters, name="matters"),
    path("message/", views.message, name="message"),
    path("confirm-email/", views.confirm_email, name="confirm_email"),
]
