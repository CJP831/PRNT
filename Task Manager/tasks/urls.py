from django.urls import path

from . import views


app_name = "tasks"

urlpatterns = [
    path("login/", views.TaskLoginView.as_view(), name="login"),
    path("logout/", views.TaskLogoutView.as_view(), name="logout"),
    path("", views.task_list, name="list"),
    path("simple/", views.simple_task_list, name="simple"),
    path("mine/", views.my_tasks, name="mine"),
    path("add/", views.task_create, name="create"),
    path("tasks/<int:pk>/edit/", views.task_update, name="update"),
    path("tasks/<int:pk>/complete/", views.task_complete, name="complete"),
    path("tasks/<int:pk>/delete/", views.task_delete, name="delete"),
    path("completed/", views.completed_tasks, name="completed"),
    path("users/add/", views.register_user, name="register"),
    path("statistics/", views.statistics, name="statistics"),
    path("reports/", views.reports, name="reports"),
    path(
        "reports/<str:report_type>.txt",
        views.download_report,
        name="download_report",
    ),
]
