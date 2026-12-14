# SafarSaathi – Phase 1, Increments 1 + 1b (≈ 45% of the project)

FastAPI backend + Supabase PostgreSQL + Flutter (Android app and web admin dashboard).
Scope, decisions and design: `docs/01-PLAN.md`, `docs/02-DESIGN.md`, `docs/04-INCREMENT-1B.md`.
Test results: `docs/03-TEST-REPORT.md`.

**Increment 1:** register/login/refresh/logout, profile, apply-to-drive, CNIC / licence / vehicle /
registration uploads, admin review queue with approve/reject and automatic driver status, map
search with suggestions, road route and fare estimate.

**Increment 1b:** booking; driver online/offline, live location, nearest-driver dispatch with a
30-second offer, accept/decline, automatic move to the next driver, "no driver found"; trip states
(arrived → started → completed) and cancellation; ride history with receipts and timelines;
two-way ratings; SOS alerts with emergency numbers and contacts; change password; profile photo;
shared-ride fare split calculator; admin users (search, suspend), rides (with status history and
offers), fares, dispatch settings, analytics, SOS desk and audit log.

```
safarsaathi/
  database/   001_schema.sql · 002_seed.sql · 003_supabase_storage.sql · 004_increment1b.sql · tests/
  backend/    FastAPI app (app/), tests/, scripts/create_admin.py
  app/        Flutter project – lib/main.dart (Android), lib/main_admin.dart (web admin)
  postman/    SafarSaathi.postman_collection.json (66 requests with tests)
  docs/       plan, design, test report
```

---

## 1. Database (Supabase)

1. Create a Supabase project (region closest to Pakistan, e.g. Mumbai).
2. **SQL Editor** → run, in order: `database/001_schema.sql`, `database/002_seed.sql`,
   `database/003_supabase_storage.sql`, `database/004_increment1b.sql`.

**Local PostgreSQL (what the team uses now)** – apply the new migration once to the existing database:
```powershell
cd database
$env:PGCLIENTENCODING="UTF8"
psql -U postgres -d safarsaathi -v ON_ERROR_STOP=1 -f 004_increment1b.sql
```
It only adds tables (`ratings`, `emergency_contacts`, `sos_events`) and is safe to run twice.
3. **Project Settings → Database → Connection string (URI)** → copy it for `DATABASE_URL`
   (use the *Session pooler* string if your network has no IPv6).
4. **Project Settings → API** → copy the Project URL and the `service_role` key (server only, never in the app).

Optional local check against any empty PostgreSQL database:
`DB_URL=postgresql://... database/tests/run_schema_tests.sh` (schema + increment 1b assertions).

## 2. Backend (Python 3.12)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env  – then edit .env
python -m pytest                  # 230+ tests (unit + service + API)
python -m scripts.create_admin --name "Admin One" --mobile 03330000000
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- API docs: http://localhost:8000/docs · health: http://localhost:8000/api/v1/health
- `.env` minimum: `DATABASE_URL`, `JWT_SECRET` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
- Storage: `STORAGE_PROVIDER=local` keeps files in `backend/storage/` for development.
  Set `supabase` + `SUPABASE_URL` + `SUPABASE_SERVICE_KEY` to use the private bucket.
- Routes: `DIRECTIONS_PROVIDER=fallback` works with no Google key (straight line × 1.3, 30 km/h).
  For real routes set `google` + `GOOGLE_DIRECTIONS_API_KEY` (Directions API enabled, billing on,
  key restricted to the Directions API).

## 3. Flutter

The `app/` folder holds `lib/`, `test/` and `pubspec.yaml`. Generate the platform folders once:

```bash
cd app
flutter create --platforms=android,web --project-name safarsaathi .
flutter pub get
flutter test                       # core unit + widget tests
python tool/patch_android.py YOUR_ANDROID_MAPS_KEY --allow-http
```

`patch_android.py` adds the INTERNET/location permissions and the Maps SDK key to the
generated `AndroidManifest.xml`. `--allow-http` lets the app reach a local `http://` backend;
run the script again **without** it before building for the pilot (HTTPS only, NFR-SEC-01).
Create the Android key in Google Cloud with **Maps SDK for Android** enabled and restrict it to
the package name + SHA-1 of your signing certificate.

**Android app** (emulator reaches your PC at 10.0.2.2):
```bash
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
# physical phone on the same Wi-Fi: use your PC's LAN IP, e.g. http://192.168.1.20:8000/api/v1
```

**Admin dashboard** (the port must be listed in `ADMIN_ORIGIN` for CORS):
```bash
flutter run -d chrome --web-port 5050 -t lib/main_admin.dart
```

**Testing rider and driver on one laptop (Chrome):** run the mobile app twice on two ports.
Each port is a separate browser origin, so each keeps its own login:
```bash
flutter run -d chrome --web-port 5070 --dart-define=API_BASE_URL=http://localhost:8000/api/v1   # rider
flutter run -d chrome --web-port 5080 --dart-define=API_BASE_URL=http://localhost:8000/api/v1   # driver
```
Add both ports to `ADMIN_ORIGIN` in `backend/.env`, e.g.
`ADMIN_ORIGIN=http://localhost:5000,http://localhost:5050,http://localhost:5070,http://localhost:5080`,
then restart the backend. (Avoid 5060/5061 – Chrome blocks them.)

## 4. Demo script (about 10 minutes)

Setup: backend running; admin on :5050; rider app on :5070; driver app on :5080.

1. **Driver (5080):** create account → Profile → **Become a driver** → Documents: CNIC, licence,
   vehicle, registration.
2. **Admin:** Verifications → approve all three → driver becomes **VERIFIED**.
3. **Rider (5070):** create account → Documents → CNIC → admin approves it.
4. **Driver:** Profile → App mode **Driver** → Drive tab → **Go online**. If the browser has no
   GPS, tap the map near the rider's pickup to set the position (sent every 10 s).
5. **Rider:** Ride tab → search pickup and destination → blue road route + fare →
   **Confirm booking** → "Finding you a driver…".
6. **Driver:** the request card appears with a 30-second countdown → **Accept**.
   (Decline instead to show "no driver available", or let it time out.)
7. **Rider:** driver card with car, plate and rating; driver pin on the map. Show **SOS**.
8. **Driver:** **I have arrived** → **Start trip** → **Complete trip** → rate the rider.
9. **Rider:** receipt + rating dialog → **Trips** tab → open the trip → timeline.
10. **Admin:** Home (analytics, drivers online, open SOS) → Rides → the ride with its status
    history and offers → SOS → resolve → Fares (change base fare; only new bookings change) →
    Users (suspend/reactivate) → Audit log shows every action.
11. Profile extras: photo, emergency contacts, change password, **Shared ride fare split**.

## 5. Postman

Import `postman/SafarSaathi.postman_collection.json`. Set the `admin_password` variable, pick
image files in the multipart requests, run folders top to bottom. A collection pre-request
script refreshes the access token automatically. For the **Driver** folder, log in as a verified
driver and paste its access token into `driver_access_token`.

## 6. Notes

- Admin accounts exist only through `scripts/create_admin.py` (no public admin registration).
- Every table has row-level security on with no client policies; the apps never call Supabase.
- Live updates use polling (rider every 5 s, driver offers every 5 s, location every 10 s); offer
  expiry is processed when the next poll arrives (SDD §9.6).
- Tap-to-call is not included (no extra plugin); SOS shows the numbers with a copy button.
- Shared rides: only the fare-split preview is built; booking a shared ride is a later increment.
