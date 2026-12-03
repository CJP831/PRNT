Getting started
===============

Requirements
------------

For a local installation, use Python and pip. The supported Django dependency
is listed in ``requirements.txt``. Docker and Docker Compose are optional.

Run locally
-----------

Open a terminal in the ``Task Manager`` project directory and create a virtual
environment.

.. code-block:: powershell

   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver

On macOS or Linux, activate the environment with
``source .venv/bin/activate`` instead. Then run the remaining commands above,
using ``python3`` if that is the Python command on your system.

Open http://127.0.0.1:8000/ in a browser and sign in with the superuser account.
The Django administration site is available at
http://127.0.0.1:8000/admin/.

The local SQLite database is created under ``data/db.sqlite3``. Set
``TASK_MANAGER_DATA_DIR`` to use a different data directory.

Run with Docker
---------------

From the project directory, start the application with:

.. code-block:: console

   docker compose up --build

Open http://127.0.0.1:8000/. The Compose configuration stores database data in
a named Docker volume. Stop the container with ``Ctrl+C``; run
``docker compose down`` to remove the container while retaining the volume.

Security note
-------------

The included settings and Compose configuration use development defaults:
debug mode is enabled and a fallback secret key is provided. Do not expose this
configuration to the public internet. Before deployment, configure a strong
``DJANGO_SECRET_KEY``, set ``DJANGO_DEBUG=0``, and set
``DJANGO_ALLOWED_HOSTS`` to the intended host names.
