# SafarSaathi – Increment 1 Design

Implements the SDD (§14 architecture, §15 database, §17 API, §18 security, §19 errors) for
the scope in `01-PLAN.md`. Where this document is silent, the SDD applies.

## 1. Architecture

```
Flutter mobile (rider/driver)  ─┐                     ┌─ Supabase PostgreSQL (RLS on, no client policies)
                                ├─ HTTPS / JSON ─ FastAPI ─┤
Flutter web admin dashboard   ─┘   Bearer JWT         ├─ Supabase Storage (private bucket "documents")
                                                      └─ Google Directions API (server key)
Flutter mobile ── Google Maps SDK (restricted key, tiles only)
```

The apps never talk to Supabase. Only the backend holds the database URL, the Supabase
service key, the JWT secret and the Directions key.

## 2. Backend layout (`backend/app`)

| Package | Responsibility | Rule |
|---|---|---|
| `core/` | settings, errors + handlers, security (JWT, hashing, token hashing), request logging, dependencies | – |
| `domain/` | entities (dataclasses), enums, **pure** business rules: validators, fare, geo, polyline, driver status, image sniffing | no I/O, no framework imports |
| `schemas/` | Pydantic request/response models | – |
| `repositories/` | `base.py` = `UnitOfWork` + repository protocols; `sql/` = SQLAlchemy models and implementations | only layer that touches the DB |
| `services/` | AuthService, ProfileService, VerificationService, AdminService, EstimateService | never builds HTTP responses; raises `AppError` |
| `integrations/` | Directions providers (Google, fallback), storage providers (Supabase, local) | external I/O |
| `routers/` | thin HTTP layer under `/api/v1` | no business logic |

### 2.1 Unit of work

A request gets one `UnitOfWork` (one SQLAlchemy session) exposing repositories:
`users, tokens, drivers, documents, fares, settings, audit, rides`. Services call
`uow.commit()` at the end of every write; the dependency rolls back and closes in
`finally`. All UUID primary keys are generated in Python, so no flush is needed to know
ids. Tests use an in-memory `UnitOfWork` with the same interface
(`tests/support/memory.py`), which lets the full service flows run without a database.

### 2.2 Entities

Plain dataclasses whose field names equal the column names, so SQL repositories map rows
with one generic helper. Entities: `User`, `RefreshToken`, `DriverProfile`, `Vehicle`,
`VerificationDocument`, `FareConfig`, `AuditLog`.

## 3. Module design

### M1 Auth

- Register: validate (name, mobile, password, email) → normalise mobile to `+923XXXXXXXXX`
  → uniqueness (mobile, lower(email)) → bcrypt hash → user ACTIVE + role `rider`.
- Login: generic 401 for unknown mobile or wrong password; correct password on a
  SUSPENDED account → 403. Issues access JWT (`sub, roles, type=access, iat, exp`, 15 min)
  and an opaque refresh token (`secrets.token_urlsafe(48)`), storing only its SHA-256.
- Refresh: unknown → 401; already revoked → revoke **all** user tokens, 401 (theft);
  expired → 401; suspended → 403; otherwise rotate (new row, old `revoked_at` +
  `replaced_by`).
- Logout: revoke the presented refresh token if it belongs to the caller; always 204.
- Guard: `current_user` dependency decodes the JWT (401 `TOKEN_INVALID` / `TOKEN_EXPIRED`),
  loads the user (suspended → 403), and `require_roles(...)` returns 403 `FORBIDDEN`.
  Roles are read from the database on every request, never from the client.

### M2 Profile and roles

- `GET /users/me`: profile, roles, `cnic_status`, and `driver` block (status, availability,
  active vehicle) when the driver role is held. `photo_url` is null in this increment.
- `PATCH /users/me`: only `full_name` and `email` are accepted (extra fields are rejected by
  the schema, so roles/status can never be changed here).
- `POST /users/me/roles/driver`: rider only, admin never; 409 if already a driver; creates
  `driver_profiles` (status derived immediately).

### M3 Verification

Upload pipeline (all before anything is stored):
1. Field validation (CNIC 13 digits after stripping dashes; licence number ≤ 30; expiry
   after today; registration ≤ 20, upper-cased; year 1990..current+1).
2. File checks: size first (> 5 MB → 413), then magic bytes JPEG/PNG (→ 415). The
   extension and declared content type are ignored.
3. Business checks: role, resubmission rule, duplicate CNIC (409).
4. Store files at `{user_id}/{doc_type}/{random}.{ext}` in the private bucket.
5. Insert document (PENDING, `is_latest=true`), mark the previous one `is_latest=false`,
   recompute driver status, commit.

Driver status = `derive_driver_status(latest CNIC, latest licence, latest registration of
the active vehicle)` with precedence REJECTED > NOT_SUBMITTED > VERIFIED > PENDING.

Signed URLs: Supabase provider calls `POST /storage/v1/object/sign/...` (5 min). Local
provider issues a short-lived signed JWT served by `GET /api/v1/files/{token}`.

### M4 Admin verification

- Summary counters straight from the database (users, riders, drivers, verified drivers,
  pending latest documents, rides today in Asia/Karachi, rides by status).
- Queue: filter by status (default PENDING) and type, oldest first, paginated.
- Detail: document fields (full CNIC for admins), vehicle, user summary, signed URLs.
- Approve / reject: only from PENDING (else 409), reason 10–500 chars on reject (422),
  sets `reviewed_by/at`, recomputes driver status, writes `admin_audit_logs`, commits.

### M5 Fare estimate

`POST /rides/estimate` (rider role) → CNIC approved check (baseline FR-VER-10) →
coordinates valid → both points inside the service-area box → great-circle distance
≥ `min_trip_distance_m` → Directions provider (5 s timeout, one retry; failure → 503
`MAPS_UNAVAILABLE`) → fare:

```
distance_charge = round2(distance_m / 1000 × per_km_rate)
time_charge     = round2(duration_s / 60 × per_minute_rate)
total           = ceil(base + distance_charge + time_charge), then max(total, minimum_fare)
```

Providers: `google` (production) and `fallback` (straight line × 1.3, 30 km/h, straight
polyline) for development without a billing-enabled key. Selected by `DIRECTIONS_PROVIDER`.

## 4. API contract

Exactly as SDD §17 for the 19 endpoints. Envelopes:
`{"data": ..., "meta": {...}}` and `{"error": {"code", "message", "details": [{"field","message"}]}}`.
Error codes as SDD §19.2. Unknown routes → 404 `NOT_FOUND`; wrong method → 405.

## 5. Security

bcrypt; JWT HS256 with secret from env; refresh tokens hashed; CORS limited to
`ADMIN_ORIGIN`; `X-Content-Type-Options`, `Strict-Transport-Security`, `X-Frame-Options`
headers; RLS on every table with no client policies; private bucket; CNIC never logged and
absent from non-admin responses; request logs carry request id, user id, path, status,
latency.

## 6. Database

`database/001_schema.sql` implements SDD §15 in full (all 12 tables, so later increments
need no schema rework). `002_seed.sql` seeds roles, `fare_config`, `app_settings`.
`003_supabase_storage.sql` creates the private bucket on Supabase. The first admin is
created with `backend/scripts/create_admin.py`.

## 7. Flutter design (`app/`)

One project, two entry points:
- `lib/main.dart` – Android app (rider + driver mode).
- `lib/main_admin.dart` – Flutter Web admin dashboard.

```
lib/core/      config, api_client (Dio + token interceptor with single silent refresh),
               token_storage (secure storage on mobile, memory on web), session, errors, polyline
lib/shared/    reusable widgets (busy button, error banner, status chip)
lib/features/  auth, home (role-aware shell + mode switch), profile, verification, booking, driver
lib/admin/     login, home (counters), queue, review
```

State: Riverpod 2 (`ProviderScope`, `Provider`, `ChangeNotifierProvider`). The backend is
the authority; the client validates only for usability.

Screen flows:
- Booking: S-03 map (GPS pickup or pin) → set destination pin → Estimate → S-05 bottom sheet
  with route drawn, distance, duration, fare breakdown. "Confirm booking" is visible but
  disabled with "available in the next increment".
- Verification: S-11 lists CNIC / licence / vehicle registration with status chips and
  rejection reasons; forms with camera/gallery pickers; resubmit shown only when rejected.
- Admin: S-15 login (non-admins refused) → S-16 counters → S-17 queue (type filter) → review
  page with images beside fields, Approve, Reject with reason (confirmation dialogs).

## 8. Traceability of tests

See `03-TEST-REPORT.md` for each test file mapped to requirement and acceptance IDs.
