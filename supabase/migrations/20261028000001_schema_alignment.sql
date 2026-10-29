-- ==============================================================================
-- AMDA Migration 20261028000001: Application <-> schema alignment
-- ==============================================================================
-- Adds columns and the table the application already writes, which previously
-- caused Supabase writes to fail and be silently diverted to process memory.
-- Purely additive: no existing column, constraint or row is changed.

-- 1. local_users: local credential store used by /auth/signup and /auth/login
CREATE TABLE IF NOT EXISTS public.local_users (
    id UUID PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Password hashes are only reachable through the service role (no RLS policies granted)
ALTER TABLE public.local_users ENABLE ROW LEVEL SECURITY;

-- 2. data_profiles: dataset-level profile written by /datasets/upload
ALTER TABLE public.data_profiles ADD COLUMN IF NOT EXISTS dataset_id UUID REFERENCES public.datasets(id) ON DELETE CASCADE;
ALTER TABLE public.data_profiles ADD COLUMN IF NOT EXISTS summary_stats JSONB NOT NULL DEFAULT '{}'::jsonb;
CREATE INDEX IF NOT EXISTS idx_data_profiles_dataset ON public.data_profiles(dataset_id);

-- 3. model_versions: lineage and artifact fields written by training and RETRAIN
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS algorithm TEXT;
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS hyperparameters JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL;
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS preprocessor_path TEXT;
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS model_artifact_path TEXT;
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS preprocessor_artifact_hash TEXT;

-- 4. candidate_validations: fields written by the multi-metric evaluation gate
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS adaptation_execution_id UUID REFERENCES public.adaptation_executions(id) ON DELETE CASCADE;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS candidate_score DOUBLE PRECISION;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS incumbent_score DOUBLE PRECISION;
