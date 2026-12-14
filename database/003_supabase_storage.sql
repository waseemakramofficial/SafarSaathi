-- Supabase only: private bucket for identity and vehicle documents (FR-VER-05, NFR-SEC-06).
-- Run in the Supabase SQL editor after 001 and 002. Not needed for local development
-- with STORAGE_PROVIDER=local.
-- No storage policies are created, so only the backend's service key can read or write;
-- clients get time-limited signed URLs issued by the backend.

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('documents', 'documents', false, 5242880, ARRAY['image/jpeg', 'image/png'])
ON CONFLICT (id) DO UPDATE
SET public = false,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;
