from django.urls import path

from . import views


app_name = "agenda"
urlpatterns = [
    path("", views.calendar_view, name="calendar"),
    path("events/new/", views.event_form, name="event_create"),
    path("events/<int:pk>/", views.event_detail, name="event_detail"),
    path("events/<int:pk>/edit/", views.event_form, name="event_edit"),
    path("deadlines/new/", views.calculated_deadline_form, name="calculated_create"),
    path("deadlines/municipalities/", views.deadline_municipalities, name="deadline_municipalities"),
    path("deadlines/<int:pk>/edit/", views.calculated_deadline_form, name="calculated_edit"),
    path("deadlines/<int:pk>/review/", views.acknowledge_deadline, name="calculated_review"),
    path("tasks/", views.task_list, name="tasks"),
    path("tasks/new/", views.task_form, name="task_create"),
    path("tasks/<int:pk>/", views.task_detail, name="task_detail"),
    path("tasks/<int:pk>/status/", views.task_status, name="task_status"),
    path("tasks/<int:pk>/edit/", views.task_form, name="task_edit"),
    path("simulate/", views.simulate_notices, name="simulate"),
]
