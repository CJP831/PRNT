"""Data models for tasks and task assignment."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Task(models.Model):
    """A task assigned to a user with a due date and completion state."""

    title = models.CharField(max_length=200)
    description = models.TextField()
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="assigned_tasks",
    )
    date_assigned = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    completed = models.BooleanField(default=False)

    class Meta:
        ordering = ["due_date", "id"]

    def __str__(self):
        return self.title
