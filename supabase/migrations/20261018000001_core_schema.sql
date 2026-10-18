-- ==============================================================================
-- AMDA MIGRATION 01: CORE WORKSPACE, DATASETS, EXPERIMENTS & MODELS
-- ==============================================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Profiles (linked to auth.users)
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    display_name TEXT NOT NULL,
    email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2. Projects (Top-level AMDA workspaces)
CREATE TABLE IF NOT EXISTS public.projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    description TEXT,
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_projects_owner ON public.projects(owner_id);

-- 3. Project Members (Collaboration & Roles)
CREATE TABLE IF NOT EXISTS public.project_members (
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'editor', 'viewer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_project_members_user ON public.project_members(user_id);

-- 4. Datasets (Logical dataset identity within a project)
CREATE TABLE IF NOT EXISTS public.datasets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    source_type TEXT NOT NULL DEFAULT 'csv',
    created_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_datasets_project ON public.datasets(project_id);

-- 5. Dataset Versions (Immutable data versions and schemas)
CREATE TABLE IF NOT EXISTS public.dataset_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dataset_id UUID NOT NULL REFERENCES public.datasets(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    storage_path TEXT NOT NULL,
    schema_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    target_column TEXT NOT NULL,
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    row_count BIGINT NOT NULL DEFAULT 0,
    column_count INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL,
    validation_status TEXT NOT NULL DEFAULT 'pending' CHECK (validation_status IN ('pending', 'valid', 'invalid')),
    created_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dataset_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_dataset_versions_dataset ON public.dataset_versions(dataset_id);
CREATE INDEX IF NOT EXISTS idx_dataset_versions_hash ON public.dataset_versions(content_hash);

-- 6. Experiments (Logical experiment containers)
CREATE TABLE IF NOT EXISTS public.experiments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    protocol_version TEXT NOT NULL DEFAULT '1.0.0',
    created_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_experiments_project ON public.experiments(project_id);

-- 7. Experiment Runs (Individual training/evaluation runs)
CREATE TABLE IF NOT EXISTS public.experiment_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    experiment_id UUID NOT NULL REFERENCES public.experiments(id) ON DELETE CASCADE,
    mlflow_run_id TEXT,
    seed INTEGER NOT NULL DEFAULT 42,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'completed', 'failed', 'cancelled')),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_summary TEXT,
    artifact_uri TEXT,
    code_version TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_experiment_runs_experiment ON public.experiment_runs(experiment_id);
CREATE INDEX IF NOT EXISTS idx_experiment_runs_mlflow ON public.experiment_runs(mlflow_run_id);

-- 8. Model Versions (Registered model artifacts, preprocessors and lineage)
CREATE TABLE IF NOT EXISTS public.model_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    experiment_run_id UUID REFERENCES public.experiment_runs(id) ON DELETE SET NULL,
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    model_name TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    model_type TEXT NOT NULL,
    task_type TEXT NOT NULL DEFAULT 'binary_classification',
    artifact_uri TEXT NOT NULL,
    preprocessing_uri TEXT NOT NULL,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    feature_schema JSONB NOT NULL DEFAULT '{}'::jsonb,
    model_signature JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate', 'active', 'archived', 'rejected')),
    parent_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (project_id, model_name, version_number)
);

CREATE INDEX IF NOT EXISTS idx_model_versions_project ON public.model_versions(project_id);
CREATE INDEX IF NOT EXISTS idx_model_versions_status ON public.model_versions(project_id, status);
CREATE INDEX IF NOT EXISTS idx_model_versions_parent ON public.model_versions(parent_model_version_id);

-- Enable Row Level Security (RLS) on all core tables
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dataset_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.experiments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.experiment_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.model_versions ENABLE ROW LEVEL SECURITY;

-- Core RLS Policies
CREATE POLICY "Users can view own profile" ON public.profiles
    FOR SELECT USING (auth.uid() = id);

CREATE POLICY "Users can update own profile" ON public.profiles
    FOR UPDATE USING (auth.uid() = id);

CREATE POLICY "Project access for members" ON public.projects
    FOR ALL USING (
        owner_id = auth.uid() OR
        EXISTS (
            SELECT 1 FROM public.project_members
            WHERE project_id = public.projects.id AND user_id = auth.uid()
        )
    );

CREATE POLICY "Dataset access for project members" ON public.datasets
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.datasets.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Dataset version access for project members" ON public.dataset_versions
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.datasets d
            JOIN public.projects p ON p.id = d.project_id
            WHERE d.id = public.dataset_versions.dataset_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Experiment access for project members" ON public.experiments
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.experiments.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Experiment runs access for project members" ON public.experiment_runs
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.experiments e
            JOIN public.projects p ON p.id = e.project_id
            WHERE e.id = public.experiment_runs.experiment_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Model versions access for project members" ON public.model_versions
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.model_versions.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );
