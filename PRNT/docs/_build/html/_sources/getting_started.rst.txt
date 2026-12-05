Getting started
===============

Prerequisites
-------------

Install Python 3.12 or newer and pip. MariaDB is the default database; this
guide uses SQLite for a quick local start. The project README also explains
MariaDB configuration.

Install and configure
---------------------

Run these commands in Windows PowerShell from the project directory containing
``manage.py``:

.. code-block:: powershell

   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"

Skip the copy if you already have an ``.env`` file you want to keep. Open
``.env``, set ``DJANGO_SECRET_KEY`` to the generated key, and set
``DB_ENGINE=sqlite``. Keep the key and ``.env`` private. Environment variables
already set in the terminal take precedence over values in ``.env``.

Run the application
-------------------

.. code-block:: powershell

   python manage.py migrate
   python manage.py runserver

Open http://127.0.0.1:8000/ and select **Create account**. To stop the server,
press Ctrl+C in its terminal.

Run tests
---------

In another terminal, activate the same virtual environment and run:

.. code-block:: powershell

   python manage.py test prnt

Tests use a separate database. With MariaDB, the account needs permission to
create and remove the test database. If that database already exists,
investigate before allowing Django to replace it.

.. warning::

   The provided settings are for development. Public registration immediately
   grants the selected role; do not expose this setup to untrusted users.
