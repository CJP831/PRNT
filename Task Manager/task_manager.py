"""Command-line interface for the Task Manager application."""

# ==== Imports and Paths ====
import csv
import os
from datetime import datetime, timezone as datetime_timezone
from io import StringIO

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

USER_FILE_PATH = os.path.join(BASE_DIR, 'user.txt')
TASK_FILE_PATH = os.path.join(BASE_DIR, 'tasks.txt')
LEGACY_DATA_DIR = os.path.join(BASE_DIR, 'Code Files')
# Preserve existing root-level data while supporting the supplied seed files.
if not os.path.isfile(USER_FILE_PATH):
    USER_FILE_PATH = os.path.join(LEGACY_DATA_DIR, 'user.txt')
if not os.path.isfile(TASK_FILE_PATH):
    TASK_FILE_PATH = os.path.join(LEGACY_DATA_DIR, 'tasks.txt')
TASK_OVERVIEW_PATH = os.path.join(BASE_DIR, 'task_overview.txt')
USER_OVERVIEW_PATH = os.path.join(BASE_DIR, 'user_overview.txt')


def normalize_due_date(due_date):
    """Convert supported due-date input formats to the stored date format."""

    if not isinstance(due_date, str):
        raise ValueError("Due date must be entered as text.")

    # Accept both legacy and prompt formats, then store one common format.
    for date_format in ("%d-%m-%Y", "%d %b %Y"):
        try:
            parsed_date = datetime.strptime(due_date.strip(), date_format)
            return parsed_date.strftime("%d %b %Y")
        except ValueError:
            continue
    raise ValueError("Due date must be entered in as: (DD-MM-YYYY).")


def _today():
    """Return the UTC date used consistently by Django and legacy reports."""
    return datetime.now(datetime_timezone.utc).date()


def _prompt_non_empty(prompt, field_name):
    """Keep prompting until a required CLI value contains non-space text."""
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print(f"{field_name} cannot be blank. Please try again.\n")


# ==== Classes ====


class Task:
    """Represent a task loaded from or written to the legacy text files."""

    def __init__(self, username, task_title, task_desc,
                 date_assign, due_date, completed):

        self.username = username
        self.task_title = task_title
        self.task_desc = task_desc
        self.date_assign = date_assign
        self.due_date = due_date
        self.completed = completed

    def __str__(self):
        # Checks completion status
        status = "Completed" if str(self.completed).lower(
        ) == "true" or self.completed is True else "Incomplete"
        return (
            f"==================================================\n"
            f"Task:            |{self.task_title}\n"
            f"Assigned to:     |{self.username}\n"
            f"Date Assigned:   |{self.date_assign}\n"
            f"Due Date:        |{self.due_date}\n"
            f"Task Completed?  |{status}\n"
            f"Description:     |{self.task_desc}\n"
            f"==================================================="
        )

    def update_file(self):

        completion_status = "Yes" if (
            str(self.completed).lower() == "true" or self.completed is True
        ) else "No"
        csv_buffer = StringIO()
        # CSV quoting preserves commas in task titles and descriptions.
        csv.writer(csv_buffer, lineterminator="").writerow(
            [
                self.username,
                self.task_title,
                self.task_desc,
                self.date_assign,
                self.due_date,
                completion_status,
            ]
        )
        return csv_buffer.getvalue()


class Login:
    """Represent a username and plaintext password loaded from user.txt."""

    def __init__(self, username, password):
        self.username = username
        self.password = password

# ==== Functions ====


def reg_user(users):
    """Prompt for a username and password, then register and save a CLI user."""

    print("\n--- Creating a new user ---")

    # Checks if username exists to prevent duplicates
    existing_usernames = {
        user.username.casefold() for user in users
    }
    try:
        with open(USER_FILE_PATH, 'r', encoding="utf-8") as user_file:
            for line_number, line in enumerate(user_file, start=1):
                if not line.strip():
                    continue
                user_fields = line.split(',', 1)
                if len(user_fields) != 2 or not user_fields[0].strip():
                    print(
                        f"Warning: user.txt record {line_number} is invalid "
                        "and was skipped."
                    )
                    continue
                existing_usernames.add(user_fields[0].strip().casefold())
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError) as error:
        print(f"Unable to check existing users: {error}")
        return

    while True:

        # Confirming usernames match by making sure the
        # inputs of new_username & confirm_new_username
        # are identical. If the username already exists,
        # it will prompt user to try again.
        new_username = _prompt_non_empty("Enter a username: ", "Username")

        if new_username.casefold() in existing_usernames:
            print("This username is already taken. Please try again.\n")
            continue

        confirm_new_username = _prompt_non_empty(
            "Confirm your username: ", "Username confirmation"
        )

        if new_username != confirm_new_username:
            print("Your usernames do not match. Please try again.\n")
            continue
        break

    while True:

        # Confirming passwords match by making sure the
        # inputs of new_password & confirm_new_password
        # are identical.
        new_password = _prompt_non_empty("Enter a password: ", "Password")
        confirm_new_password = _prompt_non_empty(
            "Confirm your password: ", "Password confirmation"
        )

        if new_password != confirm_new_password:
            print("Your passwords do not match. Please try again.\n")
            continue
        break

    # Adds new login info to login list and saves it to file.
    new_login = Login(username=new_username, password=new_password)
    users.append(new_login)
    print(f"User '{new_username}' is registered successfully!")
    write_all_users(users)
    return new_login


def add_task(tasks, users):
    """Prompt for task details and append it to the in-memory task list."""

    if not users:
        print("No users are available to assign tasks to.")
        return

    print("\n==== Assign Task ====")
    while True:
        # Matches entered username with existing usernames
        # If the username does not exist, user will be
        # prompted to try again.
        username = _prompt_non_empty(
            "Who are you assigning to this task?: ", "Username"
        )
        assigned_user = next(
            (
                user for user in users
                if user.username.casefold() == username.casefold()
            ),
            None,
        )
        if assigned_user is None:
            print("That username does not exist. Please try again.\n")
            continue
        username = assigned_user.username
        break

    # Asks user to give assigned task a title, description,
    # and due date.
    task_title = _prompt_non_empty("Enter the title of task: ", "Task title")
    task_desc = _prompt_non_empty(
        "Enter task description: ", "Task description"
    )
    while True:
        due_date_input = input(
            "Enter the due date of task (DD-MM-YYYY): "
        ).strip()
        try:
            due_date = normalize_due_date(due_date_input)
            break
        except ValueError:
            print("Invalid date. Please enter a valid date (DD-MM-YYYY).")

    # date_assign takes note of what the current date is
    # and confirms that the task was assigned on that day.
    date_assign = datetime.now(datetime_timezone.utc).strftime("%d %b %Y")
    print(f"Task has been assigned on: {date_assign}")

    # All tasks start as false; turns true when marked done.
    completed = False

    # Adds new task to task list and saves to file.
    new_task = Task(username, task_title, task_desc,
                    date_assign, due_date, completed)

    tasks.append(new_task)
    print(f"\nTask '{task_title}' has been assigned to {username}!")

    write_all_tasks(tasks)


def read_user_data(users):
    """Load CLI users from user.txt; create a default admin if the file is missing."""

    # Read one "username, password" record per line and validate each row.

    try:
        with open(USER_FILE_PATH, 'r', encoding="utf-8") as user_file:
            for line_number, line in enumerate(user_file, start=1):
                clean_line = line.strip()
                if not clean_line:
                    continue

                user_fields = [field.strip()
                               for field in clean_line.split(",", 1)]
                if (
                    len(user_fields) != 2
                    or not user_fields[0]
                    or not user_fields[1]
                ):
                    print(
                        f"Warning: user.txt record {line_number} is invalid "
                        "and was skipped."
                    )
                    continue
                users.append(
                    Login(username=user_fields[0], password=user_fields[1])
                )

    except FileNotFoundError:
        print("Warning: user.txt file not found. Creating default admin.")
        admin_user = Login(username="admin", password="adm1n")
        users.append(admin_user)
        write_all_users(users)
    except (OSError, UnicodeError) as error:
        print(f"Error reading user.txt: {error}")


def write_all_users(users):
    """Overwrite user.txt with the supplied CLI users."""
    try:
        with open(USER_FILE_PATH, 'w', encoding="utf-8") as file:
            for user in users:
                file.write(f"{user.username}, {user.password}\n")
        print("[System Info: user.txt file updated successfully.]")
    except (OSError, UnicodeError) as error:
        print(f"Error saving users to file: {error}")


def read_task_data(tasks):
    """Load CSV-formatted task records from tasks.txt into the task list."""
    try:
        with open(TASK_FILE_PATH, 'r', encoding="utf-8", newline="") as file:
            for record_number, task_fields in enumerate(
                csv.reader(file, skipinitialspace=True), start=1
            ):
                if not task_fields or not any(
                    field.strip() for field in task_fields
                ):
                    continue

                if len(task_fields) != 6:
                    print(
                        f"Warning: tasks.txt record {record_number} is invalid "
                        "and was skipped."
                    )
                    continue

                task_fields = [field.strip() for field in task_fields]
                is_completed = task_fields[5].lower() in ("true", "yes")

                try:
                    due_date = normalize_due_date(task_fields[4])
                except ValueError:
                    due_date = task_fields[4]

                new_task = Task(
                    username=task_fields[0],
                    task_title=task_fields[1],
                    task_desc=task_fields[2],
                    date_assign=task_fields[3],
                    due_date=due_date,
                    completed=is_completed,
                )
                tasks.append(new_task)

    # Error message if tasks.txt is not found
    except FileNotFoundError:
        print("Warning: tasks.txt file not found.")
    except (OSError, UnicodeError, csv.Error) as error:
        print(f"Error reading tasks.txt: {error}")


def write_all_tasks(tasks):
    """Overwrite tasks.txt with the supplied CLI tasks."""
    try:
        with open(TASK_FILE_PATH, 'w', encoding="utf-8") as file:
            for task in tasks:
                file.write(task.update_file() + "\n")
        print("[The tasks.txt file has been updated successfully.]")

    except (OSError, UnicodeError) as error:
        print(f"Error saving tasks to file: {error}")


def show_user_statistics(current_user, tasks):
    """Print task, incomplete, overdue, and overdue-incomplete counts."""

    # Checks the amount of tasks assigned to a user
    current_date = _today()

    user_tasks = [task for task in tasks if task.username == current_user]
    total_user_tasks = len(user_tasks)

    print(f"\n==== Task Statistics for {current_user.upper()} ====")

    if total_user_tasks == 0:
        print("You currently have no tasks assigned to you.")
        return

    # Counters synced up to assigned tasks' completetion and due date.
    incomplete_count = 0
    overdue_count = 0
    overdue_incompleted_tasks = 0
    for task in user_tasks:
        is_incomplete = not task.completed
        if is_incomplete:
            incomplete_count += 1

        is_overdue = _is_overdue(task, current_date)

        if is_overdue:
            overdue_count += 1
            if is_incomplete:
                overdue_incompleted_tasks += 1

    # Display count and percentages of incomplete and overdue tasks.
    incomplete_percentage = incomplete_count / total_user_tasks * 100
    overdue_percentage = overdue_count / total_user_tasks * 100
    overdue_incomplete_percentage = (
        overdue_incompleted_tasks / total_user_tasks
    ) * 100

    print(f"Your Total Tasks: {total_user_tasks}")
    print(f"You have {incomplete_count} incomplete tasks.\n")
    print(f"You have {overdue_count} overdue tasks. \n")
    print(
        f"Percentage of incomplete tasks: {incomplete_percentage:.1f}% "
        f"({incomplete_count}/{total_user_tasks})"
    )
    print(
        f"Percentage of overdue tasks: {overdue_percentage:.1f}% "
        f"({overdue_count}/{total_user_tasks})"
    )
    print(
        "Percentage of incomplete and overdue tasks: "
        f"{overdue_incomplete_percentage:.1f}% "
        f"({overdue_incompleted_tasks}/{total_user_tasks})"
    )


def _is_overdue(task, current_date):
    try:
        due_date = datetime.strptime(task.due_date.strip(), "%d %b %Y").date()
        return due_date < current_date
    except (ValueError, AttributeError, TypeError):
        # Legacy dates that cannot be parsed are not classifiable as overdue.
        return False


def view_all(tasks):
    """Display every task and its full details."""

    if not tasks:
        print("\nThe Task List is currently empty.")
        return

    # This currently prints all of the available tasks within the system.
    print("\n ==== VIEW ALL TASKS ====")
    for task in tasks:
        print(task)


def view_simple(tasks):
    """Displays all tasks in a compact list."""

    if not tasks:
        print("\nThe Task List is currently empty.")
        return

    print("\n ==== SIMPLE TASK VIEW ====")
    for task_number, task in enumerate(tasks, start=1):
        status = "Completed" if str(task.completed).lower() == "true" or (
            task.completed is True
        ) else "Incomplete"
        print(
            f"{task_number}. [{status}] {task.task_title} | "
            f"{task.username} | Due: {task.due_date}"
        )


def view_mine(current_user, tasks, users):
    """Display and allow management of tasks assigned to the current CLI user."""

    while True:
        # Lists the tasks assigned to the current user,
        # if they have no tasks, a message saying that will appear.
        print(f"\n ==== Tasks for {current_user.upper()} ====")
        user_tasks = [
            (index, task) for index, task in enumerate(tasks)
            if task.username == current_user
        ]

        if not user_tasks:
            print("You currently have no tasks assigned to you.")
            return

        for display_num, (_, task) in enumerate(user_tasks, start=1):
            print(f"\nTask Number: {display_num}")
            print(task)

        # Displays current user's task and gives them options
        show_user_statistics(current_user, tasks)
        print("\nOptions:")
        print("Enter a Task Number to view/manage that task")
        print("Enter '-1' to return to the Main Menu")

        choice = input("Your choice: ").strip()

        # User can make a task selection. (-1) used for indexing.
        if choice == '-1':
            break

        try:
            choice_num = int(choice)
            if 1 <= choice_num <= len(user_tasks):
                _, selected_task = user_tasks[choice_num - 1]

                if str(selected_task.completed).lower() in ("true", "yes"):
                    print("\nCompleted tasks cannot be edited.")
                    continue

                print(f"\n--- Managing Task: '{selected_task.task_title}' ---")

                # Provides options to the User
                task_action = input(
                    '''Select one of the following options:
    c - Mark the task as complete
    u - Edit the assigned username
    d - Edit the task's due date
    b - Go back to your tasks
    : '''
                ).lower().strip()

                # 'c' = marking task as complete
                if task_action == 'c':
                    selected_task.completed = True

                    write_all_tasks(tasks)
                    print(
                        f"\nStatus updated! Task '{selected_task.task_title}' "
                        "marked as Complete."
                    )

                # 'u' = edits the assigned username
                # if the username does not exist, an error message will appear.
                elif task_action == 'u':
                    new_username = _prompt_non_empty(
                        "Enter the username to assign this task to: ",
                        "Username",
                    )
                    assigned_user = next(
                        (user for user in users
                         if user.username.lower() == new_username.lower()),
                        None
                    )
                    if assigned_user is None:
                        print("\nThat username does not exist. "
                              "The task assignment was not changed.")
                    else:
                        selected_task.username = assigned_user.username
                        write_all_tasks(tasks)
                        print(
                            f"\nTask assigned to {assigned_user.username}.")

                # 'd' = edit the due date of task
                elif task_action == 'd':
                    new_due_date = input(
                        "Enter new due date (DD-MM-YYYY): ").strip()

                    try:
                        normalized_due_date = normalize_due_date(new_due_date)
                    except ValueError:
                        print(
                            "\nInvalid date. Due date was not changed. "
                            "Please use (DD-MM-YYYY)."
                        )
                    else:
                        selected_task.due_date = normalized_due_date
                        write_all_tasks(tasks)
                        print(
                            f"\nSuccess! Due date updated to "
                            f"{normalized_due_date}.")

                # returns to task list
                elif task_action == 'b':
                    continue
                else:
                    print("\nInvalid choice. Returning to your task list.")
            else:
                print(
                    f"\nInvalid Task Number. Please enter a number between "
                    f"1 and {len(user_tasks)}."
                )

        except ValueError:
            print("\nInvalid input. Please enter a valid number.")


def view_completed(tasks):
    """Display tasks whose completion state is true or represented by 'Yes'."""

    print("\n ==== View Completed ====")

    completed_tasks = [task for task in tasks if str(
        task.completed).lower() == "true" or task.completed is True]

    if not completed_tasks:
        print("There are currently no completed tasks in the system.")
        return

    for task in completed_tasks:
        print(task)


def delete_task(tasks):
    """Interactively remove a selected task from the in-memory task list."""

    if not tasks:
        print("There are currently no tasks to delete.")
        return

    for index, task in enumerate(tasks, start=1):

        status = "Completed" if str(task.completed).lower(
        ) == "true" or task.completed is True else "Incomplete"
        print(
            f"{index}. Title: {task.task_title} | "
            f"Assigned to: {task.username} | Status: {status}"
        )

    # Numbered list to select a task for deletion.
    while True:
        choice = input(
            "\nEnter the number of the task you want to "
            "delete (or 'c' to cancel): ").strip()

        # 'c' = canceling the deletion request
        if choice.lower() == 'c':
            print("Deletion canceled.")
            return

        try:
            task_index = int(choice) - 1
            if 0 <= task_index < len(tasks):
                removed_task = tasks.pop(task_index)
                write_all_tasks(tasks)

                print(
                    f"Success! Task '{removed_task.task_title}' "
                    "has been deleted."
                )
                return

            else:
                print(
                    "Invalid task number. "
                    "Please select a valid number from the list."
                )
        except ValueError:
            print(
                "Invalid input. "
                "Please enter a valid number or 'c' to cancel."
            )


def generate_reports(tasks, users):
    """Generate task_overview.txt and user_overview.txt."""

    print("\n==== GENERATING REPORTS ====")

    total_task_count = len(tasks)
    total_user_count = len(users)

    completed_task_count = sum(
        1 for task in tasks if task.completed
    )
    incomplete_task_count = total_task_count - completed_task_count
    current_date = _today()
    overdue_task_count = sum(
        1 for task in tasks if _is_overdue(task, current_date)
    )
    overdue_incomplete_task_count = sum(
        1 for task in tasks
        if not task.completed
        and _is_overdue(task, current_date)
    )

    def as_percentage(count):
        return count * 100 / total_task_count if total_task_count else 0

    # Write system-wide task counts and percentages.
    with open(TASK_OVERVIEW_PATH, "w", encoding="utf-8") as task_file:

        task_file.write("==== TASK OVERVIEW ====\n")
        task_file.write("---- Total Counts ----\n")
        task_file.write(
            f"Total number of generated tasks: {total_task_count}\n"
        )
        task_file.write(
            f"Total number of completed tasks: {completed_task_count}"
            f"/{total_task_count}.\n"
        )
        task_file.write(
            f"Total number of uncompleted tasks: {incomplete_task_count}"
            f"/{total_task_count}.\n"
        )
        task_file.write(
            f"Total number of overdue tasks: {overdue_task_count}"
            f"/{total_task_count}.\n"
        )
        task_file.write(
            "Total number of Uncompleted and overdue tasks: "
            f"{overdue_incomplete_task_count}/{total_task_count}\n"
        )

        task_file.write("---- Percentages ----\n")
        task_file.write(
            "  - Percentage of completed tasks: "
            f"{as_percentage(completed_task_count):.2f}%\n"
        )

        task_file.write(
            "  - Percentage of incomplete tasks: "
            f"{as_percentage(incomplete_task_count):.2f}%\n"
        )
        task_file.write(
            "  - Percentage of overdue tasks: "
            f"{as_percentage(overdue_task_count):.2f}%\n"
        )

        task_file.write(
            "Percentage of all tasks that are incomplete and overdue: "
            f"{as_percentage(overdue_incomplete_task_count):.2f}%\n"
        )

    # Write per-user assignment and completion statistics.
    with open(USER_OVERVIEW_PATH, "w", encoding="utf-8") as user_file:

        user_file.write("==== USER OVERVIEW ====\n")
        user_file.write(
            f"Total number of registered users: {total_user_count}\n"
        )
        user_file.write(
            f"Total number of generated tasks: {total_task_count}\n"
        )

        for user in users:
            user_tasks = [
                task for task in tasks
                if task.username.lower() == user.username.lower()
            ]
            assigned_task_count = len(user_tasks)
            completed_user_tasks = [
                task for task in user_tasks
                if str(task.completed).strip().lower() in ("true", "yes")
            ]
            completed_user_task_count = len(completed_user_tasks)
            incomplete_user_task_count = (
                assigned_task_count - completed_user_task_count
            )
            overdue_incomplete_user_task_count = sum(
                1 for task in user_tasks
                if str(task.completed).strip().lower() not in ("true", "yes")
                and _is_overdue(task, current_date)
            )

            user_file.write(f"User: {user.username}\n")
            user_file.write(
                f"Total tasks assigned: {assigned_task_count}\n"
            )

            assigned_task_percentage = (
                assigned_task_count / total_task_count * 100
                if total_task_count
                else 0
            )
            completed_task_percentage = (
                completed_user_task_count / assigned_task_count * 100
                if assigned_task_count
                else 0
            )
            incomplete_task_percentage = (
                incomplete_user_task_count / assigned_task_count * 100
                if assigned_task_count
                else 0
            )
            overdue_incomplete_task_percentage = (
                overdue_incomplete_user_task_count / assigned_task_count * 100
                if assigned_task_count
                else 0
            )

            user_file.write(
                f"  - Percentage of total system tasks assigned: "
                f"{assigned_task_percentage:.2f}%\n"
            )
            user_file.write(
                f"  - Percentage of assigned tasks completed: "
                f"{completed_task_percentage:.2f}%\n"
            )
            user_file.write(
                f"  - Percentage of assigned tasks still to complete: "
                f"{incomplete_task_percentage:.2f}%\n"
            )
            user_file.write(
                f"  - Percentage of assigned tasks incomplete and overdue: "
                f"{overdue_incomplete_task_percentage:.2f}%\n"
            )
            if not assigned_task_count:
                user_file.write(
                    "  - No tasks currently assigned to this user.\n"
                )
            user_file.write("-" * 40 + "\n")

    print("[Reports successfully generated]")


def display_statistics(tasks, users):
    """Generate and print the task and user text overviews."""

    print("\n==== SYSTEM STATISTICS ====")

    generate_reports(tasks, users)
    print("\n" + "="*50)

    try:
        with open(TASK_OVERVIEW_PATH, "r", encoding="utf-8") as file:
            print(file.read())
    except FileNotFoundError:
        print("Error: Could not read task_overview.txt.")

    print("\n" + "="*50)

    # Read and print User Overview
    try:
        with open(USER_OVERVIEW_PATH, "r", encoding="utf-8") as file:
            print(file.read())
    except FileNotFoundError:
        print("Error: Could not read user_overview.txt.")


def login_flow(users):
    """Prompt for credentials until a supplied CLI user signs in."""

    print("==== LOGIN ====")
    while True:

        username = _prompt_non_empty("Username: ", "Username")
        password = _prompt_non_empty("Password: ", "Password")

        for user in users:
            if user.username == username and user.password == password:
                print(f"\nLogin successful! Welcome back, {username}.")
                return username

        print("Invalid username or password. Please try again.\n")


def main():
    """Load data, run the login and menu loop, and save data on exit."""

    users = []
    tasks = []
    read_user_data(users)
    read_task_data(tasks)

    if not users:
        print("No user accounts are available. Unable to log in.")
        return

    try:
        current_username = login_flow(users)

        # Admins have additional user-management and reporting options.
        is_admin = current_username.lower() == 'admin'
        menu_options = '''Select one of the following options:
        r - register a user
        a - add task
        va - view all tasks
        vm - view my tasks
        vs - simple task view
        vc - view completed tasks
        del - delete a task
        ds - display statistics
        gr - generate reports
        e - exit
        : '''
        regular_menu_options = '''Select one of the following options:
            a - add task
            va - view all tasks
            vm - view my tasks
            vs - simple task view
            e - exit
            : '''
        prompt = menu_options if is_admin else regular_menu_options

        while True:
            print(f"\nWelcome {current_username}, to the Main Menu")
            print("Please select from one of the options below.")
            menu = input(prompt).lower().strip()

            if menu == 'r' and is_admin:
                reg_user(users)
            elif menu == 'a':
                add_task(tasks, users)
            elif menu == 'va':
                view_all(tasks)
            elif menu == 'vm':
                view_mine(current_username, tasks, users)
            elif menu == 'vs':
                view_simple(tasks)
            elif menu == 'vc' and is_admin:
                view_completed(tasks)
            elif menu == 'del' and is_admin:
                delete_task(tasks)
            elif menu == 'ds' and is_admin:
                display_statistics(tasks, users)
            elif menu == 'gr' and is_admin:
                generate_reports(tasks, users)
            elif menu == 'e':
                print('Goodbye!')
                break
            else:
                print("Invalid input. Please try again.")
    except (EOFError, KeyboardInterrupt):
        print("\nInput ended. Exiting task manager.")
    finally:
        write_all_tasks(tasks)
        write_all_users(users)



if __name__ == "__main__":
    main()
