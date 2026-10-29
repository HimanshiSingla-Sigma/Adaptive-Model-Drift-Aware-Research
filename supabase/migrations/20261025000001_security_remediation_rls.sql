-- ==============================================================================
-- AMDA SECURITY REMEDIATION MIGRATION: 20261025000001_security_remediation_rls.sql
-- Re-enable Row Level Security (RLS) on all core tables and add storage isolation.
-- ==============================================================================
-- Status: PREPARED MIGRATION (Pending deployment by database administrator).
-- Notice: Service-role backend connections bypass RLS at the PostgreSQL engine level;
-- therefore, AMDA FastAPI server-side authorization checks remain strictly mandatory.

-- 1. RE-ENABLE ROW LEVEL SECURITY (Reversing permissive settings in schema.sql)
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dataset_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.data_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.models ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.model_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.monitoring_windows ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.drift_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.feature_drift_scores ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.performance_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.adaptation_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_validations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_step_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.xai_explanations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_experiments ENABLE ROW LEVEL SECURITY;

-- 1b. ADDITIVE TENANT ISOLATION COLUMNS (NON-DESTRUCTIVE SCHEMA EXTENSION)
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_policy_decisions_project ON public.policy_decisions(project_id);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_user ON public.policy_decisions(user_id);

-- 2. CORE TABLE TENANT ISOLATION POLICIES (DROP EXISTING IF PRESENT FOR REVERSIBILITY)
DO $$
BEGIN
    -- Profiles policies
    DROP POLICY IF EXISTS "profiles_select_own" ON public.profiles;
    CREATE POLICY "profiles_select_own" ON public.profiles
        FOR SELECT USING (auth.uid() = id);

    DROP POLICY IF EXISTS "profiles_update_own" ON public.profiles;
    CREATE POLICY "profiles_update_own" ON public.profiles
        FOR UPDATE USING (auth.uid() = id);

    -- Projects policies
    DROP POLICY IF EXISTS "projects_tenant_isolation" ON public.projects;
    CREATE POLICY "projects_tenant_isolation" ON public.projects
        FOR ALL USING (
            owner_id = auth.uid() OR
            EXISTS (
                SELECT 1 FROM public.project_members pm
                WHERE pm.project_id = public.projects.id AND pm.user_id = auth.uid()
            )
        );

    -- Datasets policies
    DROP POLICY IF EXISTS "datasets_tenant_isolation" ON public.datasets;
    CREATE POLICY "datasets_tenant_isolation" ON public.datasets
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.projects p
                WHERE p.id = public.datasets.project_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        );

    -- Models policies
    DROP POLICY IF EXISTS "models_tenant_isolation" ON public.models;
    CREATE POLICY "models_tenant_isolation" ON public.models
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.projects p
                WHERE p.id = public.models.project_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        );

    -- Model versions policies
    DROP POLICY IF EXISTS "model_versions_tenant_isolation" ON public.model_versions;
    CREATE POLICY "model_versions_tenant_isolation" ON public.model_versions
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.models m
                JOIN public.projects p ON p.id = m.project_id
                WHERE m.id = public.model_versions.model_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        );

    -- Workflow runs policies
    DROP POLICY IF EXISTS "workflow_runs_tenant_isolation" ON public.workflow_runs;
    CREATE POLICY "workflow_runs_tenant_isolation" ON public.workflow_runs
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.projects p
                WHERE p.id = public.workflow_runs.project_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        );

    -- Monitoring windows policies
    DROP POLICY IF EXISTS "monitoring_windows_tenant_isolation" ON public.monitoring_windows;
    CREATE POLICY "monitoring_windows_tenant_isolation" ON public.monitoring_windows
        FOR ALL USING (
            EXISTS (
                SELECT 1 FROM public.model_versions mv
                JOIN public.models m ON m.id = mv.model_id
                JOIN public.projects p ON p.id = m.project_id
                WHERE mv.id = public.monitoring_windows.model_version_id AND (
                    p.owner_id = auth.uid() OR
                    EXISTS (
                        SELECT 1 FROM public.project_members pm
                        WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                    )
                )
            )
        );

    -- Policy decisions policies (Tenant-isolated via direct project, user, or window relationship)
    DROP POLICY IF EXISTS "policy_decisions_tenant_isolation" ON public.policy_decisions;
    CREATE POLICY "policy_decisions_tenant_isolation" ON public.policy_decisions
        FOR ALL USING (
            -- Direct project membership/ownership
            (
                public.policy_decisions.project_id IS NOT NULL AND
                EXISTS (
                    SELECT 1 FROM public.projects p
                    WHERE p.id = public.policy_decisions.project_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (
                            SELECT 1 FROM public.project_members pm
                            WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                        )
                    )
                )
            )
            OR
            -- Direct user association (e.g. ad-hoc/standalone policy evaluations)
            (
                public.policy_decisions.user_id IS NOT NULL AND
                public.policy_decisions.user_id = auth.uid()
            )
            OR
            -- Window association traversal: window -> model_version -> model -> project
            (
                public.policy_decisions.window_id IS NOT NULL AND
                EXISTS (
                    SELECT 1 FROM public.monitoring_windows mw
                    JOIN public.model_versions mv ON mv.id = mw.model_version_id
                    JOIN public.models m ON m.id = mv.model_id
                    JOIN public.projects p ON p.id = m.project_id
                    WHERE mw.id = public.policy_decisions.window_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (
                            SELECT 1 FROM public.project_members pm
                            WHERE pm.project_id = p.id AND pm.user_id = auth.uid()
                        )
                    )
                )
            )
        );

    -- Research experiments (Public read-only benchmark reproducibility)
    DROP POLICY IF EXISTS "research_experiments_public_read" ON public.research_experiments;
    CREATE POLICY "research_experiments_public_read" ON public.research_experiments
        FOR SELECT USING (true);

END $$;

-- 3. SUPABASE STORAGE BUCKET ROW-LEVEL ISOLATION TEMPLATE
-- When deploying storage buckets, enforce user isolation per storage folder:
-- INSERT INTO storage.buckets (id, name, public) VALUES ('data-uploads', 'data-uploads', false) ON CONFLICT DO NOTHING;
-- CREATE POLICY "User data upload containment" ON storage.objects
--   FOR ALL USING (bucket_id = 'data-uploads' AND auth.uid()::text = (storage.foldername(name))[1]);
