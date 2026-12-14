# SafarSaathi – Phase 1 Increment 1 (40%) Plan

Source of truth: *SafarSaathi – Spec-Driven Development (SDD) Document v1.0, 9 Dec 2026*.
Every item below traces to an SDD requirement ID.

## 1. Objective

Deliver a working, demonstrable 40% of Phase 1: the complete **trust and onboarding
half** of the system plus the **fare estimate**, on top of the **full database schema**.

Demo story (end to end):
register → log in → submit CNIC → apply for driver role → submit licence → register
vehicle → submit registration document → admin reviews and approves all three →
driver status becomes VERIFIED → rider picks pickup/destination on the map and sees
route, distance, duration and itemised fare.

## 2. Scope of this increment

### 2.1 Modules and requirements

| Module | In this increment | Requirements |
|---|---|---|
| M0 Foundation | All 12 tables, enums, constraints, indexes, RLS on every table, seeds; layered FastAPI skeleton; error/success envelopes; `/health`; CORS; security headers; request logging | NFR-SEC-05, NFR-MNT-01, NFR-DAT-01/02, NFR-OBS-01, NFR-SEC-09, §15, §17.1, §19 |
| M1 Auth | Register, login, refresh (rotation + reuse detection), logout; JWT + role guard; suspended accounts blocked | FR-AUTH-01..08, 13 |
| M2 Profile & roles | View/update own profile; apply for driver role; one app with rider/driver mode | FR-PRF-01, 02, 05; FR-ROL-01..03, 06 |
| M3 Verification | CNIC, licence, vehicle, registration document; private storage + signed URLs; file signature/size checks; duplicate CNIC; resubmission after rejection; status view | FR-VER-01..09, 11, 12; NFR-SEC-06; NFR-PRV-01 |
| M4 Admin verification | Dashboard counters, queue, review detail, approve, reject with reason, automatic driver status, audit rows for decisions | FR-ADM-01..07 (+ audit of approve/reject from FR-ADM-12) |
| M5 Fare estimate | Service-area + minimum-distance validation, Google Directions (with offline fallback provider), fare calculation, map with route and fare card | FR-BKG-01..08, 13; FR-VER-10 (baseline) |
| T Testing | Postman collection; pytest unit + service-flow tests; API tests; SQL schema tests | §21, NFR-MNT-02 |

### 2.2 Endpoints (19 of 38)

1–4 auth · 6, 7, 9 profile/roles · 10–14 verification · 20 estimate · 29–33 admin
verification · 38 health. Plus an internal `GET /files/{token}` used only by the local
storage provider to serve signed URLs in development.

### 2.3 Screens (9 of 20)

S-01 Login · S-02 Register · S-03 Rider home (map) · S-05 Fare estimate ·
S-10 Profile · S-11 Verification centre · S-15 Admin login · S-16 Admin home ·
S-17 Verification queue and review.

### 2.4 Deferred to the next increments (the other 60%)

Driver availability, location, nearest-driver assignment, offers and expiry
(FR-DRV-*); booking creation, cancellation and the ride state machine (FR-BKG-09..12,
FR-RST-*); ride history (FR-HST-*); admin users, rides, fare editing, suspension,
full audit (FR-ADM-08..13); change password, login lockout, rate limiting, profile photo
upload (FR-AUTH-09/10, FR-PRF-03, NFR-SEC-07). The schema for all of these is already
in place.

## 3. Decisions on TBD items needed for this increment

| TBD | Decision for increment 1 | Can be revisited |
|---|---|---|
| TBD-03 hashing | bcrypt (cost 12) | Yes, hasher is swappable |
| TBD-06 CNIC before booking | Enforced on fare estimate (`REQUIRE_CNIC_FOR_BOOKING=true`) | Config flag |
| TBD-08 storage | Supabase Storage, private bucket `documents`; local-disk provider for development | Config flag |
| TBD-09 licence back image | Optional | – |
| TBD-10 fare rates | Seed: base 100, per-km 40, per-minute 5, minimum fare NULL (placeholders) | Admin fare page (later) |
| TBD-11 service area | Bounding box lat 33.45–33.80, lng 72.80–73.30 in `app_settings` | Edit the setting |
| TBD-12 minimum trip | 100 m | `app_settings` |
| TBD-13 address search | Not used; pin + GPS only | – |
| TBD-21 Flutter state | Riverpod 2 | – |
| TBD-24 migrations | Plain SQL files applied in the Supabase SQL editor | – |
| Driver-status precedence | Any latest REJECTED → REJECTED; else fewer than 3 submitted → NOT_SUBMITTED; else all APPROVED → VERIFIED; else PENDING (FR-ADM-07 + §9.3) | – |
| Resubmission | Allowed only when the latest submission of that type is REJECTED (FR-VER-07); otherwise 409 | – |

## 4. Work breakdown and order

1. Database schema + seeds + SQL tests (M0).
2. Backend core: config, errors, security, envelopes, logging (M0).
3. Domain logic (pure, unit-tested): validators, fare, geo, polyline, driver status, image sniffing.
4. Repositories (SQLAlchemy) + services + routers: M1 → M2 → M3 → M4 → M5.
5. Tests: unit, service flows (in-memory unit of work), API tests (FastAPI TestClient).
6. Flutter: core (API client, token storage, session) → auth → profile → verification → map/estimate → admin web.
7. Postman collection, README, test report.

## 5. Files

```
safarsaathi/
  docs/           01-PLAN.md, 02-DESIGN.md, 03-TEST-REPORT.md
  database/       001_schema.sql, 002_seed.sql, 003_supabase_storage.sql, tests/
  backend/        app/ (core, domain, schemas, repositories, services, integrations, routers), tests/, scripts/
  app/            Flutter project (lib/main.dart mobile, lib/main_admin.dart admin web)
  postman/        collection + environment
  README.md       setup and run guide
```

## 6. Testing plan

| Level | What | Where it runs |
|---|---|---|
| SQL | Every table created, RLS on all tables, constraints and partial unique indexes behave, seeds present | PostgreSQL 16 (verified in build) |
| Unit | Validators, phone normalisation, CNIC, fare (T-06 table of 10+ cases), driver-status derivation (T-04 all combinations), geo/service area, polyline, image sniffing, JWT | pytest (verified in build) |
| Service flow | WF-01, WF-02, WF-05 (verification part), estimate, all error paths, using an in-memory unit of work | pytest (verified in build) |
| API | Same flows through FastAPI routes, envelopes, status codes, auth matrix | pytest + FastAPI TestClient (run locally) |
| Manual | Postman collection; Flutter screens on Android + Chrome | Team, locally |

## 7. Exit criteria for this increment

- All Must requirements listed in 2.1 have at least one passing test.
- Schema applies cleanly to a fresh PostgreSQL/Supabase project.
- Demo story in section 1 runs end to end on a device against a deployed or local backend.
