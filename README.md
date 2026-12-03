# Task Manager

A Django task-management application. The application source and Docker
configuration are in the [`Task Manager`](./Task%20Manager/) directory.

## Requirements

- Python 3.12 or later for a local virtual environment
- Docker Desktop or Docker Engine with Docker Compose for the container setup

## Keep the secret key private

The application needs a Django secret key. Generate a unique key on your
machine; do not copy a key from an example or commit it to the repository.

In PowerShell, generate and set a key for the current terminal:

```powershell
$env:DJANGO_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(50))"
```

On macOS or Linux:

```sh
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
```

Alternatively, create a local `Task Manager/.env` file containing
`DJANGO_SECRET_KEY=<your-generated-key>`. Docker Compose reads this file
automatically, and `.env` is ignored by Git. Never publish or commit the key
or `.env` file. Set the environment variable in your terminal as shown above
when running the app with Python.

## Run locally with a virtual environment

From the repository's M07T05 project directory:

```powershell
cd "Task Manager"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

For macOS or Linux, activate the environment with
`source .venv/bin/activate` instead of the PowerShell activation command.
Open <http://127.0.0.1:8000/> and sign in with the superuser account.

## Build and run with Docker

From the repository's M07T05 project directory, set `DJANGO_SECRET_KEY` as
described above (or add it to `Task Manager/.env`), then run:

```sh
cd "Task Manager"
docker compose up --build -d
docker compose exec task-manager python manage.py createsuperuser
```

Compose builds the image, applies database migrations, and starts the app.
Create the initial staff account with the command above, then open
<http://127.0.0.1:8000/>. The database is stored in a named Docker volume.
Run `docker compose down` to remove the container while keeping the database.
`docker compose down -v` also deletes the database volume.

## Security

The Compose setup is for local development: it enables Django debug mode and
the development server. Do not expose it to the public internet. For a real
deployment, use a production-ready server and configure a strong secret key,
`DJANGO_DEBUG=0`, and appropriate `DJANGO_ALLOWED_HOSTS`.

For additional usage information, see the
[Sphinx user guide](./Task%20Manager/docs/_build/html/index.html).
