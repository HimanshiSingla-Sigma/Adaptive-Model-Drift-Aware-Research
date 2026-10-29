-- AMDA: production hardening for a deployed Supabase project (2026-10-29).
-- Run AFTER 20261029_sync_with_backend.sql. Idempotent; it changes permissions only and deletes no data.
--
-- Model: only the AMDA backend talks to the database, using the secret (service_role) key, which bypasses
-- Row Level Security. The browser never connects to Supabase. So the public (anon / publishable) and
-- `authenticated` roles need no access at all, and access control stays in the API (project membership checks).
--
-- What this closes:
--   1. Tables had RLS disabled, so anyone with the publishable key could read every table through the REST API,
--      including profiles.password_hash.
--   2. atomic_swap_champion_rpc is SECURITY DEFINER and was executable by anyone, which allowed swapping a
--      project's champion without the approval / validation flow.

-- 1. Row Level Security on every AMDA table. No policies are created: anon and authenticated get no rows,
--    while service_role (the backend) is unaffected.
DO $$
DECLARE
  t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'profiles', 'local_users', 'projects', 'project_members', 'datasets', 'dataset_versions', 'data_profiles', 'models',
    'model_versions', 'monitoring_windows', 'drift_reports', 'feature_drift_scores', 'performance_reports',
    'reference_states', 'monitoring_runs', 'policy_decisions', 'adaptation_executions', 'candidate_validations',
    'policy_approvals', 'adaptation_audit_events', 'champion_promotions', 'workflow_runs', 'workflow_step_logs',
    'xai_explanations', 'research_experiments'
  ] LOOP
    IF to_regclass('public.' || t) IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
      EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon, authenticated', t);
      EXECUTE format('GRANT ALL ON TABLE public.%I TO service_role', t);
    ELSE
      RAISE NOTICE 'Skipped missing table public.% (run 20261029_sync_with_backend.sql first)', t;
    END IF;
  END LOOP;
END $$;

-- 2. The atomic champion swap may only be called by the backend.
DO $$
BEGIN
  IF to_regprocedure('public.atomic_swap_champion_rpc(uuid, uuid, uuid, text, text, uuid, text, jsonb, text)') IS NOT NULL THEN
    REVOKE EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(uuid, uuid, uuid, text, text, uuid, text, jsonb, text) FROM PUBLIC, anon, authenticated;
    GRANT EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(uuid, uuid, uuid, text, text, uuid, text, jsonb, text) TO service_role;
  ELSE
    RAISE NOTICE 'atomic_swap_champion_rpc not found (run 20261029_sync_with_backend.sql first)';
  END IF;
END $$;

-- 3. Tables, sequences and functions created later in schema public are not opened to the public roles by default.
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;

-- Check (optional): every row below should show rls_enabled = true.
SELECT c.relname AS table_name, c.relrowsecurity AS rls_enabled
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY 1;
