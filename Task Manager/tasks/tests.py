from contextlib import redirect_stdout
from io import StringIO
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

import task_manager as legacy_task_manager
from .models import Task


User = get_user_model()


class TaskViewsTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            username="alice", password="valid-password-123"
        )
        self.bob = User.objects.create_user(
            username="bob", password="valid-password-123"
        )
        self.admin = User.objects.create_user(
            username="manager",
            password="valid-password-123",
            is_staff=True,
        )
        self.task = Task.objects.create(
            title="Prepare release",
            description="Check the release checklist.",
            assigned_to=self.alice,
            due_date=timezone.localdate() + timedelta(days=2),
        )

    def test_task_pages_require_login(self):
        response = self.client.get(reverse("tasks:list"))
        self.assertRedirects(
            response, f"{reverse('tasks:login')}?next={reverse('tasks:list')}"
        )

    def test_simple_view_shows_compact_task_details(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("tasks:simple"))
        self.assertContains(response, "Prepare release")
        self.assertContains(response, "alice")
        self.assertContains(response, "Incomplete")

    def test_user_can_complete_only_an_assigned_task(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("tasks:complete", args=[self.task.pk])
        )
        self.assertRedirects(response, reverse("tasks:mine"))
        self.task.refresh_from_db()
        self.assertTrue(self.task.completed)

        other_task = Task.objects.create(
            title="Other task",
            description="Not assigned to Alice.",
            assigned_to=self.bob,
            due_date=timezone.localdate() + timedelta(days=3),
        )
        response = self.client.post(
            reverse("tasks:complete", args=[other_task.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_regular_user_cannot_use_staff_views(self):
        self.client.force_login(self.alice)
        for route in (
            "tasks:completed",
            "tasks:register",
            "tasks:statistics",
            "tasks:reports",
        ):
            with self.subTest(route=route):
                self.assertEqual(
                    self.client.get(reverse(route)).status_code, 403
                )

    def test_staff_can_register_users_and_delete_tasks(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("tasks:register"),
            {
                "username": "new-user",
                "password1": "Uncommon-Passphrase-2030!",
                "password2": "Uncommon-Passphrase-2030!",
            },
        )
        self.assertRedirects(response, reverse("tasks:list"))
        self.assertTrue(User.objects.filter(username="new-user").exists())

        response = self.client.post(
            reverse("tasks:delete", args=[self.task.pk])
        )
        self.assertRedirects(response, reverse("tasks:list"))
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())

    def test_staff_report_can_be_viewed_and_downloaded(self):
        self.client.force_login(self.admin)
        self.assertContains(
            self.client.get(reverse("tasks:reports")), "TASK OVERVIEW"
        )
        response = self.client.get(
            reverse("tasks:download_report", args=["tasks"])
        )
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertIn(b"Total number of generated tasks: 1", response.content)

    def test_report_separates_all_overdue_tasks_from_incomplete_overdue_tasks(self):
        self.task.due_date = timezone.localdate() - timedelta(days=2)
        self.task.completed = True
        self.task.save()
        Task.objects.create(
            title="Overdue and incomplete",
            description="Still needs attention.",
            assigned_to=self.alice,
            due_date=timezone.localdate() - timedelta(days=1),
        )

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("tasks:download_report", args=["tasks"])
        )

        self.assertContains(response, "Total number of overdue tasks: 2/2.")
        self.assertContains(
            response,
            "Total number of uncompleted and overdue tasks: 1/2",
        )


class LegacyDataImportTests(TestCase):
    def test_import_hashes_no_legacy_passwords_and_preserves_tasks(self):
        admin = User.objects.create_user(
            username="admin",
            password="New-Web-Password-2031!",
            is_staff=True,
        )

        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "Code Files"
            data_dir.mkdir()
            (data_dir / "user.txt").write_text(
                "admin, old-admin-password\nbob, old-bob-password\n",
                encoding="utf-8",
            )
            (data_dir / "tasks.txt").write_text(
                'admin, Legacy task, "Description, with comma", 10 Oct 2019, '
                "20 Oct 2019, No\n",
                encoding="utf-8",
            )
            with override_settings(BASE_DIR=Path(temp_dir)):
                call_command("import_legacy_data", stdout=StringIO())

        admin.refresh_from_db()
        bob = User.objects.get(username="bob")
        task = Task.objects.get(title="Legacy task")
        self.assertTrue(admin.check_password("New-Web-Password-2031!"))
        self.assertFalse(bob.has_usable_password())
        self.assertFalse(bob.check_password("old-bob-password"))
        self.assertEqual(task.assigned_to, admin)
        self.assertEqual(task.description, "Description, with comma")
        self.assertFalse(task.completed)

    def test_import_refuses_to_duplicate_existing_tasks(self):
        with TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "Code Files"
            data_dir.mkdir()
            (data_dir / "user.txt").write_text("alice, old-password\n", encoding="utf-8")
            (data_dir / "tasks.txt").write_text("", encoding="utf-8")
            with override_settings(BASE_DIR=Path(temp_dir)):
                Task.objects.create(
                    title="Existing",
                    description="Already in SQLite.",
                    assigned_to=User.objects.create_user(username="alice"),
                    due_date=timezone.localdate(),
                )
                with self.assertRaises(CommandError):
                    call_command("import_legacy_data", stdout=StringIO())


class LegacyCliTests(TestCase):
    def test_registration_reprompts_for_blank_and_existing_usernames(self):
        with TemporaryDirectory() as temp_dir:
            users_file = Path(temp_dir) / "user.txt"
            users_file.write_text("admin, password\n", encoding="utf-8")
            users = [legacy_task_manager.Login("admin", "password")]
            responses = [
                "",
                "admin",
                "new-user",
                "new-user",
                "",
                "new-password",
                "new-password",
            ]

            with (
                patch.object(
                    legacy_task_manager, "USER_FILE_PATH", str(users_file)
                ),
                patch("builtins.input", side_effect=responses),
                redirect_stdout(StringIO()),
            ):
                new_user = legacy_task_manager.reg_user(users)

            self.assertEqual(new_user.username, "new-user")
            self.assertEqual(new_user.password, "new-password")
            self.assertEqual(len(users), 2)

    def test_add_task_reprompts_for_blank_fields_and_invalid_dates(self):
        with TemporaryDirectory() as temp_dir:
            tasks_file = Path(temp_dir) / "tasks.txt"
            tasks = []
            users = [legacy_task_manager.Login("alice", "password")]
            responses = [
                "ALICE",
                "",
                "Fix login",
                "",
                "Keep the session active.",
                "31-02-2026",
                "05-12-2026",
            ]

            with (
                patch.object(
                    legacy_task_manager, "TASK_FILE_PATH", str(tasks_file)
                ),
                patch("builtins.input", side_effect=responses),
                redirect_stdout(StringIO()),
            ):
                legacy_task_manager.add_task(tasks, users)

            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0].username, "alice")
            self.assertEqual(tasks[0].task_title, "Fix login")
            self.assertEqual(tasks[0].task_desc, "Keep the session active.")
            self.assertEqual(tasks[0].due_date, "05 Dec 2026")

    def test_main_saves_and_exits_cleanly_when_input_ends(self):
        users = [legacy_task_manager.Login("alice", "password")]
        tasks = []

        with (
            patch.object(
                legacy_task_manager,
                "read_user_data",
                side_effect=lambda loaded_users: loaded_users.extend(users),
            ),
            patch.object(legacy_task_manager, "read_task_data"),
            patch.object(legacy_task_manager, "write_all_tasks") as save_tasks,
            patch.object(legacy_task_manager, "write_all_users") as save_users,
            patch("builtins.input", side_effect=EOFError),
            redirect_stdout(StringIO()) as output,
        ):
            legacy_task_manager.main()

        save_tasks.assert_called_once_with(tasks)
        save_users.assert_called_once_with(users)
        self.assertIn("Input ended.", output.getvalue())

    def test_due_date_parser_rejects_non_string_values(self):
        with self.assertRaises(ValueError):
            legacy_task_manager.normalize_due_date(None)

    def test_report_counts_all_overdue_tasks_and_writes_empty_reports(self):
        with TemporaryDirectory() as temp_dir:
            task_report = Path(temp_dir) / "task_overview.txt"
            user_report = Path(temp_dir) / "user_overview.txt"
            overdue_date = (timezone.localdate() - timedelta(days=1)).strftime(
                "%d %b %Y"
            )
            tasks = [
                legacy_task_manager.Task(
                    "alice", "Done late", "Completed late.", "01 Jan 2020",
                    overdue_date, True,
                ),
                legacy_task_manager.Task(
                    "alice", "Still late", "Incomplete.", "01 Jan 2020",
                    overdue_date, False,
                ),
            ]
            with (
                patch.object(
                    legacy_task_manager, "TASK_OVERVIEW_PATH", str(task_report)
                ),
                patch.object(
                    legacy_task_manager, "USER_OVERVIEW_PATH", str(user_report)
                ),
                redirect_stdout(StringIO()),
            ):
                legacy_task_manager.generate_reports(
                    tasks, [legacy_task_manager.Login("alice", "unused")]
                )

            report = task_report.read_text(encoding="utf-8")
            self.assertIn("Total number of overdue tasks: 2/2.", report)
            self.assertIn(
                "Total number of Uncompleted and overdue tasks: 1/2", report
            )

            with (
                patch.object(
                    legacy_task_manager, "TASK_OVERVIEW_PATH", str(task_report)
                ),
                patch.object(
                    legacy_task_manager, "USER_OVERVIEW_PATH", str(user_report)
                ),
                redirect_stdout(StringIO()),
            ):
                legacy_task_manager.generate_reports([], [])

            self.assertIn(
                "Total number of generated tasks: 0",
                task_report.read_text(encoding="utf-8"),
            )
            self.assertIn(
                "Total number of generated tasks: 0",
                user_report.read_text(encoding="utf-8"),
            )

    def test_task_csv_round_trip_preserves_commas(self):
        with TemporaryDirectory() as temp_dir:
            tasks_file = Path(temp_dir) / "tasks.txt"
            expected = legacy_task_manager.Task(
                "alice", "Prepare, review", "Check, then publish.",
                "01 Jan 2020", "10 Oct 2030", False,
            )
            with (
                patch.object(
                    legacy_task_manager, "TASK_FILE_PATH", str(tasks_file)
                ),
                redirect_stdout(StringIO()),
            ):
                legacy_task_manager.write_all_tasks([expected])
                actual_tasks = []
                legacy_task_manager.read_task_data(actual_tasks)

            self.assertEqual(len(actual_tasks), 1)
            self.assertEqual(actual_tasks[0].task_title, expected.task_title)
            self.assertEqual(actual_tasks[0].task_desc, expected.task_desc)
