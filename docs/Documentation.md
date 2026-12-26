# Frontend

The React/Vite client provides a landing page and the persistent location
browser and submission flow. Start the frontend from the repository root with:

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

The `/`, `/locations`, `/locations/new`, `/catches` and `/forecast` routes are
client-side routes. Former Serbian page URLs redirect to their English equivalents.
For authenticated users, the home page shows the first page of actual
locations. Catch journal and forecast are not yet connected. The `/locations`
page reads persistent locations from the Engine API and supports server-side
search and water-type filtering, pagination, details, ratings, favorites,
followed and popular locations, and
comments with a title and optional image. `/locations`
requires an authenticated fisher, author or administrator; interaction controls
are available to fishers and authors. `/locations/new` requires an authenticated
author and submits a location with a required JPEG, PNG or WebP image.
Coordinates accept either a decimal point or comma; the database stores six
decimal places. The map and details display decimals with a comma, omit trailing
zeros, and separate latitude from longitude with `/`. Existing saved coordinates
are not automatically changed. Authors can select coordinates on the map or
enter them manually. Water-type suggestions do not rewrite existing values;
search remains available for custom or older values.

The location API is mounted under `/api/v1` and requires an authenticated
session:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/fish-species`, `/tags` | Read form catalogs |
| GET | `/locations?page=&page_size=&search=&water_type=` | Search and paginate locations |
| GET | `/locations/popular`, `/me/favorites`, `/me/following` | Read ranked, favorite and followed locations |
| GET | `/locations/{id}`, `/locations/{id}/image` | Read location details and image |
| POST | `/locations` | Create a location using multipart `data` (JSON) and required `image` |
| PATCH / DELETE | `/locations/{id}` | Update an owned location or delete one when permitted |
| PUT / DELETE | `/locations/{id}/favorite` | Add or remove a favorite |
| PUT / DELETE | `/locations/{id}/follow` | Follow or unfollow a location |
| PUT | `/locations/{id}/rating` | Create or replace a rating |
| GET / POST | `/locations/{id}/comments` | Read comments or create a comment with optional image |
| GET | `/comments/{id}/image` | Read a comment image |

Location creation JSON uses `target_species_ids` and `tag_codes`; ratings use
`{"score": 1..5}` and comments use `{"title": "...", "body": "..."}`. Image
uploads are decoded and re-encoded by the server, which validates their actual
format and size. The season and time-of-day fields accept up to 100 characters
after trimming; duration and recommended fisher count must be positive
32-bit signed integers. Pagination uses pages from 1 through 92233720368547759
and page sizes from 1 through 100. Location and interaction mutations commit
through the application unit of work; ranking caches are invalidated only after
a successful database commit. PATCH requests include only changed fields;
an existing image is retained unless a replacement is uploaded. Comment
responses include `email_expected` and `email_queued` to distinguish an
authorless location from a failed notification enqueue. Following is independent
of favorites; catch-created notifications still require catch integration.

Apply migrations and run `python -m db.seed` before testing the location form.
The default seed provides the initial administrator and the species and tag
catalogs. Use the [demo dataset](#demo-dataset) for example locations and author
accounts. An account with the author role can add locations via `/locations/new`.

Validate the frontend with:

```sh
npm --prefix frontend run lint
npm --prefix frontend run build
```

# Deployment configuration

The separate `/register` page submits real registrations to the Engine.

Copy the root `.env.example` to a private `.env` on each computer. Docker Compose
resolves the `DERIVED` section when it reads the file, including proxy addresses,
the browser origin and connection URLs for MySQL and Redis.
[Docker Compose interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

## Initial administrator and user schema

The current MySQL schema is defined by the Alembic migration chain. Its head is
`catalog_integrity`. The [schema reference](../db/schema.sql) describes the current
tables. Initialize or upgrade the database with Alembic.

New users default to the `fisher` role and authentication version `1`. Email
identities are normalized by trimming surrounding whitespace and converting to
lowercase, with a database unique constraint. User, location and catalog IDs
use unsigned BIGINT. Follows link users to locations. Deleting a location
cascades to its dependent rows, and referenced species and tags are protected
from deletion. The comments index supports pagination by location, creation time
and ID.
Registration and cookie-based authentication are connected through the endpoints
below and the frontend login screen. Registration does not sign users in; its
confirmation links to `/login`.

After applying the migrations, `python -m db.seed` creates the initial administrator
from `ADMIN_EMAIL` and `ADMIN_PASSWORD`, then runs the existing fish-species and tag
seed. Both administrator credentials must be configured. The password is hashed
with Werkzeug scrypt. Repeating the command preserves an existing administrator's
password and profile. If the email belongs to a non-administrator, the command
fails instead of changing that user's role.

The initial administrator has a synthetic technical profile (`System Administrator`,
birth date `1970-01-01`, unspecified gender and `N/A` address fields). These are not
personal details read from the environment.

Run the full local suite from the repository root. The runner creates disposable
MySQL and Redis services and removes them afterward. It uses separate schemas
for migration tests and for ordinary MySQL cases.

```sh
bash scripts/test.sh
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
| `GET /api/v1/me` | Access cookie | 200, private profile (see below) |

Identity responses use `{ "user": { "id": "42", "email": "user@example.test",
"first_name": "Ime", "last_name": "Prezime", "role": "fisher" } }`. They never
contain JWTs, session IDs or hashes. Login/refresh expose only those five basic
identity fields; `/me` returns the additional private profile fields below.
Authentication responses and errors use `Cache-Control:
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

## Frontend login and session management

`/login` uses React Hook Form/Zod and the existing MUI theme. It normalizes
email, preserves the password exactly, shows server field/credential/network
errors and disables repeated submission while pending. A 429 response displays
the remaining `retry_after_seconds`/`Retry-After` time and permits manual retry
after it elapses. No automatic credential resubmission occurs.

`AuthProvider` loads `/api/v1/me` on startup and rechecks on window focus or
returning to a visible tab. Context holds only the basic user identity and
`checking`, `authenticated`, `anonymous` or `unavailable` status. JWTs and
credentials are never placed in Context, localStorage or sessionStorage.
An infrastructure failure leaves session verification unavailable, with a
manual retry; it is not presented as a successful logout. Navigation shows the
current user's name and logout, or login/registration links. Logout calls the
refresh-cookie endpoint directly and clears identity only after 204, or after
the server rejects the session with 401. Other logout failures visibly report
unconfirmed revocation and restore the prior identity.

Use the shared `apiClient` from `src/shared/api/client.ts` for JSON API calls.
`request('/api/v1/...', options)` returns the decoded body (null for 204), uses
same-origin credentials and reads current access CSRF for unsafe methods.
It accepts replayable string/FormData/URLSearchParams/Blob bodies and preserves
caller content types; do not set multipart Content-Type manually. Public calls
may opt into `authentication: 'none'`. `ApiError` exposes status, code, fields
and retryAfterSeconds. Only local `/api/v1/` paths are accepted.

Protected requests share one refresh per app instance. A 401 triggers at most
one retry, including late 401 responses arriving after that refresh completed.
Writes retry only on explicit `token_expired`/`unauthenticated` rejection,
where the API authentication guard rejected execution. Network failures,
unknown write results, 403 and 503 are not automatically replayed. Refresh and
logout use refresh CSRF; login is never refreshed or replayed. Cookie-changing
login/refresh/logout operations are serialized. A session change rejects old
responses/retries so an earlier account's request cannot be replayed as a new
user. `apiClient.refresh()` is also the shared entry point for D's future
WebSocket client; this change does not implement that client.

The App provides one TanStack Query client (locked `5.108.8`). Session changes,
identity/role changes and failed verification clear its query/mutation caches
and cancel in-flight query fetches. Running mutations can finish on the server;
their old responses cannot be reused through the Fetch wrapper. The demo UI's
user state is reset across session boundaries too. Other feature queries must
use this provider and pass query AbortSignals to `apiClient.request`.

`ProtectedRoute` waits for identity, sends an anonymous user to `/login` with
an allowlisted local return destination, offers retry when verification is
unavailable and denies unmatched roles. The existing `/locations/new` route admits
only `author`; admin has no implicit bypass. Public demo pages remain public.
The guard controls navigation UX; server role and ownership checks remain
authoritative. The profile-image API/UI integration and admin pages remain later
steps; shared database-backed image processing and storage are available for
profile and catch images.

## Private user profile

`/profile` is protected by the existing session guard and available to active
accounts. Navigation includes a "Moj profil" link. The form loads the private
profile with TanStack Query; the query key includes user ID and session boundary.
Private profile data stays out of Auth Context and browser storage. Query caches
are cleared on identity/role changes and logout. Rechecking the same identity on
focus preserves unsaved form edits. A confirmed name/email edit updates the basic
identity in navigation and supersedes earlier background identity reads.

| Endpoint | Request | Success |
| --- | --- | --- |
| `GET /api/v1/me` | Valid access session | 200, `{ "user": { ... } }` with private profile |
| `PATCH /api/v1/me` | Valid access session, access CSRF, exact allowed Origin, JSON | 200, updated private profile |

The private user object contains `id` (decimal string), `email`, `first_name`,
`last_name`, `birth_date` (`YYYY-MM-DD`), `gender`, `country`, `street`,
`street_number`, `role` and `created_at` (UTC ISO timestamp). It contains no
password, hash, authentication version, SID or JWT. Responses/errors are
`Cache-Control: no-store`.

PATCH accepts only the eight editable registration fields: names, email, birth
date, gender, country, street and street number. It requires at least one field;
missing fields remain unchanged. Unknown/protected fields (including `id`,
`role`, password and `auth_version`), nulls, wrong types, empty required text,
overlong values and invalid/future dates return 422. Text is trimmed; email is
trimmed/lowercased and must be valid and unique. An occupied email returns 409
and rolls back all submitted changes. The UI sends only dirty fields, preserves
edits on errors and disables duplicate submissions. No successful save is shown
unless the server's updated profile is received and validated.

The server derives the user ID from authentication and rereads current SQL
identity/version/role inside the profile transaction. Writes lock that user row,
so an earlier identity cannot write after a concurrent password/role change or
account deletion. Database errors roll back; deadlock/lock-timeout returns 409
for a manual retry and dependency failure returns 503. There is no automatic
retry after an uncertain write. For concurrent valid edits, only submitted
fields are updated and the last committed edit to a field wins.

After an author's name actually changes and SQL commits, the existing C-owned
`RankingCache.invalidate_after_commit(AUTHOR_PROFILE)` advances both ranking
generations. Private address edits and fisher name edits do not invalidate
rankings. Invalidation is best effort under the existing cache contract; a
cache failure does not claim that the committed SQL change was rolled back.
Profile PATCH never changes passwords; use the dedicated operation below. Profile
editing does not change the schema or image storage.

## Password change and revocation

`POST /api/v1/me/password` requires an active access-cookie session, access CSRF,
an exact allowed Origin and `application/json`. The only JSON fields are
`current_password` and `new_password`. The current password is 1–128 characters;
the new password follows registration's 8–128 character policy and cannot be
all whitespace. Passwords are never trimmed. Missing/null/wrong-type/unknown
fields and a wrong current password return 422. A wrong current password is a
field error, not a 401 session failure, and does not change login-attempt counters.
The user ID always comes from the authenticated session.

The service reads the current hash in a short SQL context, then verifies the
old password and generates the new Werkzeug scrypt hash outside a transaction.
The write locks the same users row as profile/admin writes and rechecks the
account, current role, auth_version and original hash snapshot. It changes
the hash and increments auth_version in one committed transaction. Concurrent
changes using the same old identity have one winner; stale identity or a
deleted account returns 401 and cannot overwrite the winner. No migration,
password reset, automatic login or new authentication token is introduced.

Confirmed success is an empty 204 with `Cache-Control: no-store` and removal
of all four auth/CSRF cookies. Every earlier access and refresh token is rejected
by the existing SQL-version checks, including tokens from other sessions. After
commit, current-SID deletion and the existing `session.revoked` WS event are best
effort. A Redis failure at this stage does not undo or obscure the confirmed SQL
change. Remaining old SID records expire at their existing deadlines; they do
not regain validity after Redis recovers. No session index, mass scan or extra
JWT blacklist is used. The current WebSocket can close through the event; other
sessions close through the existing periodic SQL/version revalidation (normally
within 30 seconds). No guaranteed offline event delivery is claimed.

Before authentication succeeds, unavailable Redis/SQL fails closed with 503.
A failed SQL transaction rolls back both hash and version and does not clear
cookies or publish success. A lost connection/response during commit can leave
the outcome unknown: no automatic write retry is made on a network/503 error;
check sign-in with the intended new password before a manual retry.

`/profile` includes a separate MUI/RHF/Zod form for current/new/confirmed new
password. Confirmation is client-only. Submitting disables repeated changes,
logout and profile editing; the passwords stay only in local form state and are
cleared after a server attempt. On confirmed 204, Auth Context and private query
cache are cleared, the protected page redirects to `/login`, and the login
page displays confirmation that a new sign-in is required. Field errors keep
the session active and show no successful-change notice. Passwords are never
stored in Context, localStorage or sessionStorage.

Use `useAuth().changePassword(current, next)` for this UI operation. The shared
ApiClient serializes it with login/refresh/logout cookie operations. It can
refresh and retry once only after an explicit `token_expired`/`unauthenticated`
401 before execution. Refresh runs outside the mutation queue to avoid a
self-deadlock. Changed-identity retries and stale responses are rejected; 422,
403, 503, network failures and malformed success responses are not replayed.

Run `npm --prefix frontend test`, `npm --prefix frontend run lint` and
`npm --prefix frontend run build` for the frontend checks.

## Profile images

The default application composes the profile-image service with B's Pillow
processing, session-bound `SqlAlchemyUserImages` / `ImageStorage`, the existing
`user_images` table, and the shared ranking invalidator. Images are stored in
MySQL as BLOBs and read independently of a browser's local preview or query cache.

The routes under `/api/v1` are:

| Method / path | Contract |
| --- | --- |
| `PUT /me/image` | Fisher/author only. Exactly one multipart `image` part, no extra fields. Confirmed commit returns `200` with `image_url: /api/v1/users/{id}/image`. |
| `DELETE /me/image` | Fisher/author only, empty body. Idempotent removal returns `200` with `image_url: null`. |
| `GET /users/{id}/image` | Authenticated owner/admin, or another authenticated user reading an active author's image. Returns validated binary content; missing owner/image is `404`, denied access is `403`. |

Mutations use the existing access-cookie/CSRF and exact Origin checks. Owner ID
is derived from the session. Unknown multipart fields, duplicate image parts,
unsupported advertised image types and empty uploads are rejected. Input is
bounded to 5 MiB, with the application's existing 6 MiB HTTP request ceiling.
Actual format validation, decoding, re-encoding, metadata removal, and enforcing
the 4096 × 4096 pixel limit use B's `process_image_as(content, ProfileImage)`;
MIME/filename checks do not substitute for decoding. A's validated-image DTO also
bounds the output type, size and dimensions.
Binary responses and errors use `Cache-Control: private, no-store` and
`X-Content-Type-Options: nosniff`.

`ProfileImageService` coordinates authorization and commit. Its narrow
`ProfileImages` consumption port is separate from B's shared `ImageStorage`.
The composition in `backend/bootstrap/identity.py` supplies:

- `prepare(bytes) -> ProfileImage`, using B's real media processing.
- `SqlAlchemyProfileImageUnitOfWork(sessions, images_factory)`.
  The factory receives the active SQLAlchemy session and constructs B's
  `SqlAlchemyUserImages(session, ProfileImage)`, adapting the shared
  storage to `read(user_id)`, `store(user_id, image)`, `delete(user_id) -> bool`.
  The adapter does not commit independently or start a separate transaction.
- B's existing `user_images` migration after `author_requests`, owner ID matching
  `users.id` (`BIGINT UNSIGNED`), PK/FK owner with `ON DELETE CASCADE` and the
  agreed BLOB/metadata columns. This integration adds no migration.
- The existing ranking invalidator, called after a successful author image change.

Image decoding happens before the short write transaction. The SQL identity,
role and `auth_version` are checked again with the user row locked before image
storage/removal in that same UoW. Author changes invalidate both ranking
generations only after commit; a delete of an already absent image does not
invalidate them. A failed commit must roll back B's image write too.

The profile includes image loading, selection/preview, upload, removal, manual
reload and failure states. A selected replacement can be changed or discarded
before saving; discarding it preserves the stored image. Unavailable reads disable
edits and never show "no image" as a substitute for an infrastructure failure. Image bytes use the
shared API client's binary reader with the same refresh flight, cancellation
and session checks as JSON. Multipart boundary headers are supplied by the
browser. A preview is explicitly unsaved; only the server's expected confirmation
can produce a success message. The confirmed stored image is read back from the
server, since B may transform its bytes. Preview object URLs are revoked; image
cache keys include user and session and pending mutations abort on unmount.

Integration checks in `tests/db/test_profile_images_mysql.py` exercise the default
application with real Pillow, MySQL, and Redis: PNG/JPEG/WebP content detection,
metadata removal, BLOB/metadata persistence, replacement and reading through a new
application instance, idempotent removal, invalid upload rejection, rollback after
a flushed replacement/deletion, owner deletion cascade, current identity/role
checks, and ranking invalidation after commit. Frontend tests cover selection,
discarding, confirmed save/removal, and reloading from a fresh query cache with
mocked HTTP responses. These are automated integration/component checks; the
shared browser demonstration and deployment acceptance remain separate KT1 tasks.

## Requesting author status

Authenticated fishers can submit an author request from their private profile.
Fishers and authors can read their own request history. Administrators review
requests and approve or reject them through the separate workflow below.
Requesters cannot change their own role.

The migration `author_requests` follows `user_identities` in the single Alembic
chain. Apply `python -m alembic -c db/alembic.ini upgrade head` in the existing
backend environment before using the feature. It adds `role_requests` with
unsigned IDs, a requester FK with `ON DELETE CASCADE`, a nullable decision-maker
FK with `ON DELETE SET NULL`, timestamps, status/reason checks, and the agreed
status/time and user/status indexes. The application creates only `pending`
records with no decision fields. The subsequent `location_ids_and_follows`
migration aligns the location/interaction user FKs in the same migration chain.

| Method / path under `/api/v1` | Access and response |
| --- | --- |
| `POST /me/author-requests` | Fisher only; access cookie/CSRF, exact Origin, JSON `{}` without query parameters. Returns `201 {request: ...}` only after commit. |
| `GET /me/author-requests?page=1&page_size=20` | Fisher/author only; own history. Defaults 1/20, page 1–1,000,000, page size 1–50. Returns `{items, page, page_size, total, has_pending}`. |

A request DTO contains string `id`, `status` (`pending`, `approved`, `rejected`),
nullable `rejection_reason`, UTC ISO `created_at` and nullable `decided_at`.
Neither endpoint accepts an owner, role, decision or status from the client.
Unknown/duplicate query parameters and nonempty submission payloads are rejected
with `422`. Missing auth is `401`, denied role/Origin/CSRF is `403`, unsupported
request content type is `415`, an existing pending request is `409`, and required
SQL/auth dependency failures are `503`. All responses have `Cache-Control: no-store`.

Creation locks the current user row in the write UoW and rechecks role and
`auth_version` against current SQL data. It checks for an existing pending request
under that lock and commits the new record before any side effects. Concurrent
submissions for the same fisher have at most one successful creation.
Administrative decisions lock the same user row before modifying a request.
After rejection a fisher can submit another request, preserving previous history.
Submission changes neither the user's role nor their password/session version.

After commit, A publishes the existing D event `role_request.created` with only
`request_id`. The existing admin WS client can display the notification and
invalidate `['admin', 'requests']`, which refreshes the active admin list.
Redis publish failure or no connected subscriber does not roll back SQL or turn
the committed request into a failed creation. Delivery is best effort, logged
when unconfirmed, and the UI confirms submission rather than notification delivery.
No email is sent on submission; the decision workflow uses D's email adapter
after its own transaction commits.

The profile displays status, dates, rejection reason and history pagination (10
items per page), with loading/empty/error states and manual status refresh.
`has_pending` applies to the entire history, including requests outside the visible
page. Query keys include the user and session. Only a fisher can see the submit
button; confirmed pending state, loading/errors and in-flight submission disable
it. A manual status check also reloads `/me` through the existing Auth Context;
permissions are never inferred from request history. Reason text is rendered as
plain React text. Submission uses the shared CSRF/refresh client and aborts when
the panel is unmounted. No network/503/unknown result is automatically replayed:
the user must check status before another attempt. A confirmed creation remains
confirmed even if the following history refresh fails.

## Reviewing author requests

Administrators open **Zahtevi za autora** in account navigation at
`/admin/author-requests`. The page defaults to pending requests and also shows
approved and rejected history, with a status filter and pagination (10 per page).
It shows the requester's name/email, submission time, status and decision
details. Personal address, birth date, password and session data are not included.

| Method / path under `/api/v1` | Contract |
| --- | --- |
| `GET /admin/author-requests?status=pending&page=1&page_size=20` | Admin only. Exact status `pending`, `approved` or `rejected`; pagination has the same bounds as private history. Returns `{items, page, page_size, total}`. |
| `POST /admin/author-requests/{id}/decision` | Admin only; access CSRF, exact Origin and JSON. Send `{decision: "approved"}` or `{decision: "rejected", reason: "..."}`. Returns `200 {request, email_queued}` after commit. |

Admin request items extend the private request DTO with `requester`
(`id`, `first_name`, `last_name`, `email`, current `role`) and nullable string
`decided_by`. A deleted administrator leaves a null decision-maker; the decision
and time remain. IDs are decimal unsigned 64-bit strings. Reason is trimmed,
required for rejection and limited to 1000 characters. Approval accepts only an
omitted or null reason. Unknown JSON/query fields, repeated query fields,
invalid status/decision/pagination and query parameters on a decision return
`422`. Missing request or invalid request ID returns `404`; a previously decided
request or requester who is no longer a fisher returns `409`. Existing
authentication, role, dependency and `no-store` rules also apply.

Decisions lock both the administrator and requester in ascending user ID order,
then the request. Fresh SQL identity/version/admin role, requester role and pending
state are checked under these locks, including previously loaded ORM instances.
Approval changes the request status and `users.role` to `author` in one SQL
transaction; rejection preserves `fisher`. Both persist decision-maker and UTC
time. Concurrent decisions produce one success and one conflict. A failed
commit rolls everything back and schedules no email.

Approval preserves `auth_version`: the existing session's next protected request,
refresh or `/me` reads the new SQL role. The user's manual profile status check
also reloads `/me`; returning focus uses the existing auth check. Historical
request status alone never grants permission. After approval, both ranking cache
generations are invalidated through the existing `AUTHOR_PROFILE` change. No new
WebSocket event is introduced: D's existing creation notification and reconnect
invalidate the `['admin', 'requests']` prefix, including this page's user/session
scoped query keys. Other administrators can also refresh explicitly or on focus;
a stale decision is rejected by the server.

D's `commit_and_enqueue_email` commits before enqueueing `role_decision` plus
the request ID on the existing `emails` queue. Its worker reads the committed
decision and current recipient from SQL and sends D's existing approved/rejected
template. `email_queued: true` confirms enqueueing, not delivery. Queue failure
after commit returns the saved decision with `email_queued: false` and logs the
failure; no automatic decision replay, SQL outbox or delivery guarantee is added.
The UI reports scheduling separately and preserves confirmed success if a
subsequent list refresh fails. Configure the existing SMTP settings and worker
for actual email delivery.

The decision dialog requires explicit confirmation and validates rejection
reason with React Hook Form/Zod. It uses the shared API/CSRF/refresh client,
prevents duplicate submissions, renders reasons as text and aborts on identity
change/unmount. A network/503/unknown response blocks further decisions until a
successful explicit list check. A conflict also requires a list check; it never
automatically resubmits. No new migration or dependency is needed beyond the
existing `author_requests` migration.

## Administrative user API

Administrators open **Korisnici** in account navigation at `/admin/users`.
This admin-only page uses the following existing endpoints to list users and
delete another account. A required login returns to this local route; other
roles cannot open it or query the user list.

| Method / path under `/api/v1` | Contract |
| --- | --- |
| `GET /admin/users?role=all&page=1&page_size=20` | Admin only. Role is `all`, `fisher`, `author` or `admin`. Returns `{items, page, page_size, total}`. |
| `DELETE /admin/users/{id}?mode=account_only` | Admin only; access CSRF, exact allowed Origin and empty body. Explicit mode must be `account_only` or `with_resources`. Returns `200 {id, mode}` after commit. |

List items contain only `id`, `first_name`, `last_name`, `email`, `role` and UTC
`created_at`. IDs are decimal unsigned 64-bit strings. Results are ordered by
`created_at DESC, id DESC`; page is 1–1,000,000 and page size is 1–50. Unknown or
repeated query fields, invalid pagination/role/mode, missing mode and deletion
bodies return `422`. Missing/invalid target IDs return `404`. Responses use
`Cache-Control: no-store`. Existing authentication and CSRF rules apply: an
invalid session is `401`, insufficient role or Origin/CSRF failure is `403`.

An administrator cannot delete their own account (`403`) or remove the last
administrator (`409` guard). Deletion locks the actor and target user rows in
ascending ID order, then rechecks the actor's existence, admin role and
`auth_version` from SQL. These locks also coordinate with profile and author-role
writes. Mutual administrator deletion leaves a surviving administrator; two
deletions of the same target have one committed outcome. Lock/deadlock conflicts
return `409`, database unavailability returns `503`. An uncertain response must
be followed by a list check rather than an automatic destructive retry.

- `account_only` deletes the account, profile image, own role-request history,
  ratings, favorites and follows. Authored locations, catches and comments remain
  with null owner IDs through existing `ON DELETE SET NULL` constraints; their
  images remain. Orphan locations display **Autor nije dostupan**, cannot be edited
  and can be deleted only by an administrator.
- `with_resources` also deletes the user's catches and comments and their
  authored locations. C's `delete_user_catches(session, user_id)` runs in the
  caller's transaction without its own commit/rollback. Existing FK cascades
  remove images, location joins and all dependent records on deleted locations,
  including other users' comments/catches there. Other users' content on retained
  locations and shared species/tag catalogs remain.

Both modes use one SQL unit of work; commit failure restores the account and
dependent data. Historical decisions on other users' role requests remain with
`decided_by = NULL` when the deleted user was their administrator. Only after a
successful commit does the existing ranking cache invalidate both ranking
generations with `RankingChange.USER_DELETED`. Cache failure is logged and does
not report the committed deletion as rolled back.

Existing SQL identity checks reject all deleted users' access tokens, refreshes
and new logins; open WebSockets close with `4401` at their next identity check.
No per-user Redis SID index, key scan or new WebSocket event is introduced.
Previously issued SID records keep their existing expiry but no longer grant
access because the SQL user no longer exists.

`tests/backend/unit/test_admin_users.py` covers service validation, guards,
transaction ordering and post-commit failures. The backend suite also includes
`tests/db/test_admin_users_mysql.py`, which exercises migrated MySQL FK/BLOB
behavior for both modes, rollback, pagination, authorization/CSRF/Origin, stale
ORM identities, actual row-lock contention and concurrent deletion, HTTP/refresh
session rejection, a real WebSocket closure and orphan-location permissions.
No new migration or dependency is required for this API.

The user-management screen shows names, email, role and registration date, with
10 users per page and an all/fisher/author/admin role filter. Changing the filter
returns to page one. Loading, empty and unavailable states are distinct; an
explicit refresh retries list reads. A horizontally scrollable table supports
narrow screens. The current administrator's row displays **Vaš nalog** and its
delete action is disabled. Server-side authorization and last-admin protection
remain authoritative.

The deletion dialog identifies the selected user and requires an explicit mode
and confirmation checkbox; no mode is preselected. Changing the mode clears the
checkbox. It describes retained anonymized content/images for `account_only`
and warns that `with_resources` also removes other users' dependent content on
the deleted author's locations. A deletion cannot be submitted twice while the
request is pending, and the dialog cannot close during that request.

Only a response confirming the exact user ID and selected mode produces a
success message. A failed subsequent list refresh does not undo that confirmed
success. Removing the last row on a later page returns to the preceding page;
if another administrator empties a page, navigation back remains available.
Successful deletion invalidates user lists, author requests, admin statistics,
author rankings and location queries.

A network error, `5xx`, malformed confirmation or `404`/`409` response blocks
further deletion until a successful **Proveri listu korisnika** action. A focus
refetch alone does not clear this block. The previous selection closes after
the explicit check: the administrator must select a user and confirm a mode
again. An uncertain result is never presented as a confirmed deletion and the
client does not automatically replay a destructive request. The shared client
retains its existing refresh retry for explicit pre-execution token expiry.

Query keys include the administrator ID and auth session key; identity changes
clear private state and unmounting aborts pending requests. Aborting the browser
request does not reverse a deletion already committed by the server. The UI
uses existing MUI, React Hook Form/Zod, TanStack Query and the CSRF/refresh client.
`AdminUsersPage.test.tsx`, `adminUsersApi.test.ts` and the actual App route tests
cover modes/confirmation, CSRF, pagination, role restrictions, uncertain outcomes,
duplicate submission, cache invalidation and cleanup across sessions.

## Administrator statistics and PDF reports

Sign in as an administrator and open **Statistika** (`/admin/statistics`).
The page reads `GET /api/v1/admin/statistics` and shows author and fisher
counts, their combined total (excluding administrators), locations, recorded
catches and the most common fish species. With no catches, the species field
shows **Nema podataka**. If loading fails, select **Pokušaj ponovo**.

### Generate and download a report

1. Select **Generiši PDF**. The browser sends an empty `POST /api/v1/admin/reports`
   with the session cookie, allowed Origin and access CSRF token. A
   `202 Accepted` response returns the job `id` and status `queued`. The worker
   checks the requester's administrator role again before generating the PDF.
2. While the status is `queued` or `started`, the page checks
   `GET /api/v1/admin/reports/{id}` every 3 seconds for up to 6 minutes
   30 seconds. The job can continue after automatic checks stop. Select
   **Proveri status** to check the same job again. The page disables duplicate
   submissions while the job is pending.
3. When the status is `finished`, select **Preuzmi PDF**. A successful
   `GET /api/v1/admin/reports/{id}/download` returns `200 OK` with an
   `application/pdf` attachment named `izvestaj-o-ribolovu.pdf`. The report
   includes up to five top authors, the catch total and the most common species.

Only the requesting administrator can check the job or download its PDF.
By default, jobs can wait in the queue for 5 minutes (`RQ_REPORTS_WAITING_TTL=300`).
Redis retains the PDF for 10 minutes from storage and the final job status
for 10 minutes from completion (`RQ_STATUS_TTL=600`). These timers start
separately. Save the downloaded file if you need a lasting copy.

### Troubleshooting reports

| Result | What to do |
| --- | --- |
| Download returns `409 Conflict` | Check the status. Only `finished` jobs can be downloaded. If still pending, wait and check again. |
| Status is `failed`, `canceled` or `stopped` | Select **Generiši PDF** to submit a new job. If failures persist, inspect the Engine worker logs. |
| Status or download returns `404 Not Found` | Confirm you are signed in as the requester. The API returns the same response for invalid IDs, missing or expired jobs and jobs owned by another administrator. The PDF can also expire before its status. Select **Generiši PDF** for a fresh report. |
| Submission returns `503 Service Unavailable` | Check Redis and the Engine dispatcher. Retry once the queue has capacity and the services are available. |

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

For automatic demo setup, follow [Demo dataset](#demo-dataset). With
`DEMO_SEED=false`, initialize or upgrade the database before starting
Engine. If Engine is already running, stop it before applying migrations.

```sh
docker compose up -d --wait db redis
docker compose stop engine
docker compose build engine
docker compose run --rm --no-deps --entrypoint python engine -m alembic -c db/alembic.ini upgrade head
docker compose run --rm --no-deps --entrypoint python engine -m db.seed
docker compose up -d --build --wait --remove-orphans
```

Open `http://127.0.0.1:8080` with the template settings. For subsequent starts
after initialization, run `docker compose up -d --wait`.

## Demo dataset

Use a dedicated database. Keep the administrator and SMTP settings in the
private `.env`. Replace any legacy per-account demo settings with these keys.
Fill in both passwords (8–128 characters) before starting Engine.

```dotenv
APP_ENV=development
DEMO_SEED=true
DEMO_EMAIL_INBOX=
AUTHOR_DEMO_PSWD=
FISHER_DEMO_PSWD=
```

Set `DEMO_EMAIL_INBOX` to a mailbox you control before using real SMTP.
In development, test or demo with seeding enabled, **all** outgoing mail
goes to that inbox, including messages for newly registered users. The
original recipient stays in the To header and the sender stays unchanged.
An empty inbox sends messages to their original recipients. Other environments
reject demo startup and never redirect mail.

From the repository root run `docker compose up -d --build --wait`. Engine
applies Alembic migrations and runs `python -m db.seed` before starting
Gunicorn and the dispatcher. Open `http://127.0.0.1:8080` with the default ports.

| Login | Scenario |
| --- | --- |
| `ADMIN_EMAIL` | Existing administrator credentials |
| `author1@demo.example.test` through `author5@demo.example.test` | Shared `AUTHOR_DEMO_PSWD`. Author 5 has an approved request. |
| `fisher1@demo.example.test` through `fisher10@demo.example.test` | Shared `FISHER_DEMO_PSWD`. Fishers 1 and 3 have pending requests, fisher 2 has a rejection and fisher 10 has no catches. |

The [dataset](../db/seed/demo/dataset.json) includes 20 locations, 25 catches,
80 comments with seven photos, 133 ratings, 96 favorites and 70 follows.
Klen is added to the demo species catalog. Check the Zemun location for ten
ratings and six catches. Jelena Nikolić leads the author ranking. The
[loader](../db/seed/demo/seed_demo.py) reads repository-relative assets from
the Engine image and stores photos in MySQL using the regular image pipeline.

Restarting reuses records and preserves existing ratings and decisions.
Changing a shared password and recreating Engine rotates that group's demo
passwords. Keep login addresses and creation times stable. If a login belongs
to another account, including an older fixture with a different creation time,
the transaction fails. Use a separate database for a fresh demo. No database
is reset. Disabling demo mode leaves existing rows in place and restores the
manual migration and seed workflow.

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

After the Data host is ready, demo deployments can run just the final
`up` command below with the [demo settings](#demo-dataset) on Engine.
With `DEMO_SEED=false`, run the full sequence from the repository root.

```sh
docker compose -f compose.app.yaml stop engine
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

All deployments require authenticated SMTP with STARTTLS or implicit TLS
(`SMTP_SECURITY=ssl`) to send email. The email integration tests use a local
TLS server and generate a temporary certificate with the OpenSSL CLI.
Both test images include OpenSSL. No external mailbox is needed for these tests.

## Validate the Compose configuration

From the repository root, validate the template without starting containers.

```sh
docker compose --env-file .env config --quiet
```

On each LAN computer, validate its private `.env` with the Compose file used on
that computer. For example, run `docker compose -f compose.app.yaml config --quiet`
on Engine. The quiet option avoids printing resolved credentials.
