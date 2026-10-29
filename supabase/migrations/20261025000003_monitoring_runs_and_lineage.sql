-- ==============================================================================
-- AMDA MIGRATION: 20261025000003_monitoring_runs_and_lineage.sql
-- Additive Schema Migration for Stage 4.0 Drift Monitoring Runs and Lineage
-- ==============================================================================
-- Status: PREPARED MIGRATION (Pending deployment by database administrator).
-- All modifications are strictly additive and non-destructive.

-- 1. Create monitoring_runs table for persistent lineage of drift monitoring evaluations
CREATE TABLE IF NOT EXISTS public.monitoring_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    monitoring_dataset_id UUID REFERENCES public.datasets(id) ON DELETE SET NULL,
    monitoring_dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    reference_state_id UUID REFERENCES public.reference_states(id) ON DELETE SET NULL,
    model_id UUID REFERENCES public.models(id) ON DELETE SET NULL,
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    reference_window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    current_window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    drift_report_id UUID REFERENCES public.drift_reports(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'COMPLETED' CHECK (status IN ('COMPLETED', 'FAILED', 'PENDING')),
    sample_count INTEGER NOT NULL DEFAULT 0,
    drift_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    feature_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    performance_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    labels_available BOOLEAN NOT NULL DEFAULT false,
    calculation_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Indexes for efficient project-scoped queries
CREATE INDEX IF NOT EXISTS idx_monitoring_runs_project ON public.monitoring_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_monitoring_runs_model_version ON public.monitoring_runs(model_version_id);
CREATE INDEX IF NOT EXISTS idx_monitoring_runs_created_at ON public.monitoring_runs(created_at DESC);

-- 3. Row Level Security (RLS) for tenant isolation
ALTER TABLE public.monitoring_runs ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    DROP POLICY IF EXISTS "monitoring_runs_tenant_isolation" ON public.monitoring_runs;
    CREATE POLICY "monitoring_runs_tenant_isolation" ON public.monitoring_runs
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.projects p
                WHERE p.id = public.monitoring_runs.project_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM public.projects p
                WHERE p.id = public.monitoring_runs.project_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid() AND pm.role IN ('owner', 'editor')
                    )
                )
            )
        );
END $$;
