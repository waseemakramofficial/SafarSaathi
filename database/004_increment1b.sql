-- SafarSaathi increment 1b: ratings, emergency contacts, SOS events (proposal §7.1, §7.6).
-- Run after 001–002 (local) or 001–003 (Supabase). Safe to re-run.

BEGIN;

CREATE TABLE IF NOT EXISTS ratings (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ride_id     uuid NOT NULL REFERENCES rides(id) ON DELETE RESTRICT,
    rater_id    uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    ratee_id    uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    rater_role  varchar(10) NOT NULL CHECK (rater_role IN ('rider', 'driver')),
    stars       smallint NOT NULL CHECK (stars BETWEEN 1 AND 5),
    comment     varchar(300),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ux_ratings_ride_rater UNIQUE (ride_id, rater_id),
    CONSTRAINT ck_ratings_not_self CHECK (rater_id <> ratee_id)
);
CREATE INDEX IF NOT EXISTS ix_ratings_ratee ON ratings (ratee_id);

CREATE TABLE IF NOT EXISTS emergency_contacts (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name           varchar(100) NOT NULL CHECK (char_length(name) >= 2),
    mobile_number  varchar(15) NOT NULL CHECK (mobile_number ~ '^\+923[0-9]{9}$'),
    relationship   varchar(30),
    created_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ux_contacts_user_mobile UNIQUE (user_id, mobile_number)
);
CREATE INDEX IF NOT EXISTS ix_contacts_user ON emergency_contacts (user_id);

CREATE TABLE IF NOT EXISTS sos_events (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ride_id      uuid REFERENCES rides(id) ON DELETE RESTRICT,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    latitude     numeric(9,6) CHECK (latitude BETWEEN -90 AND 90),
    longitude    numeric(9,6) CHECK (longitude BETWEEN -180 AND 180),
    status       varchar(10) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RESOLVED')),
    note         varchar(500),
    created_at   timestamptz NOT NULL DEFAULT now(),
    resolved_by  uuid REFERENCES users(id) ON DELETE RESTRICT,
    resolved_at  timestamptz,
    CONSTRAINT ck_sos_resolution CHECK ((status = 'RESOLVED') = (resolved_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_sos_status ON sos_events (status, created_at);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['ratings', 'emergency_contacts', 'sos_events'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    END LOOP;
END $$;

DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ratings, emergency_contacts, sos_events FROM %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
