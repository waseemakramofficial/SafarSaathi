-- SafarSaathi schema tests. Run against a fresh database AFTER 001_schema.sql and 002_seed.sql:
--   psql -v ON_ERROR_STOP=1 -d <db> -f database/tests/schema_test.sql
-- Every check raises an exception on failure, so psql stops with a non-zero exit code.
-- All test data is rolled back at the end.

BEGIN;

-- helper: assert that a statement fails with the expected SQLSTATE
CREATE OR REPLACE FUNCTION pg_temp.expect_error(stmt text, expected_state text, label text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    BEGIN
        EXECUTE stmt;
    EXCEPTION WHEN OTHERS THEN
        IF SQLSTATE <> expected_state THEN
            RAISE EXCEPTION 'FAIL [%]: expected SQLSTATE %, got % (%)', label, expected_state, SQLSTATE, SQLERRM;
        END IF;
        RAISE NOTICE 'PASS %', label;
        RETURN;
    END;
    RAISE EXCEPTION 'FAIL [%]: statement succeeded but should have failed', label;
END $$;

CREATE OR REPLACE FUNCTION pg_temp.expect_ok(stmt text, label text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    EXECUTE stmt;
    RAISE NOTICE 'PASS %', label;
END $$;

-- 1. all 13 tables exist and have RLS enabled (NFR-SEC-05)
DO $$
DECLARE n int; missing int;
BEGIN
    SELECT count(*) INTO n FROM pg_tables WHERE schemaname = 'public';
    IF n < 13 THEN RAISE EXCEPTION 'FAIL: expected at least 13 tables, found %', n; END IF;
    SELECT count(*) INTO missing FROM pg_tables WHERE schemaname = 'public' AND NOT rowsecurity;
    IF missing <> 0 THEN RAISE EXCEPTION 'FAIL: % tables without RLS', missing; END IF;
    IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public') THEN
        RAISE EXCEPTION 'FAIL: client policies exist';
    END IF;
    RAISE NOTICE 'PASS all tables present, RLS enabled on all, no policies';
END $$;

-- 2. seeds
DO $$
BEGIN
    IF (SELECT count(*) FROM roles) <> 3 THEN RAISE EXCEPTION 'FAIL: roles seed'; END IF;
    IF (SELECT count(*) FROM fare_config WHERE is_active) <> 1 THEN RAISE EXCEPTION 'FAIL: fare seed'; END IF;
    IF (SELECT count(*) FROM app_settings) <> 6 THEN RAISE EXCEPTION 'FAIL: settings seed'; END IF;
    IF (SELECT (value::jsonb ->> 'min_lat')::numeric FROM app_settings WHERE key = 'service_area') <> 33.45 THEN
        RAISE EXCEPTION 'FAIL: service_area JSON';
    END IF;
    RAISE NOTICE 'PASS seeds (roles, active fare, settings, service_area JSON)';
END $$;

-- 3. users
INSERT INTO users (id, full_name, mobile_number, email, password_hash)
VALUES ('00000000-0000-0000-0000-000000000001', 'Ayesha Khan', '+923001234567', 'Ayesha@Example.com', 'h'),
       ('00000000-0000-0000-0000-000000000002', 'Bilal Ahmed', '+923001234568', NULL, 'h'),
       ('00000000-0000-0000-0000-000000000003', 'Admin One',   '+923001234569', NULL, 'h');
SELECT pg_temp.expect_error($q$INSERT INTO users (full_name, mobile_number, password_hash) VALUES ('X Y', '03001234567', 'h')$q$, '23514', 'mobile must be +923 format');
SELECT pg_temp.expect_error($q$INSERT INTO users (full_name, mobile_number, password_hash) VALUES ('X Y', '+923001234567', 'h')$q$, '23505', 'mobile unique');
SELECT pg_temp.expect_error($q$INSERT INTO users (full_name, mobile_number, email, password_hash) VALUES ('X Y', '+923001234570', 'ayesha@example.COM', 'h')$q$, '23505', 'email unique case-insensitive');
SELECT pg_temp.expect_error($q$INSERT INTO users (full_name, mobile_number, password_hash) VALUES ('X', '+923001234571', 'h')$q$, '23514', 'full_name >= 2 chars');

INSERT INTO user_roles (user_id, role_id) VALUES
  ('00000000-0000-0000-0000-000000000001', 1),
  ('00000000-0000-0000-0000-000000000002', 1),
  ('00000000-0000-0000-0000-000000000002', 2),
  ('00000000-0000-0000-0000-000000000003', 3);
SELECT pg_temp.expect_error($q$INSERT INTO user_roles (user_id, role_id) VALUES ('00000000-0000-0000-0000-000000000001', 1)$q$, '23505', 'user_roles PK');

-- 4. refresh tokens
SELECT pg_temp.expect_ok($q$INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES ('00000000-0000-0000-0000-000000000001', repeat('a', 64), now() + interval '7 days')$q$, 'refresh token insert');
SELECT pg_temp.expect_error($q$INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES ('00000000-0000-0000-0000-000000000001', repeat('a', 64), now() + interval '7 days')$q$, '23505', 'token_hash unique');
SELECT pg_temp.expect_error($q$INSERT INTO refresh_tokens (user_id, token_hash, issued_at, expires_at) VALUES ('00000000-0000-0000-0000-000000000001', repeat('b', 64), now(), now() - interval '1 second')$q$, '23514', 'expires_at > issued_at');

-- 5. driver profiles
INSERT INTO driver_profiles (user_id) VALUES ('00000000-0000-0000-0000-000000000002');
SELECT pg_temp.expect_error($q$UPDATE driver_profiles SET is_available = true WHERE user_id = '00000000-0000-0000-0000-000000000002'$q$, '23514', 'only VERIFIED drivers can be available');
SELECT pg_temp.expect_error($q$UPDATE driver_profiles SET last_latitude = 91 WHERE user_id = '00000000-0000-0000-0000-000000000002'$q$, '23514', 'latitude range');

-- 6. vehicles
INSERT INTO vehicles (id, driver_id, registration_number, make, model, color, manufacture_year)
VALUES ('00000000-0000-0000-0000-0000000000a1', '00000000-0000-0000-0000-000000000002', 'ABC-123', 'Suzuki', 'Cultus', 'White', 2019);
SELECT pg_temp.expect_error($q$INSERT INTO vehicles (driver_id, registration_number, make, model, color, manufacture_year) VALUES ('00000000-0000-0000-0000-000000000002', 'XYZ-1', 'Toyota', 'Corolla', 'Black', 2018)$q$, '23505', 'one active vehicle per driver');
SELECT pg_temp.expect_error($q$INSERT INTO vehicles (driver_id, registration_number, make, model, color, manufacture_year) VALUES ('00000000-0000-0000-0000-000000000001', 'ABC-123', 'Toyota', 'Corolla', 'Black', 2018)$q$, '23505', 'active registration unique');
SELECT pg_temp.expect_error($q$INSERT INTO vehicles (driver_id, registration_number, make, model, color, manufacture_year) VALUES ('00000000-0000-0000-0000-000000000001', 'abc-999', 'Toyota', 'Corolla', 'Black', 2018)$q$, '23514', 'registration stored upper-case');
SELECT pg_temp.expect_error($q$INSERT INTO vehicles (driver_id, registration_number, make, model, color, manufacture_year) VALUES ('00000000-0000-0000-0000-000000000001', 'OLD-1', 'Toyota', 'Corolla', 'Black', 1989)$q$, '23514', 'year >= 1990');
SELECT pg_temp.expect_error(format($q$INSERT INTO vehicles (driver_id, registration_number, make, model, color, manufacture_year) VALUES ('00000000-0000-0000-0000-000000000001', 'NEW-1', 'Toyota', 'Corolla', 'Black', %s)$q$, extract(year FROM now())::int + 2), '23514', 'year <= current + 1');

-- 7. verification documents
INSERT INTO verification_documents (id, user_id, document_type, document_number, front_file_path, back_file_path)
VALUES ('00000000-0000-0000-0000-0000000000d1', '00000000-0000-0000-0000-000000000001', 'CNIC', '3740512345671', 'p/f.jpg', 'p/b.jpg');
SELECT pg_temp.expect_error($q$INSERT INTO verification_documents (user_id, document_type, document_number, front_file_path) VALUES ('00000000-0000-0000-0000-000000000002', 'CNIC', '3740512345671', 'p')$q$, '23505', 'duplicate CNIC (pending) across accounts');
SELECT pg_temp.expect_error($q$INSERT INTO verification_documents (user_id, document_type, document_number, front_file_path) VALUES ('00000000-0000-0000-0000-000000000001', 'CNIC', '3740599999999', 'p')$q$, '23505', 'one latest CNIC per user');
SELECT pg_temp.expect_error($q$INSERT INTO verification_documents (user_id, document_type, document_number, front_file_path) VALUES ('00000000-0000-0000-0000-000000000002', 'CNIC', '374051234567', 'p')$q$, '23514', 'CNIC 13 digits');
SELECT pg_temp.expect_error($q$INSERT INTO verification_documents (user_id, document_type, document_number, front_file_path) VALUES ('00000000-0000-0000-0000-000000000002', 'DRIVING_LICENCE', 'LIC-1', 'p')$q$, '23514', 'licence needs expiry');
SELECT pg_temp.expect_error($q$INSERT INTO verification_documents (user_id, document_type, front_file_path) VALUES ('00000000-0000-0000-0000-000000000002', 'VEHICLE_REGISTRATION', 'p')$q$, '23514', 'registration needs vehicle_id');
SELECT pg_temp.expect_error($q$UPDATE verification_documents SET status = 'REJECTED', reviewed_by = '00000000-0000-0000-0000-000000000003', reviewed_at = now() WHERE id = '00000000-0000-0000-0000-0000000000d1'$q$, '23514', 'rejection needs reason');
SELECT pg_temp.expect_error($q$UPDATE verification_documents SET status = 'APPROVED', reviewed_by = '00000000-0000-0000-0000-000000000003' WHERE id = '00000000-0000-0000-0000-0000000000d1'$q$, '23514', 'reviewed_by and reviewed_at together');

-- resubmission flow: reject, mark old not latest, insert new; same number allowed again
UPDATE verification_documents
   SET status = 'REJECTED', rejection_reason = 'Image is blurred',
       reviewed_by = '00000000-0000-0000-0000-000000000003', reviewed_at = now()
 WHERE id = '00000000-0000-0000-0000-0000000000d1';
UPDATE verification_documents SET is_latest = false WHERE id = '00000000-0000-0000-0000-0000000000d1';
SELECT pg_temp.expect_ok($q$INSERT INTO verification_documents (user_id, document_type, document_number, front_file_path) VALUES ('00000000-0000-0000-0000-000000000001', 'CNIC', '3740512345671', 'p2')$q$, 'resubmission after rejection keeps old row');
DO $$ BEGIN
    IF (SELECT count(*) FROM verification_documents WHERE user_id = '00000000-0000-0000-0000-000000000001') <> 2 THEN
        RAISE EXCEPTION 'FAIL: old submission not retained';
    END IF;
    RAISE NOTICE 'PASS old submission retained for audit';
END $$;

SELECT pg_temp.expect_ok($q$INSERT INTO verification_documents (user_id, vehicle_id, document_type, front_file_path) VALUES ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-0000000000a1', 'VEHICLE_REGISTRATION', 'p')$q$, 'registration document insert');
SELECT pg_temp.expect_error($q$INSERT INTO verification_documents (user_id, vehicle_id, document_type, front_file_path) VALUES ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-0000000000a1', 'VEHICLE_REGISTRATION', 'p')$q$, '23505', 'one latest registration per vehicle');

-- 8. fare config
SELECT pg_temp.expect_error($q$INSERT INTO fare_config (base_fare, per_km_rate, per_minute_rate, is_active) VALUES (1, 1, 1, true)$q$, '23505', 'only one active fare config');
SELECT pg_temp.expect_error($q$INSERT INTO fare_config (base_fare, per_km_rate, per_minute_rate) VALUES (-1, 1, 1)$q$, '23514', 'fare values >= 0');

-- 9. rides and offers (schema readiness for the next increment)
INSERT INTO rides (id, rider_id, fare_config_id, pickup_latitude, pickup_longitude, destination_latitude,
                   destination_longitude, route_polyline, distance_meters, duration_seconds,
                   fare_base, fare_distance_charge, fare_time_charge, fare_total)
SELECT '00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-000000000001', id,
       33.69, 73.06, 33.60, 73.06, 'abc', 8200, 1260, 100, 328, 105, 533
FROM fare_config WHERE is_active;

SELECT pg_temp.expect_error($q$INSERT INTO rides (rider_id, fare_config_id, pickup_latitude, pickup_longitude, destination_latitude, destination_longitude, route_polyline, distance_meters, duration_seconds, fare_base, fare_distance_charge, fare_time_charge, fare_total) SELECT '00000000-0000-0000-0000-000000000001', id, 33.69, 73.06, 33.60, 73.06, 'abc', 8200, 1260, 100, 328, 105, 533 FROM fare_config WHERE is_active$q$, '23505', 'one active ride per rider');
SELECT pg_temp.expect_error($q$UPDATE rides SET status = 'ACCEPTED' WHERE id = '00000000-0000-0000-0000-0000000000e1'$q$, '23514', 'ACCEPTED needs driver and vehicle');
SELECT pg_temp.expect_error($q$UPDATE rides SET driver_id = rider_id WHERE id = '00000000-0000-0000-0000-0000000000e1'$q$, '23514', 'driver cannot be the rider');
SELECT pg_temp.expect_error($q$UPDATE rides SET fare_total = 533.50 WHERE id = '00000000-0000-0000-0000-0000000000e1'$q$, '23514', 'fare_total whole PKR');
SELECT pg_temp.expect_error($q$UPDATE rides SET distance_meters = 0 WHERE id = '00000000-0000-0000-0000-0000000000e1'$q$, '23514', 'distance > 0');

INSERT INTO ride_offers (ride_id, driver_id, sequence_no, distance_to_pickup_m, expires_at)
VALUES ('00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-000000000002', 1, 1200, now() + interval '30 seconds');
SELECT pg_temp.expect_error($q$INSERT INTO ride_offers (ride_id, driver_id, sequence_no, distance_to_pickup_m, expires_at) VALUES ('00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-000000000003', 2, 900, now() + interval '30 seconds')$q$, '23505', 'one pending offer per ride');
SELECT pg_temp.expect_error($q$INSERT INTO ride_offers (ride_id, driver_id, sequence_no, distance_to_pickup_m, offered_at, expires_at) VALUES ('00000000-0000-0000-0000-0000000000e1', '00000000-0000-0000-0000-000000000003', 2, 900, now(), now())$q$, '23514', 'offer expires after offered');

INSERT INTO ride_status_history (ride_id, from_status, to_status) VALUES ('00000000-0000-0000-0000-0000000000e1', NULL, 'REQUESTED');

-- 10. referential integrity: users with rides/documents cannot be hard-deleted
SELECT pg_temp.expect_error($q$DELETE FROM users WHERE id = '00000000-0000-0000-0000-000000000001'$q$, '23503', 'no orphan rows: user delete restricted');

-- 11. audit log JSON
SELECT pg_temp.expect_ok($q$INSERT INTO admin_audit_logs (admin_id, action, target_type, target_id, details) VALUES ('00000000-0000-0000-0000-000000000003', 'DOCUMENT_APPROVED', 'verification_document', 'x', '{"document_type":"CNIC"}')$q$, 'audit log insert');

DO $$ BEGIN RAISE NOTICE 'ALL SCHEMA TESTS PASSED'; END $$;

ROLLBACK;
