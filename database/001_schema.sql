-- SafarSaathi Phase 1 – full database schema (SDD §15)
-- Target: Supabase PostgreSQL 15+ (also runs on vanilla PostgreSQL 15/16).
-- Apply once in the Supabase SQL editor (or psql), then run 002_seed.sql.
-- Conventions: UUID PKs (gen_random_uuid), timestamptz in UTC, money numeric(10,2) PKR.

BEGIN;

-- ---------------------------------------------------------------- enums (§15.1)
CREATE TYPE user_status     AS ENUM ('ACTIVE', 'SUSPENDED');
CREATE TYPE driver_status   AS ENUM ('NOT_SUBMITTED', 'PENDING', 'VERIFIED', 'REJECTED');
CREATE TYPE document_type   AS ENUM ('CNIC', 'DRIVING_LICENCE', 'VEHICLE_REGISTRATION');
CREATE TYPE document_status AS ENUM ('PENDING', 'APPROVED', 'REJECTED');
CREATE TYPE ride_status     AS ENUM ('REQUESTED', 'ACCEPTED', 'ARRIVED', 'STARTED',
                                     'COMPLETED', 'CANCELLED', 'NO_DRIVER_FOUND');
CREATE TYPE offer_status    AS ENUM ('PENDING', 'ACCEPTED', 'REJECTED', 'EXPIRED', 'CANCELLED');

-- ---------------------------------------------------------------- users (§15.2)
CREATE TABLE users (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name             varchar(100) NOT NULL CHECK (char_length(full_name) >= 2),
    mobile_number         varchar(15)  NOT NULL UNIQUE CHECK (mobile_number ~ '^\+923[0-9]{9}$'),
    email                 varchar(255),
    password_hash         text NOT NULL,
    profile_photo_path    text,
    status                user_status NOT NULL DEFAULT 'ACTIVE',
    failed_login_count    int NOT NULL DEFAULT 0 CHECK (failed_login_count >= 0),
    last_failed_login_at  timestamptz,
    locked_until          timestamptz,
    last_login_at         timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    updated_at            timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_users_email_lower ON users (lower(email)) WHERE email IS NOT NULL;

-- ---------------------------------------------------------------- roles (§15.3)
CREATE TABLE roles (
    id    smallint PRIMARY KEY,
    name  varchar(20) NOT NULL UNIQUE
);

CREATE TABLE user_roles (
    user_id      uuid     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id      smallint NOT NULL REFERENCES roles(id),
    assigned_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, role_id)
);
CREATE INDEX ix_user_roles_role ON user_roles (role_id);

-- ---------------------------------------------------------------- refresh tokens (§15.4)
CREATE TABLE refresh_tokens (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash   char(64) NOT NULL UNIQUE,
    issued_at    timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,
    revoked_at   timestamptz,
    replaced_by  uuid REFERENCES refresh_tokens(id),
    device_info  varchar(200),
    CONSTRAINT ck_refresh_expiry CHECK (expires_at > issued_at)
);
CREATE INDEX ix_refresh_tokens_user ON refresh_tokens (user_id);

-- ---------------------------------------------------------------- driver profiles (§15.5)
CREATE TABLE driver_profiles (
    user_id           uuid PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT,
    status            driver_status NOT NULL DEFAULT 'NOT_SUBMITTED',
    is_available      boolean NOT NULL DEFAULT false,
    last_latitude     numeric(9,6) CHECK (last_latitude BETWEEN -90 AND 90),
    last_longitude    numeric(9,6) CHECK (last_longitude BETWEEN -180 AND 180),
    last_location_at  timestamptz,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_available_only_verified CHECK (NOT is_available OR status = 'VERIFIED')
);
CREATE INDEX ix_driver_profiles_avail ON driver_profiles (is_available, status);

-- ---------------------------------------------------------------- vehicles (§15.6)
CREATE TABLE vehicles (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    driver_id            uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    registration_number  varchar(20) NOT NULL
                         CHECK (registration_number = upper(registration_number)
                                AND char_length(btrim(registration_number)) > 0),
    make                 varchar(50) NOT NULL,
    model                varchar(50) NOT NULL,
    color                varchar(30) NOT NULL,
    manufacture_year     smallint NOT NULL
                         CHECK (manufacture_year >= 1990
                                AND manufacture_year <= extract(year FROM now())::int + 1),
    is_active            boolean NOT NULL DEFAULT true,
    created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_vehicles_driver ON vehicles (driver_id);
CREATE UNIQUE INDEX ux_vehicles_one_active_per_driver ON vehicles (driver_id) WHERE is_active;
CREATE UNIQUE INDEX ux_vehicles_active_registration ON vehicles (registration_number) WHERE is_active;

-- ---------------------------------------------------------------- verification documents (§15.7)
CREATE TABLE verification_documents (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    vehicle_id        uuid REFERENCES vehicles(id) ON DELETE RESTRICT,
    document_type     document_type NOT NULL,
    document_number   varchar(30),
    expiry_date       date,
    front_file_path   text NOT NULL,
    back_file_path    text,
    status            document_status NOT NULL DEFAULT 'PENDING',
    rejection_reason  text,
    is_latest         boolean NOT NULL DEFAULT true,
    submitted_at      timestamptz NOT NULL DEFAULT now(),
    reviewed_by       uuid REFERENCES users(id) ON DELETE RESTRICT,
    reviewed_at       timestamptz,
    CONSTRAINT ck_doc_vehicle_for_registration
        CHECK ((document_type = 'VEHICLE_REGISTRATION') = (vehicle_id IS NOT NULL)),
    CONSTRAINT ck_doc_expiry_for_licence
        CHECK (document_type <> 'DRIVING_LICENCE' OR expiry_date IS NOT NULL),
    CONSTRAINT ck_doc_cnic_number
        CHECK (document_type <> 'CNIC' OR document_number ~ '^[0-9]{13}$'),
    CONSTRAINT ck_doc_number_for_identity
        CHECK (document_type = 'VEHICLE_REGISTRATION' OR document_number IS NOT NULL),
    CONSTRAINT ck_doc_rejection_reason
        CHECK (status <> 'REJECTED' OR rejection_reason IS NOT NULL),
    CONSTRAINT ck_doc_review_pair
        CHECK ((reviewed_by IS NULL) = (reviewed_at IS NULL))
);
CREATE INDEX ix_documents_user ON verification_documents (user_id);
CREATE INDEX ix_documents_queue ON verification_documents (status, submitted_at);
CREATE UNIQUE INDEX ux_documents_latest_identity
    ON verification_documents (user_id, document_type)
    WHERE is_latest AND document_type IN ('CNIC', 'DRIVING_LICENCE');
CREATE UNIQUE INDEX ux_documents_latest_registration
    ON verification_documents (vehicle_id)
    WHERE is_latest AND document_type = 'VEHICLE_REGISTRATION';
CREATE UNIQUE INDEX ux_documents_cnic_in_use
    ON verification_documents (document_number)
    WHERE document_type = 'CNIC' AND is_latest AND status IN ('PENDING', 'APPROVED');

-- ---------------------------------------------------------------- fare config (§15.8)
CREATE TABLE fare_config (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    base_fare        numeric(10,2) NOT NULL CHECK (base_fare >= 0),
    per_km_rate      numeric(10,2) NOT NULL CHECK (per_km_rate >= 0),
    per_minute_rate  numeric(10,2) NOT NULL CHECK (per_minute_rate >= 0),
    minimum_fare     numeric(10,2) CHECK (minimum_fare >= 0),
    currency         char(3) NOT NULL DEFAULT 'PKR',
    is_active        boolean NOT NULL DEFAULT false,
    created_by       uuid REFERENCES users(id) ON DELETE RESTRICT,
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_fare_config_one_active ON fare_config (is_active) WHERE is_active;

-- ---------------------------------------------------------------- rides (§15.9)
CREATE TABLE rides (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    rider_id               uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    driver_id              uuid REFERENCES users(id) ON DELETE RESTRICT,
    vehicle_id             uuid REFERENCES vehicles(id) ON DELETE RESTRICT,
    fare_config_id         bigint NOT NULL REFERENCES fare_config(id) ON DELETE RESTRICT,
    pickup_address         varchar(255),
    destination_address    varchar(255),
    pickup_latitude        numeric(9,6) NOT NULL CHECK (pickup_latitude BETWEEN -90 AND 90),
    pickup_longitude       numeric(9,6) NOT NULL CHECK (pickup_longitude BETWEEN -180 AND 180),
    destination_latitude   numeric(9,6) NOT NULL CHECK (destination_latitude BETWEEN -90 AND 90),
    destination_longitude  numeric(9,6) NOT NULL CHECK (destination_longitude BETWEEN -180 AND 180),
    route_polyline         text NOT NULL,
    distance_meters        int NOT NULL CHECK (distance_meters > 0),
    duration_seconds       int NOT NULL CHECK (duration_seconds > 0),
    fare_base              numeric(10,2) NOT NULL CHECK (fare_base >= 0),
    fare_distance_charge   numeric(10,2) NOT NULL CHECK (fare_distance_charge >= 0),
    fare_time_charge       numeric(10,2) NOT NULL CHECK (fare_time_charge >= 0),
    fare_total             numeric(10,2) NOT NULL CHECK (fare_total >= 0 AND fare_total = trunc(fare_total)),
    status                 ride_status NOT NULL DEFAULT 'REQUESTED',
    cancelled_by           uuid REFERENCES users(id) ON DELETE RESTRICT,
    cancellation_reason    varchar(200),
    requested_at           timestamptz NOT NULL DEFAULT now(),
    accepted_at            timestamptz,
    arrived_at             timestamptz,
    started_at             timestamptz,
    completed_at           timestamptz,
    cancelled_at           timestamptz,
    updated_at             timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_rides_driver_not_rider CHECK (driver_id IS NULL OR driver_id <> rider_id),
    CONSTRAINT ck_rides_assignment
        CHECK (status NOT IN ('ACCEPTED', 'ARRIVED', 'STARTED', 'COMPLETED')
               OR (driver_id IS NOT NULL AND vehicle_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_rides_rider_active ON rides (rider_id)
    WHERE status IN ('REQUESTED', 'ACCEPTED', 'ARRIVED', 'STARTED');
CREATE UNIQUE INDEX ux_rides_driver_active ON rides (driver_id)
    WHERE status IN ('ACCEPTED', 'ARRIVED', 'STARTED');
CREATE INDEX ix_rides_status_requested ON rides (status, requested_at);
CREATE INDEX ix_rides_rider_requested ON rides (rider_id, requested_at DESC);
CREATE INDEX ix_rides_driver_requested ON rides (driver_id, requested_at DESC);

-- ---------------------------------------------------------------- ride offers (§15.10)
CREATE TABLE ride_offers (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ride_id               uuid NOT NULL REFERENCES rides(id) ON DELETE RESTRICT,
    driver_id             uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    sequence_no           smallint NOT NULL CHECK (sequence_no >= 1),
    distance_to_pickup_m  int NOT NULL CHECK (distance_to_pickup_m >= 0),
    status                offer_status NOT NULL DEFAULT 'PENDING',
    offered_at            timestamptz NOT NULL DEFAULT now(),
    expires_at            timestamptz NOT NULL,
    responded_at          timestamptz,
    CONSTRAINT ck_offer_expiry CHECK (expires_at > offered_at),
    CONSTRAINT ux_offer_ride_driver UNIQUE (ride_id, driver_id),
    CONSTRAINT ux_offer_ride_sequence UNIQUE (ride_id, sequence_no)
);
CREATE UNIQUE INDEX ux_offers_one_pending_per_ride ON ride_offers (ride_id) WHERE status = 'PENDING';
CREATE UNIQUE INDEX ux_offers_one_pending_per_driver ON ride_offers (driver_id) WHERE status = 'PENDING';

-- ---------------------------------------------------------------- ride status history (§15.11)
CREATE TABLE ride_status_history (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ride_id      uuid NOT NULL REFERENCES rides(id) ON DELETE RESTRICT,
    from_status  ride_status,
    to_status    ride_status NOT NULL,
    changed_by   uuid REFERENCES users(id) ON DELETE RESTRICT,
    changed_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_ride_history_ride ON ride_status_history (ride_id, changed_at);

-- ---------------------------------------------------------------- audit + settings (§15.12)
CREATE TABLE admin_audit_logs (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    admin_id     uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action       varchar(50) NOT NULL,
    target_type  varchar(30),
    target_id    varchar(64),
    details      jsonb,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_admin ON admin_audit_logs (admin_id, created_at);

CREATE TABLE app_settings (
    key          varchar(50) PRIMARY KEY,
    value        text NOT NULL,
    description  varchar(200),
    updated_by   uuid REFERENCES users(id) ON DELETE RESTRICT,
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- row-level security (NFR-SEC-05, §14.2)
-- RLS on every table and NO policies for client roles: the public Supabase API
-- (anon / authenticated keys) can neither read nor write. The backend connects with
-- a privileged role that bypasses RLS.
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['users','roles','user_roles','refresh_tokens','driver_profiles',
                             'vehicles','verification_documents','fare_config','rides',
                             'ride_offers','ride_status_history','admin_audit_logs','app_settings']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    END LOOP;
END $$;

-- Belt and braces on Supabase: remove table privileges from the client roles.
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
