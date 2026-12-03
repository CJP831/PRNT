from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import RegisterUserForm, TaskForm, TaskUpdateForm
from .models import Task


User = get_user_model()


def staff_required(view_func):
    @login_required
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapped


class TaskLoginView(LoginView):
    template_name = "tasks/login.html"


class TaskLogoutView(LogoutView):
    pass


@login_required
def task_list(request):
    tasks = Task.objects.select_related("assigned_to").all()
    return render(
        request,
        "tasks/task_list.html",
        {"tasks": tasks, "page_title": "All Tasks"},
    )


@login_required
def simple_task_list(request):
    tasks = Task.objects.select_related("assigned_to").all()
    return render(
        request,
        "tasks/task_list.html",
        {
            "tasks": tasks,
            "page_title": "Simple Task View",
            "simple_view": True,
        },
    )


@login_required
def my_tasks(request):
    tasks = Task.objects.filter(
        assigned_to=request.user
    ).select_related("assigned_to")
    stats = _task_statistics(tasks)
    return render(
        request,
        "tasks/task_list.html",
        {
            "tasks": tasks,
            "page_title": "My Tasks",
            "is_mine": True,
            "stats": stats,
        },
    )


@login_required
def task_create(request):
    if request.method == "POST":
        form = TaskForm(request.POST)
        if form.is_valid():
            task = form.save()
            messages.success(request, f"Task '{task.title}' was assigned.")
            return redirect("tasks:list")
    else:
        form = TaskForm()

    return render(
        request,
        "tasks/task_form.html",
        {"form": form, "page_title": "Add Task"},
    )


@login_required
def task_update(request, pk):
    task = get_object_or_404(Task, pk=pk, assigned_to=request.user)
    if task.completed:
        raise PermissionDenied

    if request.method == "POST":
        form = TaskUpdateForm(request.POST, instance=task)
        if form.is_valid():
            form.save()
            messages.success(request, f"Task '{task.title}' was updated.")
            return redirect("tasks:mine")
    else:
        form = TaskUpdateForm(instance=task)

    return render(
        request,
        "tasks/task_form.html",
        {
            "form": form,
            "page_title": "Update Task",
            "cancel_url": "tasks:mine",
        },
    )


@login_required
@require_POST
def task_complete(request, pk):
    task = get_object_or_404(Task, pk=pk, assigned_to=request.user)
    if task.completed:
        messages.info(request, "This task is already complete.")
    else:
        task.completed = True
        task.save(update_fields=["completed"])
        messages.success(request, f"Task '{task.title}' marked complete.")
    return redirect("tasks:mine")


@login_required
def completed_tasks(request):
    if not request.user.is_staff:
        raise PermissionDenied
    tasks = Task.objects.filter(completed=True).select_related("assigned_to")
    return render(
        request,
        "tasks/task_list.html",
        {
            "tasks": tasks,
            "page_title": "Completed Tasks",
            "is_completed_list": True,
        },
    )


@staff_required
def task_delete(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if request.method == "POST":
        title = task.title
        task.delete()
        messages.success(request, f"Task '{title}' was deleted.")
        return redirect("tasks:list")
    return render(request, "tasks/task_confirm_delete.html", {"task": task})


@staff_required
def register_user(request):
    if request.method == "POST":
        form = RegisterUserForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"User '{user.username}' was registered.")
            return redirect("tasks:list")
    else:
        form = RegisterUserForm()

    return render(
        request,
        "tasks/user_form.html",
        {"form": form, "page_title": "Register User"},
    )


@staff_required
def statistics(request):
    today = timezone.localdate()
    stats = _task_statistics(Task.objects.all(), today=today)
    user_stats = [
        {
            "user": user,
            **_task_statistics(
                Task.objects.filter(assigned_to=user), today=today
            ),
        }
        for user in User.objects.order_by("username")
    ]
    return render(
        request,
        "tasks/statistics.html",
        {"stats": stats, "user_stats": user_stats},
    )


@staff_required
def reports(request):
    task_report, user_report = _build_reports()
    return render(
        request,
        "tasks/reports.html",
        {"task_report": task_report, "user_report": user_report},
    )


@staff_required
def download_report(request, report_type):
    reports_by_type = dict(zip(("tasks", "users"), _build_reports()))
    report = reports_by_type.get(report_type)
    if report is None:
        raise Http404("Report not found.")
    return HttpResponse(
        report,
        content_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{report_type}_overview.txt"'
        },
    )


def _task_statistics(queryset, today=None):
    today = today or timezone.localdate()
    total = queryset.count()
    completed = queryset.filter(completed=True).count()
    incomplete = total - completed
    overdue = queryset.filter(due_date__lt=today).count()
    overdue_incomplete = queryset.filter(
        completed=False, due_date__lt=today
    ).count()

    def percentage(count):
        return count * 100 / total if total else 0

    return {
        "total": total,
        "completed": completed,
        "incomplete": incomplete,
        "overdue": overdue,
        "overdue_incomplete": overdue_incomplete,
        "incomplete_percent": percentage(incomplete),
        "completed_percent": percentage(completed),
        "overdue_percent": percentage(overdue),
    }


def _build_reports():
    today = timezone.localdate()
    tasks = Task.objects.all()
    stats = _task_statistics(tasks, today=today)
    total_task_count = stats["total"]

    task_lines = [
        "==== TASK OVERVIEW ====",
        "---- Total Counts ----",
        f"Total number of generated tasks: {total_task_count}",
        f"Total number of completed tasks: "
        f"{stats['completed']}/{total_task_count}.",
        f"Total number of uncompleted tasks: "
        f"{stats['incomplete']}/{total_task_count}.",
        "Total number of overdue tasks: "
        f"{stats['overdue']}/{total_task_count}.",
        "Total number of uncompleted and overdue tasks: "
        f"{stats['overdue_incomplete']}/{total_task_count}",
        "---- Percentages ----",
        f"Percentage of completed tasks: {stats['completed_percent']:.2f}%",
        f"Percentage of incomplete tasks: {stats['incomplete_percent']:.2f}%",
        f"Percentage of overdue tasks: {stats['overdue_percent']:.2f}%",
    ]

    users = User.objects.order_by("username")
    user_lines = [
        "==== USER OVERVIEW ====",
        f"Total number of registered users: {users.count()}",
        f"Total number of generated tasks: {total_task_count}",
    ]
    for user in users:
        user_stats = _task_statistics(
            Task.objects.filter(assigned_to=user), today=today
        )
        assigned_percent = (
            user_stats["total"] * 100 / total_task_count
            if total_task_count
            else 0
        )
        overdue_percent = (
            user_stats["overdue_incomplete"] * 100 / user_stats["total"]
            if user_stats["total"]
            else 0
        )
        user_lines.extend(
            [
                f"User: {user.username}",
                f"Total tasks assigned: {user_stats['total']}",
                "Percentage of total system tasks assigned: "
                f"{assigned_percent:.2f}%",
                "Percentage of assigned tasks completed: "
                f"{user_stats['completed_percent']:.2f}%",
                "Percentage of assigned tasks still to complete: "
                f"{user_stats['incomplete_percent']:.2f}%",
                "Percentage of assigned tasks incomplete and overdue: "
                f"{overdue_percent:.2f}%",
            ]
        )
        if not user_stats["total"]:
            user_lines.append("No tasks currently assigned to this user.")
        user_lines.append("-" * 40)

    return "\n".join(task_lines), "\n".join(user_lines)
