from django.urls import path

from . import views


app_name = "budgets"
urlpatterns = [
    path("", views.budget_list, name="list"),
    path("new/", views.budget_form, name="create"),
    path("<int:pk>/", views.budget_detail, name="detail"),
    path("<int:pk>/edit/", views.budget_form, name="edit"),
    path("<int:pk>/print/", views.budget_print, name="print"),
]
