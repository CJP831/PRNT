"""Management command for importing legacy text data into the database."""

import csv
from datetime import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from tasks.models import Task


def parse_legacy_date(date_text, record_number, file_name):
    """Parse a supported legacy date or raise a command error."""
    for date_format in ("%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(date_text.strip(), date_format).date()
        except ValueError:
            pass
    raise CommandError(
        f"{file_name} record {record_number} contains an invalid date: "
        f"{date_text!r}"
    )


class Command(BaseCommand):
    """Import legacy users and tasks from the project's text files."""

    help = (
        "Import legacy task_manager text files into SQLite. Legacy passwords "
        "are deliberately not imported."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        """Validate the legacy files and import their users and tasks."""
        users_path = settings.BASE_DIR / "Code Files" / "user.txt"
        tasks_path = settings.BASE_DIR / "Code Files" / "tasks.txt"
        if not users_path.is_file() or not tasks_path.is_file():
            raise CommandError(
                "Expected Code Files/user.txt and Code Files/tasks.txt."
            )
        if Task.objects.exists():
            raise CommandError(
                "Tasks already exist in SQLite; refusing to import duplicates."
            )

        User = get_user_model()
        user_by_normalized_name = {}
        imported_user_count = 0
        with users_path.open(encoding="utf-8") as user_file:
            for line_number, line in enumerate(user_file, start=1):
                if not line.strip():
                    continue
                user_fields = [field.strip() for field in line.split(",", 1)]
                if len(user_fields) != 2 or not user_fields[0]:
                    raise CommandError(
                        f"user.txt line {line_number} is not a valid user row."
                    )

                username = user_fields[0]
                user = User.objects.filter(
                    username__iexact=username
                ).first()
                if user is None:
                    user = User(username=username)
                    user.set_unusable_password()
                    user.save()
                    imported_user_count += 1
                user_by_normalized_name[username.casefold()] = user

        tasks_to_import = []
        with tasks_path.open(encoding="utf-8", newline="") as task_file:
            for record_number, task_fields in enumerate(
                csv.reader(task_file, skipinitialspace=True), start=1
            ):
                if not task_fields or not any(
                    field.strip() for field in task_fields
                ):
                    continue
                task_fields = [field.strip() for field in task_fields]
                if (
                    len(task_fields) != 6
                    or not task_fields[0]
                    or not task_fields[1]
                ):
                    raise CommandError(
                        f"tasks.txt record {record_number} is not a valid task "
                        "row."
                    )

                (
                    username,
                    title,
                    description,
                    assigned_date,
                    due_date,
                    completion_status,
                ) = task_fields
                user = user_by_normalized_name.get(username.casefold())
                if user is None:
                    user = User.objects.filter(
                        username__iexact=username
                    ).first()
                if user is None:
                    user = User(username=username)
                    user.set_unusable_password()
                    user.save()
                    user_by_normalized_name[username.casefold()] = user
                    imported_user_count += 1

                tasks_to_import.append(
                    Task(
                        title=title,
                        description=description,
                        assigned_to=user,
                        date_assigned=parse_legacy_date(
                            assigned_date, record_number, "tasks.txt"
                        ),
                        due_date=parse_legacy_date(
                            due_date, record_number, "tasks.txt"
                        ),
                        completed=completion_status.casefold() in (
                            "true",
                            "yes",
                        ),
                    )
                )

        Task.objects.bulk_create(tasks_to_import)
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {imported_user_count} users and "
                f"{len(tasks_to_import)} tasks. Legacy passwords were ignored; "
                "set passwords through Django before those users log in."
            )
        )
