Using the application
=====================

Sign in
-------

Sign in at the application home page. Users must be authenticated to view or
manage tasks. Staff accounts can register additional users from the
application's user-registration page.

Tasks
-----

Use **All Tasks** to browse the task list and **My Tasks** to see tasks assigned
to your account. The simple task view provides a compact list. A task includes
a title, description, assignee, assignment date, due date, and completion
status.

Signed-in users can create tasks. A user can edit an incomplete task or mark
it complete only when that task is assigned to them. Marking a task complete
uses the task's completion action in the list. Staff members can delete tasks
and view the completed-task list.

Staff tools
-----------

Staff members can register users, view task statistics, and open task and user
reports. Reports are available in the browser and can be downloaded as plain
text. These pages are not available to regular users.

Import legacy data
------------------

The optional ``import_legacy_data`` management command imports the legacy
``Code Files/user.txt`` and ``Code Files/tasks.txt`` files. Run it after
migrations:

.. code-block:: console

   python manage.py import_legacy_data

The import stops if either file is missing or tasks already exist in the
database. Legacy passwords are never imported; set a new password for each
imported user before they sign in. Keep legacy files containing credentials
private.

Tests
-----

Run the application test suite from the project directory:

.. code-block:: console

   python manage.py test

Build this documentation
------------------------

Install the documentation dependency and build HTML from the ``docs``
directory:

.. code-block:: console

   python -m pip install -r docs/requirements.txt
   python -m sphinx -E -W --keep-going -b html docs docs/_build/html

Open ``docs/_build/html/index.html`` to read the generated guide. The HTML
output is kept inside ``docs``.
