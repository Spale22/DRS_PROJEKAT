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

The separate `/registracija` page submits real registrations to the Engine.
Location browsing and interactions described above remain a client-side demo.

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
Registration and cookie-based backend authentication are connected through the
endpoints below. Registration does not sign users in. The frontend login screen
and authenticated navigation are scheduled separately.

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
python -m pytest -p no:cacheprovider tests/backend/unit/test_user_identity.py tests/backend/unit/test_registration.py tests/db
```

## Registration

`POST /api/v1/auth/register` accepts `application/json` with `first_name`,
`last_name`, `email`, `birth_date` (`YYYY-MM-DD`), `gender`, `country`, `street`,
`street_number` and `password`. Every field is required. The house number is text
(for example `12A`). Password confirmation is checked by the form and is not sent
to the API. Unknown fields, including `role`, `auth_version` and `password_hash`,
are rejected. The server always creates a `fisher` with authentication version `1`.

Names, address fields and email are trimmed; email is lowercased. Passwords are
preserved exactly and must contain 8–128 characters, not only whitespace. Birth
dates must be real dates and cannot be in the future; no minimum age is imposed.
Profile text lengths follow the user schema. The server validates independently
of the React Hook Form/Zod client validation.

Success returns `201` and only `{ "id": "42", "email": "user@example.test",
"role": "fisher" }`, with `Cache-Control: no-store`. IDs are decimal strings.
No password, hash, JWT or authentication cookies are returned. The SQL unique
constraint handles concurrent registrations of the same normalized email;
exactly one succeeds and the other returns `409`.

The request Origin must exactly match an entry in `ALLOWED_ORIGINS`. Missing or
untrusted Origin returns `403`, malformed JSON `400`, unsupported media type
`415`, invalid or unknown fields `422`, and unavailable SQL infrastructure `503`.
Errors use the existing `error.code`, `error.message`, optional `error.fields`
and `request_id` envelope. The form shows field errors, prevents resubmission
while a request is pending, and shows account creation only after a valid `201`.

For a complete registration flow, use the initialized Docker deployment below.
The Vite development server proxies `/api` to `http://127.0.0.1:8000` by default;
set `API_PROXY_TARGET` in its process environment to a different reachable
Engine URL when needed. Configure the Engine's `ALLOWED_ORIGINS` for the exact
Vite browser origin, such as `http://localhost:5173`. Docker/Nginx keeps using its
existing same-origin proxy and does not use `API_PROXY_TARGET`.

Run the form and validation checks with `npm --prefix frontend test`.

## Login credential checks

`backend.bootstrap.identity.build_login_service(database, redis, hmac_secret=...)`
composes the SQL reader, password verifier and login protection on the existing
database and Redis clients. The caller must supply one stable shared HMAC secret
of at least 32 bytes across Engine processes. There is no generated production
fallback secret. The application now binds it to `JWT_SECRET_KEY` and the
cookie-setting `POST /api/v1/auth/login` endpoint.

`LoginService.authenticate(email, password, client_ip=...)` trims and lowercases
email, preserves the password exactly, and accepts a canonical source IP address
from the trusted transport. It does not read forwarded headers. The SQL
transaction closes before password verification; each call reads the current
hash, role and authentication version. Unknown accounts run a dummy Werkzeug
scrypt check and raise the same `InvalidCredentials` error as a wrong password.
SQL collation aliases are not accepted as another spelling of the canonical
email identity.

Three failures in a rolling 15-minute window block that normalized email for
15 minutes from the third failure. Redis Lua scripts use server time and atomic
updates. A success before blocking clears failures, with another atomic block
check after hashing. An active block cannot be cleared by a concurrent success;
blocked attempts do not extend it. Unknown accounts follow the same policy.
The failed-attempt sorted set and block marker use `fishing:v1:auth:failed:` and
`fishing:v1:auth:block:` plus an HMAC-SHA256 email digest, without plaintext email.

Credential checks also share a limit of 30 attempts per source IP in a 60-second
window under `fishing:v1:auth:ip:<canonical_ip>`. Successful attempts count toward
this IP limit. IPv4-mapped IPv6 addresses share the IPv4 quota. `LoginThrottled`
includes the remaining `retry_after_seconds`; SQL/Redis failures raise the shared
`Unavailable` error and do not produce a successful login result. A returned
`VerifiedLogin` contains only ID, role and the checked authentication version;
it is a credential snapshot, not an active session or authorization grant.

Run the checks below with `TEST_DATABASE_URL` pointing to an empty disposable
MySQL database and `TEST_REDIS_URL` to disposable Redis 7.4. Tests clean up their
own database migrations and Redis keys; no SQLite or Redis substitute is used.

```sh
python -m pytest -p no:cacheprovider tests/backend/unit/test_login.py tests/db/test_login_mysql.py tests/backend/integration/test_login_attempts.py
```

## Cookie sessions, identity and authorization

`JWT_SECRET_KEY` is mandatory and must contain at least 32 UTF-8 bytes. Use one
private, high-entropy value across Engine processes; the example value is for
local development. There is no generated fallback. `JWT_COOKIE_SECURE=false`
supports local/LAN HTTP; use `true` with HTTPS. Tokens use HS256 and are accepted
only from cookies, never Authorization headers or query parameters.

| Endpoint | Request | Success |
| --- | --- | --- |
| `POST /api/v1/auth/login` | JSON `email`, `password`; exact allowed Origin | 200, user identity and access/refresh cookies |
| `POST /api/v1/auth/refresh` | Refresh cookie, refresh CSRF header, allowed Origin; empty body permitted | 200, user identity and new access/CSRF cookies |
| `POST /api/v1/auth/logout` | Refresh cookie, refresh CSRF header, allowed Origin; empty body permitted | 204, current SID revoked and cookies cleared |
| `GET /api/v1/me` | Access cookie | 200, current user identity |

Identity responses use `{ "user": { "id": "42", "email": "user@example.test",
"first_name": "Ime", "last_name": "Prezime", "role": "fisher" } }`. They never
contain JWTs, session IDs, hashes or private address/birth-date fields. `/me` is
the basic identity contract for the upcoming Auth Context; profile editing is
not implemented yet. Authentication responses and errors use `Cache-Control:
no-store` and the existing request-ID/error envelope. Invalid credentials return
401, expired tokens 401 with `token_expired`, missing/revoked sessions 401, and
failed Origin/CSRF checks 403. Login limits return 429 with `Retry-After` and
`error.retry_after_seconds`. Unavailable SQL/Redis returns 503 without issuing
or clearing authentication cookies.

The access token lasts 15 minutes, capped by the session deadline. Refresh lasts
exactly 7 days from login and is not rotated in this version. Refresh reads the
existing SID, never recreates it and never extends its deadline. Both token
types carry a decimal-string `sub`, random `sid`, `auth_version` and
`session_exp`; SQL supplies the authoritative current role, not JWT claims.
Login rereads the account and rejects a changed authentication version after
password verification, rather than issuing a new version from stale credentials.

`access_token_cookie` is HttpOnly, host-only, path `/`; `refresh_token_cookie`
is HttpOnly, host-only, path `/api/v1/auth/`. All cookies use SameSite=Lax and
the configured Secure flag. Flask-JWT-Extended supplies double-submit CSRF:
readable `csrf_access_token` and `csrf_refresh_token` cookies both use path `/`.
Send the matching value as `X-CSRF-TOKEN` on unsafe requests. Normal protected
requests use access CSRF; refresh and logout use refresh CSRF. Logout therefore
works after access expiry. A failed refresh/CSRF check cannot claim logout or
clear cookies. Successful logout deletes only its current SID and publishes
D's `session.revoked` event after deletion. Previously captured tokens then fail
even if publication has no subscribers, since Redis remains authoritative.

Active session records use `fishing:v1:auth:session:<sid>` with `user_id`,
`auth_version`, `expires_at` and an absolute Redis expiry matching the refresh
deadline. There is no user-to-SID index or JTI blacklist. Every protected request
checks the matching SID and rereads a live SQL identity with a short-lived
session. Deleted users and changed `auth_version` invalidate existing access
and refresh tokens without enumerating SIDs. Role changes take effect on the
next authorization check. Credential/session values are excluded from errors
and token DTO representations.

Other modules can import `get_active_user()` and `require_role(*roles)` from
`backend.api.authentication`. `CurrentUser` contains `id`, `role`, `session_id`
and `auth_version`. Guards accept only explicitly listed roles; admin has no
implicit bypass. Resource ownership checks remain the responsibility of each
module. The same composed adapter implements D's existing `ws_auth` port;
WebSockets use the original access expiry and fresh SQL/SID checks on periodic
revalidation and before notification delivery. Revocation, role/version changes
or deleted users close with 4401; unavailable dependencies close with 1013.

Login IP limits use the direct peer by default. Set
`AUTH_TRUSTED_PROXY_CIDRS` to comma-separated actual Nginx peer IPs/CIDRs when
Engine is behind the Client proxy. Existing Nginx overwrites `X-Forwarded-For`
with its immediate browser peer. Only configured trusted peers may supply that
single IP; comma-separated chains and malformed values are rejected. Keep the
list narrow and the Engine reachable only through the intended network path.
With an empty list, browsers behind one proxy share that proxy's 30/min quota.

Session tests require both disposable MySQL and Redis instances. The DB tests
refuse a nonempty schema or auth namespace and remove their own state. They
exercise real cookies/CSRF, fixed refresh deadlines, revocation, fresh SQL roles,
dependency failures and the real WebSocket adapter:

```sh
python -m pytest -p no:cacheprovider tests/backend/unit tests/db tests/backend/integration/test_login_attempts.py tests/backend/integration/test_redis_foundation.py tests/backend/integration/test_websocket.py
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
