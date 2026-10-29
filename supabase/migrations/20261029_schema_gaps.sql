-- AMDA: columns the backend writes that the database did not have (2026-10-29).
-- Found by recording every column written during the full backend test suite and checking each one against the
-- live project (read-only). Additive and idempotent; no data is changed. Run after the earlier 20261029 migrations.
--
-- Symptom fixed: sign-up / first login failed with
--   "Could not find the 'lifecycle_status' column of 'projects' in the schema cache" (PGRST204).

-- 1. Project lifecycle state and metadata (written when a project is created and as it moves through the lifecycle)
ALTER TABLE public.projects ADD COLUMN IF NOT EXISTS lifecycle_status TEXT NOT NULL DEFAULT 'CREATED';
ALTER TABLE public.projects ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 2. Monitoring windows are scoped to their project
ALTER TABLE public.monitoring_windows ADD COLUMN IF NOT EXISTS project_id UUID;
CREATE INDEX IF NOT EXISTS idx_monitoring_windows_project ON public.monitoring_windows(project_id);

-- 3. AMDA's own credential store (password hashes). It already exists in this project but was missing from
--    schema.sql; declared here for fresh installs and locked to the backend like every other table.
CREATE TABLE IF NOT EXISTS public.local_users (
    id UUID PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE public.local_users ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.local_users FROM anon, authenticated;
GRANT ALL ON TABLE public.local_users TO service_role;

-- Make the REST API see the new columns immediately
NOTIFY pgrst, 'reload schema';
