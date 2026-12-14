# SafarSaathi – Increment 1 Test Report

Date: 14 December 2026. Scope: `01-PLAN.md`. This report separates what was **executed** from
what was **written but not executed** in the build environment.

## 1. Build environment limits

The build environment had Python 3.13 with pydantic, PyJWT and pytest, a PostgreSQL 16 server,
and Node 22. It had **no network for package installs**, so FastAPI, SQLAlchemy, psycopg,
httpx and the Flutter SDK were not available. Consequences:

| Layer | Status |
|---|---|
| Database schema | **Executed** on real PostgreSQL 16 |
| Domain rules + services (all business logic) | **Executed** with pytest, in-memory unit of work |
| bcrypt hashing | **Executed** on the team machine sandbox (Python 3.10, bcrypt 3.2) |
| FastAPI routes (`tests/api/test_api.py`) | Written; **not executed** (auto-skipped without FastAPI) |
| SQLAlchemy repositories | Written; **not executed** against a database; import-checked only |
| Flutter (`app/`) | Written; **not compiled**; static checks only |
| Postman collection | JSON validated; all 35 scripts parsed by Node; auto-refresh script simulated |

## 2. Results

### 2.1 Database – `database/tests/schema_test.sql` (PostgreSQL 16)

**37/37 assertions passed.** Schema and seed applied cleanly; seed re-run is idempotent.

Covered: 13 tables with RLS enabled and no policies (NFR-SEC-05); seeds; mobile format and
uniqueness; case-insensitive email uniqueness; refresh-token hash uniqueness and expiry check;
only VERIFIED drivers can be available; coordinate ranges; one active vehicle per driver;
unique active registration; upper-case registration; year 1990..current+1; duplicate CNIC
across accounts; one latest document per type; CNIC 13 digits; licence needs expiry;
registration needs vehicle; rejection needs reason; reviewer + time together; resubmission keeps
old row; one active fare config; one active ride per rider; ACCEPTED needs driver and vehicle;
driver ≠ rider; whole-PKR fare; one pending offer per ride; offer expiry after offer time;
users with rides/documents cannot be deleted (no orphans); JSONB audit insert.

### 2.2 Backend – pytest

```
178 passed, 1 skipped (tests/api – needs FastAPI)      0.6 s
```

| File | Tests | Requirements / acceptance criteria |
|---|---|---|
| `tests/unit/test_domain.py` | 128 | §19.1 validators; FR-AUTH-03 / AC-AUTH-02; FR-VER-01, 08 / AC-VER-01, 02; NFR-PRV-01; **T-06** fare table (11 hand-computed cases) / AC-BKG-02; **T-04** driver status, all 64 combinations / AC-VER-05; FR-BKG-03 service area; polyline; FR-VER-04 file signature and size; PKT day boundaries |
| `tests/unit/test_security_and_integrations.py` | 10 | FR-AUTH-05 token TTL; AC-AUTH-03 expired / tampered / wrong-type / `alg=none` tokens → 401; refresh-token hashing; signed file URLs expire (NFR-SEC-06); fallback route; Google client parsing, server key, **one retry then 503** (NFR-REL-02); local storage path traversal blocked |
| `tests/service/test_auth_profile.py` | 16 | **T-01**: AC-AUTH-01, 02, 04, 05; FR-AUTH-08 suspended (login, refresh, existing token); generic login errors; refresh reuse revokes all sessions; roles read from DB; AC-PRF-01; AC-ROL-01; FR-ROL-06 |
| `tests/service/test_verification_admin.py` | 15 | **T-03**: AC-VER-01, 02, 04, 05, 06; FR-VER-07 resubmission; storage failure → 503 with nothing saved; authorization matrix §18.2; full WF-02; AC-ADM-01 counters; AC-ADM-02 queue order, pagination, reason length, 409 on re-decision; AC-ADM-04 audit rows for approve/reject |
| `tests/service/test_estimate.py` | 9 | **T-05**: AC-BKG-01 outside area / too close; AC-BKG-02 breakdown; AC-BKG-04 Directions down → 503; FR-VER-10 baseline; minimum fare; active fare config |
| `tests/api/test_api.py` | 10 | Same flows over HTTP: envelopes, 400/404/422 mapping, AC-AUTH-03 auth matrix, multipart 413/415/422, CORS (NFR-SEC-09). **Not executed here.** |

**Mutation check:** 7 deliberate bugs injected (fare rounding, REJECTED precedence, token-reuse
revocation, duplicate-CNIC check, double-decision guard, service-area check, `is_latest`
handling). **7/7 were caught.** Code restored and re-verified.

**Coverage of business services (NFR-MNT-02, target ≥ 70%):** 98.2% of executable lines in
`app/domain` and `app/services` (746/760), measured with a line tracer because the `coverage`
package was unavailable.

**Import smoke test:** every module under `app/` and `scripts/` imported with FastAPI and
SQLAlchemy stubbed: 0 failures (catches wrong internal imports and module-level errors only).

### 2.3 Team machine (Python 3.10.12, bcrypt 3.2.0, PyJWT 2.3.0)

bcrypt `$2b$12$` hashes, verify true/false, malformed hash rejected, 128-character password;
register → login → authenticate → refresh through the real `AuthService`: **passed**.

### 2.4 Flutter

Static checks over 26 Dart files: all relative and package imports resolve; private classes
referenced are defined; bracket balance (one false positive from nested string interpolation,
checked by hand). `test/core_test.dart` (polyline, formatters, validators, error mapping) and
`test/widget_test.dart` (login validation, admin login variant, status chips, 48 dp touch target)
are written but **not run**. The Python `tool/patch_android.py` was run against a sample
`flutter create` manifest: valid XML, idempotent, key replaced, cleartext removed without the flag.

### 2.5 Postman

34 requests in 6 folders; valid v2.1 JSON; 35 scripts parsed by Node. The collection-level
pre-request refresh script was simulated: refreshes an expiring token, skips a fresh token and
auth endpoints.

## 3. To run on the team machine (closes the gaps above)

1. `cd backend && pip install -r requirements-dev.txt && python -m pytest` → expect **188 passed**
   (the 10 API tests now run).
2. `DB_URL=... database/tests/run_schema_tests.sh` on an empty database → 37 PASS lines.
3. Start the API against Supabase, run the Postman collection top to bottom (exercises the
   SQLAlchemy repositories against the real database).
4. `cd app && flutter create --platforms=android,web --project-name safarsaathi . && flutter analyze && flutter test`.
5. Manual: README demo script on an Android device + Chrome (T-13 partial).

Report any failure with the test name and requirement ID (SDD §21.3).

## 4. Known limitations of this increment

- Booking, assignment, ride states and history are not implemented (planned increment 2).
- Login lockout, rate limiting, change password and profile photo upload are deferred.
- The `fallback` route provider is for development only; the pilot needs `DIRECTIONS_PROVIDER=google`.
- Admin web keeps tokens in memory: reloading the page needs a new login (by design, §18.1).
- Performance targets (NFR-PERF-*) were not load-tested; Postman asserts the per-request targets.

## 5. Review pass – 14 December 2026 (second check)

Package installs were still blocked, so this pass was a line-by-line review of every file that
had not been executed, plus a re-run of the executed checks. All 19 endpoints and 9 screens
from the plan are present. Bugs found and fixed:

| # | Where | Bug | Fix |
|---|---|---|---|
| 1 | Document forms (CNIC, licence, registration) | Picking a photo did not rebuild the form, so "image is required" stayed visible after a failed submit | `setState` on image change |
| 2 | Admin dashboard | Counters and queue loaded once; after approvals the Home counters stayed stale | Selecting a tab reloads that page |
| 3 | Mobile app | Documents / Profile / Drive did not show admin decisions until a manual refresh | Opening Documents or Profile reloads status and profile |
| 4 | Mobile app and admin web | If the session ended while a form or review page was open, the login screen was hidden behind it | Pushed pages are closed when the session ends |
| 5 | Map screen | After an error such as "CNIC not approved", there was no way to retry without moving a pin | Retry always offered |
| 6 | Map screen | `setState` after an await without a mounted check | Guarded |
| 7 | Map screen | Pickup and destination shown as raw coordinates | Shown as "Pickup / Destination – Pin set" |

Backend review (SQLAlchemy repositories, dependencies, routers, error handlers): no defects
found. Entity fields match the mapped columns one-to-one; write ordering keeps the partial
unique indexes and the `replaced_by` foreign key satisfied; IntegrityError races return 409.

Re-run after fixes: backend 178 passed / 1 skipped; Dart static checks 0 problems (26 files).
The not-executed items in section 1 are unchanged.

## 6. First run on the team machine – 14 December 2026

Windows, Python 3.11, FastAPI 0.122, SQLAlchemy 2.0.45, bcrypt 5.0, PyJWT 2.15:
`python -m pytest` → **188 passed** (the 10 FastAPI route tests now executed).

Flutter (`flutter create --platforms=android,web` then `flutter analyze` / `flutter test`):
**0 errors**, 5 style hints (fixed afterwards: braces around two `if` statements, `const`
in a widget test); **10/10 Flutter tests passed**.

The PyJWT key-length warning in the HS384 tamper test was removed by using a 50-byte test key.

Still to verify: backend against Supabase (Postman collection) and the app on a device/Chrome.

## 7. Increment 1b – build and test results (14 December 2026)

Plan and design: `docs/04-INCREMENT-1B.md`. Everything below was run in the build workspace
unless marked **team machine**.

### 7.1 Database (PostgreSQL 16)
- `001` + `002` + `004` applied to an empty database, `004` applied **twice** (idempotent): OK.
- `tests/schema_test.sql`: 40 PASS + "ALL SCHEMA TESTS PASSED".
- `tests/increment1b_test.sql`: 9 PASS + "ALL INCREMENT 1B SCHEMA TESTS PASSED"
  (stars 1–5, one rating per rater per ride, no self-rating, contact mobile format, unique contact,
  SOS resolved ⇔ resolved_at, RLS on).

### 7.2 Backend – pytest
**217 passed, 1 skipped** (the API module needs FastAPI, not installable here).

New suites:
| File | Tests | Covers |
|---|---|---|
| `tests/service/test_rides.py` | 22 | booking, server-side fare, nearest driver + tie-break, 5 km radius, stale location, own ride never offered, decline → next driver, expiry → next driver, max offers → NO_DRIVER_FOUND, accept assigns driver + vehicle, accept/cancel race (exactly one wins), rollback when the guard fails, availability rules, expired licence, going offline/logout passes the offer on, full lifecycle + timeline, invalid transitions/actors (409/403/404), driver cancel reason, history filters, ratings, SOS |
| `tests/service/test_admin_ops_account.py` | 11 | user search/detail/suspend (tokens revoked, driver offline, no self-suspend, audit), suspend blocked during an active ride, admin rides + offers, fare change affects new bookings only (AC-BKG-05), settings allow-list, analytics, SOS resolve, change password, profile photo, emergency contacts, fare split |
| `tests/api/test_api.py` (+3) | 14 total | full ride over HTTP, decline/cancel/admin controls over HTTP, account endpoints over HTTP – **run on the team machine** |

Mutation check (business rules broken on purpose, service tests re-run): **10 / 12 caught**.
The two survivors are the two offer-expiry guards (the early check in `accept` and the guarded
`expires_at > now` update). Each one alone still rejects a late accept, so removing one is not
observable; both together are needed for race-safety on PostgreSQL.

SQL repositories (`app/repositories/sql/repos.py`) are not executable here (no SQLAlchemy);
they are covered when the **team machine** runs the API against the local database (§7.5).

### 7.3 Flutter
Not compiled here (no Flutter SDK; the download is blocked by the network policy). Written for
the team's Flutter 3.29.3 / Dart 3.7. New test file `test/ride_widgets_test.dart` (4 tests).
**Team machine:** `flutter analyze` and `flutter test` – see §7.5.

### 7.4 Postman
66 requests (was 34): new Driver and Account folders; Rides and Admin folders extended.

### 7.5 To run on the team machine
```powershell
cd database; $env:PGCLIENTENCODING="UTF8"; psql -U postgres -d safarsaathi -v ON_ERROR_STOP=1 -f 004_increment1b.sql
cd ..\backend; .venv\Scripts\activate; python -m pytest        # expect 231 passed
cd ..\app; flutter pub get; flutter analyze; flutter test        # expect 0 errors, 14 tests
```
Then follow the demo script in `README.md` §4 end to end (it exercises every SQL repository
method through the real database).

### 7.6 Known limitations of increment 1b
- Polling, not WebSockets (SDD §9.6). Offer expiry is processed on the next poll, so a driver
  who stops polling still blocks the ride until the rider's own poll (≤ 5 s) moves it on.
- SOS records the alert for the admin desk and shows 15 / 1122 and saved contacts; it does not
  send SMS or place calls (no paid SMS gateway, no extra plugin).
- Shared rides: fare-split preview only; booking shared rides is a later increment.
- Map tiles and routing use public OpenStreetMap / OSRM / Photon servers – fine for the
  FYP demo, not for production load.
