-- ==============================================================================
-- AMDA: COMPLETE PRODUCTION POSTGRESQL SCHEMA FOR SUPABASE
-- ==============================================================================
-- Run this script in your Supabase SQL Editor to create all 24 production tables.
-- It supports UUID generation, JSONB metric stores, foreign keys, and indexes.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ==============================================================================
-- 1. PROFILES & WORKSPACES
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    display_name TEXT NOT NULL DEFAULT 'AMDA Researcher',
    email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    description TEXT DEFAULT '',
    is_active BOOLEAN NOT NULL DEFAULT true,
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_projects_slug ON public.projects(slug);

-- ==============================================================================
-- 2. DATASETS & DATA VERSIONS
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.datasets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    description TEXT DEFAULT '',
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    target_column TEXT NOT NULL DEFAULT 'class',
    source_type TEXT NOT NULL DEFAULT 'csv',
    created_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.dataset_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_id UUID NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    storage_path TEXT NOT NULL DEFAULT '',
    schema_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    target_column TEXT NOT NULL DEFAULT 'class',
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    row_count BIGINT NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    sha256_hash TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    validation_status TEXT NOT NULL DEFAULT 'valid',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dataset_id, version_number)
);

CREATE TABLE IF NOT EXISTS public.data_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE CASCADE,
    row_count BIGINT NOT NULL,
    column_count INTEGER NOT NULL,
    null_count_total BIGINT NOT NULL DEFAULT 0,
    profile_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ==============================================================================
-- 3. MODELS & MODEL REGISTRY
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.models (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE,
    dataset_id UUID REFERENCES public.datasets(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    description TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.model_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_id UUID NOT NULL REFERENCES public.models(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    model_type TEXT NOT NULL,
    storage_path TEXT NOT NULL DEFAULT '',
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    feature_schema JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_champion BOOLEAN NOT NULL DEFAULT false,
    status TEXT NOT NULL DEFAULT 'candidate',
    parent_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_model_versions_champion ON public.model_versions(model_id, is_champion);

-- ==============================================================================
-- 4. MATHEMATICAL MONITORING & DRIFT REPORTS
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.monitoring_windows (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    window_type TEXT NOT NULL CHECK (window_type IN ('reference', 'current', 'sliding', 'tumbling')),
    sample_count INTEGER NOT NULL,
    start_index INTEGER NOT NULL DEFAULT 0,
    end_index INTEGER NOT NULL DEFAULT 0,
    summary_stats JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.drift_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reference_window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    current_window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    aggregate_severity DOUBLE PRECISION NOT NULL,
    severity_category TEXT NOT NULL CHECK (severity_category IN ('low', 'moderate', 'high')),
    top_drifting_features JSONB NOT NULL DEFAULT '[]'::jsonb,
    weights_used JSONB NOT NULL DEFAULT '{"alpha": 0.4, "beta": 0.3, "gamma": 0.3}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.feature_drift_scores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    drift_report_id UUID REFERENCES public.drift_reports(id) ON DELETE CASCADE,
    feature_name TEXT NOT NULL,
    ks_statistic DOUBLE PRECISION NOT NULL,
    ks_p_value DOUBLE PRECISION NOT NULL,
    wasserstein_distance DOUBLE PRECISION NOT NULL,
    jensen_shannon_divergence DOUBLE PRECISION NOT NULL,
    population_stability_index DOUBLE PRECISION NOT NULL,
    is_drift_detected BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.performance_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    monitoring_window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    macro_f1 DOUBLE PRECISION,
    accuracy DOUBLE PRECISION,
    roc_auc DOUBLE PRECISION,
    precision DOUBLE PRECISION,
    recall DOUBLE PRECISION,
    performance_degradation DOUBLE PRECISION DEFAULT 0.0,
    labels_available BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ==============================================================================
-- 5. DETERMINISTIC POLICY DECISIONS & EXECUTION
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.policy_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    policy_variant TEXT NOT NULL DEFAULT 'A0',
    selected_action TEXT NOT NULL CHECK (selected_action IN ('RETRAIN', 'UPDATE', 'REUSE', 'SKIP')),
    decision_reason TEXT NOT NULL,
    utility_scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    feasible_actions JSONB NOT NULL DEFAULT '[]'::jsonb,
    evidence_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.adaptation_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    decision_id UUID REFERENCES public.policy_decisions(id) ON DELETE CASCADE,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'COMPLETED',
    candidate_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    execution_duration_ms DOUBLE PRECISION DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.candidate_validations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    adaptation_execution_id UUID REFERENCES public.adaptation_executions(id) ON DELETE CASCADE,
    candidate_score DOUBLE PRECISION NOT NULL,
    incumbent_score DOUBLE PRECISION NOT NULL,
    gain DOUBLE PRECISION NOT NULL,
    margin_threshold DOUBLE PRECISION NOT NULL DEFAULT 0.0100,
    passed BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ==============================================================================
-- 6. WORKFLOW RUNS & LANGGRAPH AUDIT TRACES
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.workflow_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL DEFAULT 'amda_project',
    model_name TEXT NOT NULL DEFAULT 'Champion_Model',
    status TEXT NOT NULL DEFAULT 'COMPLETED',
    state_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.workflow_step_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id TEXT REFERENCES public.workflow_runs(id) ON DELETE CASCADE,
    step_name TEXT NOT NULL,
    step_status TEXT NOT NULL DEFAULT 'SUCCESS',
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ==============================================================================
-- 7. EXPLAINABLE AI & SYNTHESIS
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.xai_explanations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id TEXT REFERENCES public.workflow_runs(id) ON DELETE CASCADE,
    shap_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    permutation_importance JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_analysis JSONB NOT NULL DEFAULT '{}'::jsonb,
    natural_language_explanation TEXT DEFAULT '',
    is_llm_generated BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ==============================================================================
-- 8. RESEARCH BENCHMARK & REPRODUCIBILITY TABLES
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.research_experiments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    protocol_version TEXT NOT NULL DEFAULT '1.0.0',
    dataset_name TEXT NOT NULL,
    policy_variant TEXT NOT NULL,
    seed INTEGER NOT NULL,
    macro_f1 DOUBLE PRECISION NOT NULL,
    accuracy DOUBLE PRECISION NOT NULL,
    adaptation_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    compute_cost DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_research_experiments_variant ON public.research_experiments(dataset_name, policy_variant);

-- Disable Row Level Security (RLS) on backend service tables so service role / anon keys have full read/write access
ALTER TABLE public.profiles DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.datasets DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.dataset_versions DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.data_profiles DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.models DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.model_versions DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.monitoring_windows DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.drift_reports DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.feature_drift_scores DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.performance_reports DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_decisions DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.adaptation_executions DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_validations DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_runs DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_step_logs DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.xai_explanations DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.research_experiments DISABLE ROW LEVEL SECURITY;
