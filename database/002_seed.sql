-- SafarSaathi seed data (SDD §9.0, §15.3, §15.8, §15.12, §22.3 step 2)
-- Run after 001_schema.sql. Safe to re-run.
-- The first admin account is created with backend/scripts/create_admin.py (needs bcrypt).

BEGIN;

INSERT INTO roles (id, name) VALUES (1, 'rider'), (2, 'driver'), (3, 'admin')
ON CONFLICT (id) DO NOTHING;

-- Placeholder fare values (TBD-10). Replace before the pilot.
INSERT INTO fare_config (base_fare, per_km_rate, per_minute_rate, minimum_fare, currency, is_active)
SELECT 100.00, 40.00, 5.00, NULL, 'PKR', true
WHERE NOT EXISTS (SELECT 1 FROM fare_config WHERE is_active);

INSERT INTO app_settings (key, value, description) VALUES
  ('driver_search_radius_m',   '5000', 'Straight-line radius for nearest-driver search'),
  ('offer_timeout_seconds',    '30',   'Ride offer lifetime'),
  ('max_offers_per_ride',      '5',    'Offers before NO_DRIVER_FOUND'),
  ('location_max_age_seconds', '60',   'Older driver locations are not assignable'),
  ('min_trip_distance_m',      '100',  'Minimum straight-line pickup-destination distance (TBD-12)'),
  ('service_area',
   '{"type":"bbox","min_lat":33.45,"max_lat":33.80,"min_lng":72.80,"max_lng":73.30}',
   'Islamabad + Rawalpindi bounding box (TBD-11)')
ON CONFLICT (key) DO NOTHING;

COMMIT;
