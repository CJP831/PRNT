# News Application

A Django news application with Reader, Editor, and Journalist accounts,
publisher management, article approval, subscriptions, and a REST API.

For the user guide, open [the generated documentation](docs/_build/html/index.html).
To rebuild it, first configure `.env` as described below, then run these
commands from the project directory:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r docs\requirements.txt
python -m sphinx -b html docs docs\_build\html
```

Readers follow publishers and journalists. Journalists submit articles and
manage newsletters; editors review articles and manage publishers. The REST
API provides token-authenticated article access.

## Getting started

The examples below use Windows PowerShell. Run them from the repository root,
the directory containing `manage.py`.

Choose either a local virtual environment or Docker. Both quick starts use
SQLite, so no database server is needed. The settings and development server
are **not suitable for production**: debug mode is enabled, and public
registration grants the selected role immediately.

### Option 1: Run locally with a virtual environment

1. Install Python 3.12 or newer with `pip`. Create and activate a virtual
   environment, then install the application dependencies:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

   In each new terminal, return to the application directory and activate
   the environment again. Use `deactivate` when finished.

2. Create your own configuration file if one does not already exist:

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

3. If `.env` does not already contain your Django secret key, generate one:

   ```powershell
   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```

   Open `.env` in a text editor. Paste the generated key after
   `DJANGO_SECRET_KEY=` (or keep your existing key) and set
   `DB_ENGINE=sqlite`. Save it without adding quotes or spaces around the
   values. Leave the optional email and callback settings at their defaults
   for this quick start.

4. Create the database tables and start the application:

   ```powershell
   python manage.py migrate
   python manage.py runserver
   ```

5. Open `http://127.0.0.1:8000/` and select **Create account**. Stop the
   server with Ctrl+C. The SQLite database remains in `db.sqlite3` between
   local runs. Optionally, run `python manage.py createsuperuser` in another
   activated terminal to create an administrator.

### Option 2: Build and run with Docker

1. Install Docker Desktop (or Docker Engine) and start the Docker daemon.
   From the application directory, build the image:

   ```powershell
   docker build -t prnt-news .
   ```

2. If you have not already configured `.env`, copy the example without
   overwriting an existing file:

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   ```

3. If `.env` does not already contain your secret key, generate one using the
   image; this does not require Python on the host:

   ```powershell
   docker run --rm --entrypoint python prnt-news -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```

   Open `.env`, paste the key after `DJANGO_SECRET_KEY=`, and set
   `DB_ENGINE=sqlite`. Use plain, unquoted values with no spaces around `=`;
   Docker's `--env-file` does not interpret `.env` files exactly like
   `python-dotenv`. Keep any existing key if you are reusing an existing
   configuration.

4. Run database migrations and start the server in a disposable container:

   ```powershell
   docker run --rm -p 127.0.0.1:8001:8000 --env-file .env `
       -e DB_ENGINE=sqlite prnt-news `
       sh -c "python manage.py migrate && exec python manage.py runserver 0.0.0.0:8000"
   ```

5. Open `http://127.0.0.1:8001/` and select **Create account**. Stop the
   container with Ctrl+C. This example removes the container and its SQLite
   database when stopped; it does not use the host's database. Do not use it
   for data you need to keep.

For MariaDB instead, see [MariaDB setup](#mariadb-setup). In Docker, use a
database host reachable from the container: `127.0.0.1` refers to the
container itself. Remove `-e DB_ENGINE=sqlite` from the run command and use
the MariaDB settings in `.env`.

### Secrets and environment variables

- See [`.env.example`](.env.example) for the available configuration values.
- Each installation needs its own unpredictable `DJANGO_SECRET_KEY`. Never
  commit or share the key, `.env`, database passwords, email credentials, or
  API tokens. `.env` is ignored by Git and excluded from the Docker build.
- For local runs, `python-dotenv` reads `.env` and existing process
  environment variables take precedence. Clear conflicting process values
  in the terminal if the file settings appear to be ignored.
- `docker run --env-file .env` explicitly supplies the file to the container;
  the file is not copied into the image. An explicit `-e` value overrides
  the corresponding value from `--env-file`.
- For MariaDB, create your own database account and password. Real SMTP
  credentials and the approval callback token are optional; see
  [Email and approval notifications](#email-and-approval-notifications).
  To acquire an application API token, use the login example in [API](#api).
- Changing the Django secret key invalidates signed sessions and tokens such
  as password-reset links. Retain your own key securely between runs.

## Design

### Requirements

| Role | Can do |
| --- | --- |
| Reader | Register, browse approved articles and newsletters, subscribe to publishers and journalists |
| Journalist | Browse approved content, manage own articles and newsletters, and see own drafts; subscriptions require a separate Reader account |
| Editor | Review, approve, edit and delete any article, manage newsletters, publishers and profiles |

- Articles start unapproved; only approved articles are visible to readers
  and other journalists.
- Only users with the Editor role can approve articles, including independent
  articles. Assigning a new publisher to an approved article returns it to review.
- Only approved articles can be added to newsletters.
- Editors and newsletter authors can delete a newsletter from its detail
  page after confirmation; its articles are preserved.
- Publication notifies subscribers and, if configured, calls the approval
  endpoint (`/api/approved/`).

### UI plan

| Page | URL | Audience |
| --- | --- | --- |
| Register / log in | `/accounts/register/`, `/accounts/login/` | Everyone |
| Article list | `/articles/` | All roles (filtered by role) |
| Article detail | `/articles/<id>/` | All roles, filtered by visibility |
| Create / edit / delete article | `/articles/new/`, `/articles/<id>/edit/`, `/articles/<id>/delete/` | Journalists (own), editors |
| Review queue and approve | `/articles/review/` | Editors |
| Newsletters | `/newsletters/` and its detail, create, edit and delete pages | Role-dependent |
| Subscriptions | `/accounts/subscriptions/` | Readers |
| Publishers and profiles | `/publishers/` | Editors and superusers |

### Normalised tables

```mermaid
erDiagram
    CustomUser ||--o| Journalist : "profile"
    CustomUser ||--o| Editor : "profile"
    CustomUser }o--o{ Publisher : "subscribes"
    CustomUser }o--o{ Journalist : "subscribes"
    Publisher }o--o{ Editor : "has"
    Publisher }o--o{ Journalist : "has"
    Journalist |o--o{ Article : "writes"
    Publisher |o--o{ Article : "publishes"
    Journalist ||--o{ Newsletter : "authors"
    Newsletter }o--o{ Article : "contains"
```

Each entity has its own table, and many-to-many relationships use join
tables to avoid repeating groups. Articles reference a journalist, a
publisher, or both through foreign keys.

## MariaDB setup

Start MariaDB, then open the MariaDB client as an administrator account (you
will be prompted for the password):

```powershell
mariadb -u root -p
```

If `mariadb` is not on your `PATH`, run it from the server's `bin` folder, for
example `& 'C:\Program Files\MariaDB 13.0\bin\mariadb.exe' -u root -p`. Older
installations name the client `mysql`. Then create the database and
application account, replacing the password placeholder with a unique strong
password:

```sql
CREATE DATABASE news_app CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'news_app'@'localhost' IDENTIFIED BY '<strong-unique-password>';
GRANT ALL PRIVILEGES ON news_app.* TO 'news_app'@'localhost';
GRANT ALL PRIVILEGES ON `test\_news\_app`.* TO 'news_app'@'localhost';
```

The second grant permits Django to create and remove its separate
`test_news_app` test database. Use an account host appropriate for your
connection, and reserve that database exclusively for tests. Enter passwords
securely in your MariaDB client; avoid saving them in scripts or shell history.

Set the password in `.env`; the other values match `.env.example`:

```dotenv
DB_ENGINE=mariadb
DB_NAME=news_app
DB_USER=news_app
DB_PASSWORD=<strong-unique-password>
DB_HOST=127.0.0.1
DB_PORT=3306
```

Adjust the account host and connection details to match your MariaDB
installation. The project uses PyMySQL, installed from the requirements file.
Start the MariaDB server before running migrations or tests. If the connection
fails, check that the server is listening, the host and port match, and the
account has the required privileges. Process environment variables override
`.env`; clear any conflicting `DB_*` values in the current terminal.

### Using SQLite instead

Set `DB_ENGINE=sqlite` in `.env` (or `$env:DB_ENGINE = 'sqlite'` in the
current terminal) to use a local `db.sqlite3` file with no database server;
the other `DB_*` values are then ignored. Switching databases does not copy
existing data.

### Isolated local instance on Windows

If you configured the separate local instance for this project, its data is
under `%LOCALAPPDATA%\news_app\mariadb` and it listens only on `127.0.0.1`
port `3307`. Its generated application credentials are already in `.env`;
the administrator credentials are stored separately under
`%LOCALAPPDATA%\news_app`. Keep both locations private.

This instance is not a Windows service and does not automatically start
after a reboot. If it is not already running, start it in a separate
PowerShell window and leave that window open:

```powershell
$maria = 'C:\Program Files\MariaDB 13.0'
$data = Join-Path $env:LOCALAPPDATA 'news_app\mariadb'
& (Join-Path $maria 'bin\mariadbd.exe') --no-defaults `
    "--basedir=$maria" "--datadir=$data" --port=3307 `
    --bind-address=127.0.0.1 --console
```

This command applies only to that initialized instance and installation
path. It does not initialize a new database. Do not start a second server
against the same data directory. In the Django terminal, clear any conflicting
process-level password so the value in `.env` is used:

```powershell
$env:DB_PASSWORD = $null
```

Clear other conflicting `DB_*` process variables similarly, if applicable.
This only changes the current PowerShell session.

## Email and approval notifications

Email defaults to the console backend. To send real email, configure
`EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, and
`DEFAULT_FROM_EMAIL`. Use `true` or `false` for TLS and SSL; they cannot both
be enabled. For SMTP, set `EMAIL_BACKEND` to
`django.core.mail.backends.smtp.EmailBackend`.

To enable the approval callback, set `APPROVED_ARTICLE_API_TOKEN` to a valid
token for the configured `APPROVED_ARTICLE_API_URL`. The default callback is
this application's `/api/approved/`; obtain a token as shown below and restart
the application after changing `.env`. The callback receives the token,
including when configured to use another service. Use HTTPS outside local
development. The token is optional: if it is empty, approval still succeeds,
subscriber emails are still sent, and only the callback is skipped with a
logged warning. SMTP and callback request failures are logged after approval
is committed. Check the logs and arrange to retry notifications if delivery
fails.

## Run tests

Run automated tests in another terminal with the same environment activated:

```powershell
python manage.py test
```

Tests use a separate test database. For MariaDB, the configured account must
be able to create and drop the test database. Alternatively, set
`$env:DB_ENGINE = 'sqlite'` in the test terminal before running the command
to use SQLite for tests; this process environment setting overrides `.env`.
The isolated local account is configured for the `test_news_app` test
database. Ensure that database is not used for anything else: Django creates
and destroys it during the test run.

To run only the application tests, use `python manage.py test prnt`. If a test
database already exists, investigate before allowing Django to replace it;
do not use `--noinput` unless it is safe to remove that database.

For an optional local SMTP integration test, start an isolated Mailpit server
in a separate terminal:

```powershell
docker run --rm -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit
```

In the activated application terminal, select the disposable SQLite test
database and run the test against that server:

```powershell
$env:DB_ENGINE = 'sqlite'
$env:PRNT_TEST_SMTP_PORT = '1025'
$env:PRNT_TEST_MAILPIT_HTTP_PORT = '8025'
python manage.py test prnt.tests.SmtpIntegrationTests
Remove-Item Env:\PRNT_TEST_SMTP_PORT, Env:\PRNT_TEST_MAILPIT_HTTP_PORT
```

The test uses only loopback and example addresses. Stop Mailpit with Ctrl+C;
without both port variables, this optional test is skipped.

Databases created before the app was renamed from `PRNT` to `prnt` have
migration history under the old label. Do not run migrations against them
without first backing up and planning the database migration. For disposable
development databases, a fresh database is an alternative.

Account email addresses are required at registration and must be unique,
ignoring case (they are stored lowercase; accounts created without an email
store NULL). Migration `0003` normalises existing emails and stops with a
list of user ids if duplicates already exist; fix those accounts, then re-run
`python manage.py migrate`.
Migration `0007` also converts legacy whitespace-only email addresses to NULL
on databases that already applied `0003`.

## Try the application

1. Register a Journalist, a Reader, and an Editor account. Registration is
   public and grants the selected role immediately; use test accounts only in
   a trusted development environment.
2. As the Editor, use **Manage publishers** to create a publisher and assign
   editor or journalist profiles. Journalist registration creates a linked
   profile automatically.
3. As the Reader, open **Subscriptions**, select a publisher and a journalist,
   and save. A journalist needs a separate Reader account to subscribe.
4. As the Journalist, create an article. Choose **Independent** or one of
   the publishers associated with your profile. Ask an Editor to approve
   the article under **Review articles**.
5. Create a newsletter and select approved articles. Articles and newsletters
   can be edited and deleted in the application. Subscribers receive
   publication emails through the configured backend; the default console
   backend writes them to the server terminal. A followed article appears in
   the Reader's subscribed API feed. The callback token is optional.

## Role management

New users select Reader, Editor, or Journalist during registration. Editors
receive article/newsletter editing and deletion permissions; journalists can
create and manage content. These roles are self-selected, so public
registration grants these privileges without administrator approval.

The role is permanent. There is no role-change screen, and saving an existing
account with a different role raises a `ValidationError`. To use another
role, register a new account with its own unique email address.

The application never grants Django admin access to a role: `is_staff` is
forced to `False` for every non-superuser on each save (migration `0004`
revokes it from existing accounts), and the navigation has no admin link.
The application provides its role workflows through its own pages.
`/admin/` is reserved for superusers created with
`python manage.py createsuperuser`; in the admin, the role of an existing
account is read-only. Saving a user assigns the matching group and its
configured permissions via a `post_save` signal.

## Publisher management

Editors and superusers can use **Manage publishers** to create, edit, and
delete publishers, assign existing editor and journalist profiles, and create
or edit those profiles. A profile may optionally be linked to an account with
the corresponding role. Reassigning a journalist profile changes which account
can manage its existing articles and newsletters. Publishers with articles
cannot be deleted. Because Editor is available at registration, any registered
Editor can manage every publisher and profile without further approval.

## Subscriptions

Only readers can use publisher and journalist subscriptions. Migration
`0006` permanently deletes existing journalist subscription links; links
belonging to readers are preserved. Non-reader links are also cleared when
their accounts are saved.

Readers can manage subscriptions using **Subscriptions** in the navigation.
Their token-authenticated `/api/articles/subscribed/` feed contains approved
articles from their selected publishers and journalists.

## API

With the server running, register an account and obtain its token by posting
credentials to `/api/token/`. This PowerShell example prompts for credentials
and uses the returned token to list articles:

```powershell
$credentials = Get-Credential -Message 'Enter your news application login'
$body = @{
    username = $credentials.UserName
    password = $credentials.GetNetworkCredential().Password
} | ConvertTo-Json
$response = Invoke-RestMethod -Method Post `
    -Uri 'http://127.0.0.1:8000/api/token/' `
    -ContentType 'application/json' -Body $body
$headers = @{ Authorization = "Token $($response.token)" }
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/articles/' -Headers $headers
```

Send `Authorization: Token <token>` on every protected request. Missing,
invalid, or inactive-account tokens receive `401`; an authenticated user
without the required role receives `403`. Never commit tokens.
Obtain separate tokens for the Reader, Journalist, and Editor accounts when
trying role-specific requests. The token endpoint accepts username and
password, not the email address, and does not itself require a token.

| Method and endpoint | Access |
| --- | --- |
| `GET /api/articles/` | Authenticated users; approved articles only. |
| `GET /api/articles/<id>/` | Editors can see all articles; journalists can also see their own drafts; others see approved articles only. |
| `GET /api/articles/subscribed/` | Readers; approved articles from their subscriptions. |
| `POST /api/articles/` | Journalists; submit `title` and `content` as an independent article. |
| `PUT` or `DELETE /api/articles/<id>/` | Editors, or journalists for their own articles. |
| `POST /api/articles/<id>/approve/` | Editors. |
| `POST /api/approved/` | Any authenticated user; approval callback. |

For example, after a Reader selects subscriptions in the web interface:

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/articles/subscribed/' `
    -Headers $headers
```

To submit an article, obtain a Journalist token using the authentication
example above, then run:

```powershell
$articleBody = @{ title = 'Example article'; content = 'Article text' } |
    ConvertTo-Json
$article = Invoke-RestMethod -Method Post `
    -Uri 'http://127.0.0.1:8000/api/articles/' -Headers $headers `
    -ContentType 'application/json' -Body $articleBody
```

The new article starts unapproved. To approve it through the API, obtain an
Editor token and use the article ID:

```powershell
Invoke-RestMethod -Method Post `
    -Uri "http://127.0.0.1:8000/api/articles/$($article.id)/approve/" `
    -Headers $headers
```

The approval callback expects a JSON object with `id`, `title`, `content`,
`source`, and `source_name`, and returns `202` for valid input. See
[Email and approval notifications](#email-and-approval-notifications) for
callback configuration.
