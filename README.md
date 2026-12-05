# News Application

A Django news application with Reader, Editor, and Journalist accounts,
publisher management, article approval, subscriptions, and a REST API.

For the user guide, open [the generated documentation](PRNT/docs/_build/html/index.html).
To rebuild it, first configure `.env` as described below, then run these
commands from the `PRNT` directory:

```powershell
python -m pip install -r requirements.txt
python -m pip install -r docs\requirements.txt
python -m sphinx -b html docs docs\_build\html
```

Readers follow publishers and journalists. Journalists submit articles and
manage newsletters; editors review articles and manage publishers. The REST
API provides token-authenticated article access.

## Run with Docker

Install Docker and start its daemon. From the `PRNT` directory, create and
configure `.env` as described in **Installation and environment** below, then
build the image:

```powershell
docker build -t prnt-news .
```

For a disposable local SQLite instance, run:

```powershell
docker run --rm -p 127.0.0.1:8001:8000 --env-file .env `
    -e DB_ENGINE=sqlite prnt-news `
    sh -c "python manage.py migrate && exec python manage.py runserver 0.0.0.0:8000"
```

Open `http://127.0.0.1:8001/`. Stop the container with Ctrl+C. Its SQLite
database is deleted with the container; this command does not use or change
the host's database. For MariaDB, provide connection settings reachable from
the container instead of `127.0.0.1` and run migrations before starting the
server. The image uses Django's development server and is not for production.

## Secrets and reviewer access

Reviewers can use SQLite and register their own test accounts through
**Create account**; no shared passwords are required. Registration immediately
grants the selected role, so use this development setup only in a trusted
environment.

Generate a unique Django key using the command in **Installation and
environment** and place it in the local `.env` as `DJANGO_SECRET_KEY`. If
using MariaDB, create a database user with a strong password and set
`DB_PASSWORD` in `.env` as described in **MariaDB setup**. For real email,
obtain SMTP credentials from your email provider and configure
`EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD` in `.env`; the default console
email backend needs no credentials.

An API token is optional unless you want to use the API or approval callback.
After starting the server and registering an account, obtain a token using the
credential prompt in the **API** section. For Docker, use port `8001` instead
of `8000`. To enable the approval callback, place the token in the local
`.env` as `APPROVED_ARTICLE_API_TOKEN` and restart the application. Tokens
created in the disposable Docker database are lost when that container is
removed, so use a persistent database when testing the callback across
restarts.

Never commit `.env`, passwords, tokens, databases, or credential text files.
If a reviewer needs credentials, provide temporary access through a private
channel rather than including secrets in a public submission.

## Design

### Requirements

| Role | Can do |
| --- | --- |
| Reader | Register, browse approved articles and newsletters, subscribe to publishers and journalists |
| Journalist | Browse approved content, manage own articles and newsletters, publish independent articles, and see own drafts; subscriptions require a separate Reader account |
| Editor | Review, approve, edit and delete any article, manage newsletters, publishers and profiles |

- Articles start unapproved; only approved articles are visible to readers
  and other journalists.
- Journalists can publish their own independent articles from the article
  detail page. Publisher articles go through editor review; assigning a new
  publisher to an approved article returns it to review.
- Only approved articles can be added to newsletters.
- Publication notifies subscribers and, if configured, calls the approval
  endpoint (`/api/approved/`).

### UI plan

| Page | URL | Audience |
| --- | --- | --- |
| Register / log in | `/accounts/register/`, `/accounts/login/` | Everyone |
| Article list | `/articles/` | All roles (filtered by role) |
| Article detail | `/articles/<id>/` | All roles; authors can publish their own independent drafts |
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

## Prerequisites

- Python 3.12 or newer, with `pip`.
- MariaDB server and a database account (the default database). SQLite needs
  no separate server; see "Using SQLite instead" below.

Run the following commands from the `PRNT` project directory, which contains
`manage.py` and `requirements.txt`. From the repository root, enter it with
`cd PRNT`. The examples use Windows PowerShell. If using a virtual
environment, activate it in each new terminal.

## Installation and environment

1. Optionally create and activate a virtual environment, then install the
   dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

2. Copy the example configuration and generate a unique Django secret key.
   Skip the copy if `.env` already exists and contains settings you want to
   keep:

```powershell
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

3. Open `.env` and set `DJANGO_SECRET_KEY` to the generated value and
   `DB_PASSWORD` to the password you choose in the MariaDB setup below. The
   project uses MariaDB by default; to use SQLite instead, see "Using SQLite
   instead". Configure email and the approval callback if needed.

`python-dotenv` loads the project-root `.env` when Django starts. See
[.env.example](PRNT/.env.example) for the available database, email, and callback
settings; leave secret values out of the example file.

The repository ignores `.env`; do not commit it or share its contents. Process
environment variables take precedence over `.env`. Changing the secret key
invalidates existing signed sessions and tokens such as password-reset links.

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

## Migrate, run, and test

After configuring the database and `DJANGO_SECRET_KEY`, run:

```powershell
python manage.py migrate
python manage.py runserver
```

Open `http://127.0.0.1:8000/` and use **Create account** to register.
Optionally run `python manage.py createsuperuser` in another terminal to
create a superuser. The server uses development settings and needs further
hardening before deployment.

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

Databases created before the app was renamed from `PRNT` to `prnt` have
migration history under the old label. Do not run migrations against them
without first backing up and planning the database migration. For disposable
development databases, a fresh database is an alternative.

Account email addresses are required at registration and must be unique,
ignoring case (they are stored lowercase; accounts created without an email
store NULL). Migration `0003` normalises existing emails and stops with a
list of user ids if duplicates already exist; fix those accounts, then re-run
`python manage.py migrate`.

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
   the publishers associated with your profile. Publish an independent
   article from its detail page, or ask an Editor to approve a publisher
   article under **Review articles**.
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
