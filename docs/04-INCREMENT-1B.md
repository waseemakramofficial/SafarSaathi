# SafarSaathi – Increment 1b: Plan and Design

Goal: raise completion to 40–45% of the project proposal (about 80% of SDD Phase 1) by
finishing individual ride booking (proposal Increment 2), the cheap parts of the admin
portal, and small account/safety features. The ride-sharing engine, payments, OTP, OCR
and push notifications stay out of scope (later increments).

## 1. Scope

| # | Feature | Requirements | Endpoints |
|---|---|---|---|
| 1 | Confirm booking | FR-BKG-09..13, AC-BKG-05/06 | `POST /rides` |
| 2 | Driver availability + location | FR-DRV-01..03, 12, AC-DRV-01 | `PUT /driver/availability`, `PUT /driver/location` |
| 3 | Nearest-driver dispatch, offers | FR-DRV-04..11, 13, AC-DRV-02..06 | `GET /driver/offers/current`, `POST /driver/offers/{id}/accept`, `/reject` |
| 4 | Ride status flow + cancel | FR-RST-01..09, AC-RST-01 | `GET /rides/active`, `GET /rides/{id}`, `POST /rides/{id}/cancel`, `/arrived`, `/start`, `/complete` |
| 5 | History + receipt | FR-HST-01..06 | `GET /rides/history`, `GET /rides/{id}` |
| 6 | Admin users + suspend | FR-ADM-08, 09 | `GET /admin/users`, `GET /admin/users/{id}`, `PATCH /admin/users/{id}/status` |
| 7 | Admin fares + settings | FR-ADM-11, 13 | `GET/PUT /admin/fare-config`, `GET/PUT /admin/settings` |
| 8 | Admin rides | FR-ADM-10 | `GET /admin/rides`, `GET /admin/rides/{id}` |
| 9 | Admin audit + analytics | FR-ADM-12, proposal 7.7 | `GET /admin/audit-logs`, `GET /admin/analytics` |
| 10 | Change password | FR-AUTH-10 | `POST /auth/change-password` |
| 11 | Profile photo | FR-PRF-03, AC-PRF-02 | `PUT /users/me/photo` |
| 12 | Emergency contacts | proposal 7.1 / 7.6 | `GET/POST /users/me/emergency-contacts`, `DELETE …/{id}` |
| 13 | Ratings | proposal 7.6 | `POST /rides/{id}/rating` |
| 14 | SOS | proposal 7.6 | `POST /rides/{id}/sos`, `GET /admin/sos`, `POST /admin/sos/{id}/resolve` |
| 15 | Fare-split preview | proposal 7.4 | `POST /fares/split-preview` |

## 2. Database (migration `004_increment1b.sql`)

The ride tables already exist from `001_schema.sql`. New tables, all with RLS on:

- `ratings` (ride_id, rater_id, ratee_id, rater_role, stars 1–5, comment ≤ 300; unique per ride + rater)
- `emergency_contacts` (user_id, name, mobile_number `+923…`, relationship; max 3 per user in the service)
- `sos_events` (ride_id, user_id, latitude, longitude, status OPEN/RESOLVED, resolved_by, resolved_at, note)

## 3. Ride state machine (FR-RST-02/03)

| From | To | Actor |
|---|---|---|
| REQUESTED | ACCEPTED | driver (via accepting the offer) |
| REQUESTED | NO_DRIVER_FOUND | system |
| REQUESTED, ACCEPTED, ARRIVED | CANCELLED | rider, or the assigned driver (not REQUESTED) |
| ACCEPTED | ARRIVED | assigned driver |
| ARRIVED | STARTED | assigned driver |
| STARTED | COMPLETED | assigned driver |

Anything else → 409, unassigned driver → 403, non-participant → 404. Every change writes
`ride_status_history` (from, to, actor, UTC time). Terminal: COMPLETED, CANCELLED,
NO_DRIVER_FOUND.

## 4. Dispatch (FR-DRV-04..10, §9.6)

Assignable driver: available, VERIFIED, no active ride, no pending offer, location ≤ 60 s
old, not the rider, not already offered this ride. Nearest by straight-line distance within
5 km, ties by lowest id. Offer lifetime 30 s; after 5 offers or no candidate → NO_DRIVER_FOUND.
All values come from `app_settings`.

No background worker in Phase 1: expiry is processed **lazily** whenever the rider polls the
ride or a driver polls offers (SDD §9.6 allows this). Each expiry or rejection is a guarded
update (`… WHERE status = 'PENDING'`), so only one poller dispatches the next offer.

Acceptance is a single guarded update on the ride (`WHERE status = 'REQUESTED'`) plus the
offer (`WHERE status = 'PENDING' AND expires_at > now`); the partial unique index
`ux_rides_driver_active` backs it up. A losing request gets 409 (AC-DRV-05).

## 5. Fare split (proposal §7.4)

Route of length L with passengers boarding at distance `p_i` and leaving at `d_i`:

1. Cut the route at every pickup and drop-off; each segment costs
   `km × per_km + minutes × per_minute` (minutes in proportion to distance).
2. Each segment's cost is shared equally by passengers on board during it.
3. The base fare is shared equally.
4. A sharing discount (default 10%) is applied; no share may exceed that passenger's
   individual fare for the same distance. Shares are rounded up to whole PKR.

`POST /fares/split-preview` returns each passenger's distance, individual fare, shared fare
and saving, using the active fare configuration.

## 6. Apps

Mobile (polling every 5 s, FR-DRV-13 / FR-RST-06):

- Rider: Confirm booking → **trip screen** (status banner, driver and vehicle card, rating,
  live driver pin, cancel, SOS, on completion: receipt and rate the driver). The Ride tab
  resumes an active ride on start.
- Driver: **Go online** toggle (sends GPS every 10 s; in debug builds the driver can also
  tap the map to set a test location), offer card with a 30-second countdown, accept or
  decline, **trip screen** with Arrived → Start → Complete, cancel, SOS, rate the rider.
- New **Trips** tab: history (rider or driver mode) and receipt with status timeline.
- Profile: photo, rating, change password, emergency contacts, fare-split calculator.

Admin web: Home (counters + analytics), Verifications, **Users**, **Rides**, **SOS**,
**Fares & settings**, **Audit log**.

## 7. Testing

Service-level tests with the in-memory unit of work for every acceptance criterion listed
above (AC-DRV-01..06, AC-RST-01, AC-BKG-05/06, history, admin, ratings, SOS, split),
FastAPI route tests run on the team machine, schema tests for migration 004 on
PostgreSQL 16, and a mutation check on the dispatch and state-machine rules.

## 8. Deviations from the SDD (to record)

- Offer expiry is processed on poll, not by a background task (allowed by SDD §9.6).
- Maps, routing and place search use OpenStreetMap services (SDD names Google; swap by config).
- Ratings, emergency contacts, SOS and fare-split preview come from the proposal, not the SDD.
