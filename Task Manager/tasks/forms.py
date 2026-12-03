"""Forms for creating tasks and managing task-manager users."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from .models import Task


User = get_user_model()


class TaskForm(forms.ModelForm):
    """Form for creating a task and assigning it to a user."""

    due_date = forms.DateField(
        input_formats=["%Y-%m-%d", "%d-%m-%Y", "%d %b %Y"],
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    class Meta:
        model = Task
        fields = ["title", "description", "assigned_to", "due_date"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.order_by("username")


class TaskUpdateForm(forms.ModelForm):
    """Form for changing a task's assignee or due date."""

    due_date = forms.DateField(
        input_formats=["%Y-%m-%d", "%d-%m-%Y", "%d %b %Y"],
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    class Meta:
        model = Task
        fields = ["assigned_to", "due_date"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.order_by("username")


class RegisterUserForm(UserCreationForm):
    """User creation form that exposes only the username field."""

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username"]
