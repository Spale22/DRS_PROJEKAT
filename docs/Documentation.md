# Frontend demo

The React/Vite client currently provides a demo landing page, location browsing,
a location map, a location details dialog, and a location submission form. Start
the frontend from the repository root with:

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

The `/`, `/lokacije`, `/dodaj`, `/dnevnik` and `/prognoza` routes are client-side
routes. Location data and interactions currently use in-memory demo state:
submissions, ratings, favorites and comments are not persisted, and the selected
location image is only previewed in the current browser session. Authentication,
authorization and the backend API are not connected to this demo. Do not treat
these interactions as completed server-side features.

Validate the frontend with:

```sh
npm --prefix frontend run lint
npm --prefix frontend run build
```

# Deployment configuration

Copy the root `.env.example` to a private `.env` on each computer. Docker Compose
resolves the `DERIVED` section when it reads the file, including proxy addresses,
the browser origin and connection URLs for MySQL and Redis.
[Docker Compose interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

## Initial administrator and user schema

The application migrations now include user identities and private profile fields.
New users default to the `fisher` role and authentication version `1`. Email
identities are normalized by trimming surrounding whitespace and converting to
lowercase, with a database unique constraint. The user primary key is an unsigned
BIGINT. Existing location tables are preserved by the new migration; user foreign
keys skipped by the original location migration are not added by this change.
Registration and authentication endpoints are not yet connected.

After applying the migrations, `python -m db.seed` creates the initial administrator
from `ADMIN_EMAIL` and `ADMIN_PASSWORD`, then runs the existing fish-species and tag
seed. Both administrator credentials must be configured. The password is hashed
with Werkzeug scrypt. Repeating the command preserves an existing administrator's
password and profile. If the email belongs to a non-administrator, the command
fails instead of changing that user's role.

The initial administrator has a synthetic technical profile (`System Administrator`,
birth date `1970-01-01`, unspecified gender and `N/A` address fields). These are not
personal details read from the environment.

User schema and administrator seed checks are in `tests/db`. Run them only with
`TEST_DATABASE_URL` pointing to an empty disposable MySQL database. They refuse a
nonempty schema and clean up their own migrations afterward. From the repository
root, using the backend Pipenv environment:

```sh
python -m pytest -p no:cacheprovider tests/backend/unit/test_user_identity.py tests/db
```

## Local deployment

Use `compose.yaml` to run all four containers on one computer. Keep the
template's service names `engine`, `db` and `redis`. Configure Gmail as described in
[Credentials and SMTP](#credentials-and-smtp) if you want to send email.

Keep `ENGINE_APP="backend.bootstrap.app:create_app()"` and
`WORKER_MODULE=backend.worker`. Engine runs Gunicorn and the RQ dispatcher in
the same container. The Docker health check requires Flask readiness, which
checks MySQL and Redis, and a running RQ dispatcher.

In local mode, `CLIENT_PORT` is the browser-facing host port. `ENGINE_PORT`,
`DB_PORT` and `REDIS_PORT` are internal container ports. If you change them,
the derived addresses, service listeners and health checks all use the new
values.

Start the current runtime from the repository root.

```sh
docker compose up -d --build --wait
```

For a new database with the application migrations and seed available, run
the initialization commands explicitly before starting Engine.

```sh
docker compose up -d --wait db redis
docker compose build engine
docker compose run --rm --no-deps --entrypoint python engine -m alembic -c db/alembic.ini upgrade head
docker compose run --rm --no-deps --entrypoint python engine -m db.seed
docker compose up -d --build --wait --remove-orphans
```

Open `http://127.0.0.1:8080` with the template settings. For subsequent starts
after initialization, run `docker compose up -d --wait`.

## Three-computer LAN deployment

Use a separate copy of the template on each computer. The examples below use
private addresses `192.168.1.10` for Client, `192.168.1.20` for Engine and
`192.168.1.30` for Data. Start Data, then Engine, then Client.

### Data host

Set the bind IP for both MySQL and Redis. Set `MYSQL_DATABASE`, `MYSQL_USER`,
`MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` and `REDIS_PASSWORD` in the Data host's
private `.env`. Use fresh credentials for the LAN deployment.

```dotenv
DATA_BIND_IP=192.168.1.30
```

```sh
docker compose -f compose.data.yaml up -d --wait
```

### Engine host

Set the Engine bind address, the browser-facing Client address, and the Data
address. Copy the Data host's `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`
and `REDIS_PASSWORD` so the generated URLs use the same credentials.
Set `JWT_SECRET_KEY`, administrator credentials and Gmail settings on this host.

```dotenv
CLIENT_HOST=192.168.1.10
ENGINE_BIND_IP=192.168.1.20
DB_HOST=192.168.1.30
REDIS_HOST=${DB_HOST}
```

After the Data host is ready, run the same explicit initialization steps on
Engine from the repository root when the application migrations and seed are
available.

```sh
docker compose -f compose.app.yaml build engine
docker compose -f compose.app.yaml run --rm --no-deps --entrypoint python engine -m alembic -c db/alembic.ini upgrade head
docker compose -f compose.app.yaml run --rm --no-deps --entrypoint python engine -m db.seed
docker compose -f compose.app.yaml up -d --build --wait --remove-orphans
```

### Client host

Set the Client bind address and the Engine address used by the reverse proxy.

```dotenv
CLIENT_HOST=192.168.1.10
ENGINE_HOST=192.168.1.20
```

```sh
docker compose -f compose.client.yaml up -d --build
```

Open `http://192.168.1.10:8080`. If you change a published LAN port, use the same
`CLIENT_PORT` on Client and Engine, the same `ENGINE_PORT` on Client and Engine,
and the same `DB_PORT` and `REDIS_PORT` on Data and Engine. The LAN Compose
files map the published ports to container ports `8000` for Engine, `3306`
for MySQL and `6379` for Redis. Limit the
Engine port to the Client host and the MySQL and Redis ports to the Engine
host in the Docker-aware firewall.

## Credentials and SMTP

Use long, random alphanumeric credentials for the MySQL application user and
Redis. Interpolation inserts them directly into the connection URLs without
URL encoding. Keep private `.env` files outside version control.

For Gmail on the computer running Engine, set `SMTP_USERNAME` to the Gmail
address and `SMTP_PASSWORD` to its Google App Password. Keep
`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587` and `SMTP_SECURITY=starttls`.
Leave `SMTP_FROM` empty to use `SMTP_USERNAME` as the sender. Keep both
credentials empty when checking the runtime without sending email.
[Google App Passwords](https://support.google.com/mail/answer/185833)

For local development with Mailpit, set the following values in `.env` and
open `http://127.0.0.1:8025` after starting Compose.

```dotenv
COMPOSE_PROFILES=dev
SMTP_HOST=mailpit
SMTP_PORT=1025
SMTP_SECURITY=mailpit
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM=dev@example.test
```

## Validate the Compose configuration

From the repository root, validate the template without starting containers.

```sh
docker compose --env-file .env.example config --quiet
```

On each LAN computer, validate its private `.env` with the Compose file used on
that computer. For example, run `docker compose -f compose.app.yaml config --quiet`
on Engine. The quiet option avoids printing resolved credentials.
