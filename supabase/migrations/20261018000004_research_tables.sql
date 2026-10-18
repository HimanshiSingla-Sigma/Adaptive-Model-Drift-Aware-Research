-- ==============================================================================
-- AMDA MIGRATION 04: RESEARCH EXPERIMENTS, RUNS, RESULT TABLES & PROVENANCE
-- ==============================================================================

-- 21. Research Experiments (Versioned research matrix definition)
CREATE TABLE IF NOT EXISTS public.research_experiments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    protocol_version TEXT NOT NULL DEFAULT '1.0.0',
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    experiment_family TEXT NOT NULL, -- 'reachability', 'ablation_study', 'baseline_comparison', 'matrix_560'
    configuration JSONB NOT NULL,
    configuration_hash TEXT NOT NULL,
    planned_run_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'running', 'completed', 'partial', 'failed')),
    created_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_research_experiments_project ON public.research_experiments(project_id);
CREATE INDEX IF NOT EXISTS idx_research_experiments_hash ON public.research_experiments(configuration_hash);

-- 22. Research Run Records (Atomic record for EVERY planned run, including failures)
CREATE TABLE IF NOT EXISTS public.research_run_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    research_experiment_id UUID NOT NULL REFERENCES public.research_experiments(id) ON DELETE CASCADE,
    experiment_run_id UUID REFERENCES public.experiment_runs(id) ON DELETE SET NULL,
    run_key TEXT NOT NULL, -- Unique identifier e.g. "elec2_A0_scenario4_seed42"
    policy_variant TEXT NOT NULL, -- 'A0', 'A1', ... 'B6'
    model_name TEXT NOT NULL,
    dataset_name TEXT NOT NULL,
    seed INTEGER NOT NULL,
    fold_id TEXT,
    scenario_id TEXT NOT NULL DEFAULT 'SCENARIO_1_STABLE',
    status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'running', 'completed', 'failed', 'skipped')),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    artifact_uri TEXT,
    error_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (research_experiment_id, run_key)
);

CREATE INDEX IF NOT EXISTS idx_research_run_records_exp ON public.research_run_records(research_experiment_id);
CREATE INDEX IF NOT EXISTS idx_research_run_records_status ON public.research_run_records(status);
CREATE INDEX IF NOT EXISTS idx_research_run_records_lookup ON public.research_run_records(dataset_name, policy_variant, scenario_id, seed);

-- 23. Research Result Tables (Generated tables: Tables 0 to 12)
CREATE TABLE IF NOT EXISTS public.research_result_tables (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    research_experiment_id UUID NOT NULL REFERENCES public.research_experiments(id) ON DELETE CASCADE,
    table_name TEXT NOT NULL, -- e.g. 'table_0_run_completeness', 'table_2_predictive_performance'
    table_version TEXT NOT NULL DEFAULT '1.0.0',
    table_type TEXT NOT NULL, -- 'run_completeness', 'performance', 'drift', 'policy', 'ablation', 'significance'
    aggregation_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_run_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    row_count INTEGER NOT NULL DEFAULT 0,
    column_schema JSONB NOT NULL DEFAULT '[]'::jsonb,
    table_data JSONB NOT NULL DEFAULT '[]'::jsonb,
    artifact_uri TEXT,
    content_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_research_result_tables_exp ON public.research_result_tables(research_experiment_id);
CREATE INDEX IF NOT EXISTS idx_research_result_tables_type ON public.research_result_tables(table_type);

-- 24. Research Analysis Runs (Audit record of statistical aggregation executions)
CREATE TABLE IF NOT EXISTS public.research_analysis_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    research_experiment_id UUID NOT NULL REFERENCES public.research_experiments(id) ON DELETE CASCADE,
    analysis_version TEXT NOT NULL DEFAULT '1.0.0',
    analysis_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    input_manifest JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('running', 'completed', 'failed')),
    summary_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    artifact_uri TEXT,
    error_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_research_analysis_runs_exp ON public.research_analysis_runs(research_experiment_id);

-- Enable RLS
ALTER TABLE public.research_experiments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_run_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_result_tables ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_analysis_runs ENABLE ROW LEVEL SECURITY;

-- Project Member Access RLS Policies
CREATE POLICY "Access research experiments for project members" ON public.research_experiments
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.research_experiments.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access research run records for project members" ON public.research_run_records
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.research_experiments re
            JOIN public.projects p ON p.id = re.project_id
            WHERE re.id = public.research_run_records.research_experiment_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access research result tables for project members" ON public.research_result_tables
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.research_experiments re
            JOIN public.projects p ON p.id = re.project_id
            WHERE re.id = public.research_result_tables.research_experiment_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access research analysis runs for project members" ON public.research_analysis_runs
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.research_experiments re
            JOIN public.projects p ON p.id = re.project_id
            WHERE re.id = public.research_analysis_runs.research_experiment_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );
