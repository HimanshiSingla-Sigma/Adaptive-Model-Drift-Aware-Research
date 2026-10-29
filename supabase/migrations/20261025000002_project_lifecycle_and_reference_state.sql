-- ==============================================================================
-- AMDA MIGRATION: 20261025000002_project_lifecycle_and_reference_state.sql
-- Additive Schema Migration for Project Lifecycle State and Reference Baseline
-- ==============================================================================
-- Status: PREPARED MIGRATION (Pending deployment by database administrator).
-- All modifications are strictly additive and non-destructive.

-- 1. Add lifecycle_status and metadata columns to projects table
ALTER TABLE public.projects ADD COLUMN IF NOT EXISTS lifecycle_status TEXT NOT NULL DEFAULT 'CREATED';
ALTER TABLE public.projects ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;
CREATE INDEX IF NOT EXISTS idx_projects_lifecycle_status ON public.projects(lifecycle_status);

-- 2. Ensure monitoring_windows supports direct project linkage
ALTER TABLE public.monitoring_windows ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS idx_monitoring_windows_project ON public.monitoring_windows(project_id);

-- 3. Additive Reference State Contract Table
CREATE TABLE IF NOT EXISTS public.reference_states (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    model_id UUID REFERENCES public.models(id) ON DELETE SET NULL,
    dataset_id UUID REFERENCES public.datasets(id) ON DELETE SET NULL,
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    target_column TEXT NOT NULL,
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    feature_schema JSONB NOT NULL DEFAULT '{}'::jsonb,
    summary_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    preprocessor_path TEXT,
    model_artifact_path TEXT,
    sample_count INTEGER NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Ensure model_id column is present if table was created in an earlier pass
ALTER TABLE public.reference_states ADD COLUMN IF NOT EXISTS model_id UUID REFERENCES public.models(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_reference_states_project ON public.reference_states(project_id);
CREATE INDEX IF NOT EXISTS idx_reference_states_model ON public.reference_states(model_id);
CREATE INDEX IF NOT EXISTS idx_reference_states_model_version ON public.reference_states(model_version_id);

-- 4. Enable Row Level Security (RLS) on reference_states
ALTER TABLE public.reference_states ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    DROP POLICY IF EXISTS "reference_states_tenant_isolation" ON public.reference_states;
    CREATE POLICY "reference_states_tenant_isolation" ON public.reference_states
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.projects p
                WHERE p.id = public.reference_states.project_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        );
END $$;
