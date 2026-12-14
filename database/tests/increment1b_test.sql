-- Tests for 004_increment1b.sql (run after 001, 002, 004). Rolled back at the end.
BEGIN;
CREATE OR REPLACE FUNCTION pg_temp.expect_error(stmt text, expected_state text, label text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    BEGIN EXECUTE stmt;
    EXCEPTION WHEN OTHERS THEN
        IF SQLSTATE <> expected_state THEN
            RAISE EXCEPTION 'FAIL [%]: expected %, got % (%)', label, expected_state, SQLSTATE, SQLERRM;
        END IF;
        RAISE NOTICE 'PASS %', label; RETURN;
    END;
    RAISE EXCEPTION 'FAIL [%]: statement succeeded', label;
END $$;

DO $$ BEGIN
    IF (SELECT count(*) FROM pg_tables WHERE schemaname='public' AND NOT rowsecurity) <> 0 THEN
        RAISE EXCEPTION 'FAIL: table without RLS'; END IF;
    IF (SELECT count(*) FROM pg_tables WHERE schemaname='public') <> 16 THEN
        RAISE EXCEPTION 'FAIL: expected 16 tables'; END IF;
    RAISE NOTICE 'PASS 16 tables, RLS on all';
END $$;

INSERT INTO users (id, full_name, mobile_number, password_hash) VALUES
 ('00000000-0000-0000-0000-000000000001','Rider One','+923001111111','h'),
 ('00000000-0000-0000-0000-000000000002','Driver One','+923002222222','h');
INSERT INTO rides (id, rider_id, fare_config_id, pickup_latitude, pickup_longitude, destination_latitude,
                   destination_longitude, route_polyline, distance_meters, duration_seconds,
                   fare_base, fare_distance_charge, fare_time_charge, fare_total)
SELECT '00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-000000000001', id,
       33.69,73.06,33.60,73.06,'p',8200,1260,100,328,105,533 FROM fare_config WHERE is_active;

INSERT INTO ratings (ride_id, rater_id, ratee_id, rater_role, stars) VALUES
 ('00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000002','rider',5);
SELECT pg_temp.expect_error($q$INSERT INTO ratings (ride_id, rater_id, ratee_id, rater_role, stars) VALUES ('00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000002','rider',4)$q$, '23505', 'one rating per ride and rater');
SELECT pg_temp.expect_error($q$INSERT INTO ratings (ride_id, rater_id, ratee_id, rater_role, stars) VALUES ('00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000001','driver',6)$q$, '23514', 'stars 1-5');
SELECT pg_temp.expect_error($q$INSERT INTO ratings (ride_id, rater_id, ratee_id, rater_role, stars) VALUES ('00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000002','driver',3)$q$, '23514', 'no self rating');

INSERT INTO emergency_contacts (user_id, name, mobile_number) VALUES ('00000000-0000-0000-0000-000000000001','Mother','+923003333333');
SELECT pg_temp.expect_error($q$INSERT INTO emergency_contacts (user_id, name, mobile_number) VALUES ('00000000-0000-0000-0000-000000000001','Mum','+923003333333')$q$, '23505', 'contact mobile unique per user');
SELECT pg_temp.expect_error($q$INSERT INTO emergency_contacts (user_id, name, mobile_number) VALUES ('00000000-0000-0000-0000-000000000001','Dad','03003333334')$q$, '23514', 'contact mobile format');

INSERT INTO sos_events (id, ride_id, user_id, latitude, longitude) VALUES
 ('00000000-0000-0000-0000-0000000000f1','00000000-0000-0000-0000-0000000000e1','00000000-0000-0000-0000-000000000001',33.69,73.06);
SELECT pg_temp.expect_error($q$UPDATE sos_events SET status='RESOLVED' WHERE id='00000000-0000-0000-0000-0000000000f1'$q$, '23514', 'resolved needs resolved_at');
SELECT pg_temp.expect_error($q$INSERT INTO sos_events (user_id, status) VALUES ('00000000-0000-0000-0000-000000000001','LOST')$q$, '23514', 'sos status values');
DO $$ BEGIN RAISE NOTICE 'ALL INCREMENT 1B SCHEMA TESTS PASSED'; END $$;
ROLLBACK;
