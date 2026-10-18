-- ==============================================================================
-- AMDA MIGRATION 03: ORCHESTRATION, EXPLANATIONS & IMMUTABLE AUDIT TRAIL
-- ==============================================================================

-- 17. Explanations (Model and adaptation-decision explanations)
CREATE TABLE IF NOT EXISTS public.explanations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    decision_id UUID REFERENCES public.adaptation_decisions(id) ON DELETE SET NULL,
    explanation_type TEXT NOT NULL CHECK (explanation_type IN (
        'global_feature_importance',
        'local_prediction',
        'error_analysis',
        'adaptation_decision',
        'feature_drift'
    )),
    method TEXT NOT NULL, -- 'shap_tree', 'permutation', 'model_native', 'groq_synthesis'
    input_reference JSONB NOT NULL DEFAULT '{}'::jsonb,
    explanation_payload JSONB NOT NULL,
    summary TEXT,
    provider TEXT NOT NULL DEFAULT 'deterministic', -- 'deterministic', 'groq'
    model_identifier TEXT, -- 'llama-3.3-70b-versatile'
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('pending', 'completed', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_explanations_project ON public.explanations(project_id);
CREATE INDEX IF NOT EXISTS idx_explanations_decision ON public.explanations(decision_id);
CREATE INDEX IF NOT EXISTS idx_explanations_model ON public.explanations(model_version_id);

-- 18. Workflow Runs (LangGraph agent workflow execution tracking)
CREATE TABLE IF NOT EXISTS public.workflow_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    decision_id UUID REFERENCES public.adaptation_decisions(id) ON DELETE SET NULL,
    graph_version TEXT NOT NULL DEFAULT '1.0.0',
    thread_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'started' CHECK (status IN ('started', 'running', 'completed', 'failed', 'cancelled')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    final_state_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_project ON public.workflow_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_thread ON public.workflow_runs(thread_id);

-- 19. Workflow Node Runs (Individual node execution traces within LangGraph)
CREATE TABLE IF NOT EXISTS public.workflow_node_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_run_id UUID NOT NULL REFERENCES public.workflow_runs(id) ON DELETE CASCADE,
    node_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed', 'skipped')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    input_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_summary TEXT
);

CREATE INDEX IF NOT EXISTS idx_workflow_node_runs_workflow ON public.workflow_node_runs(workflow_run_id);
CREATE INDEX IF NOT EXISTS idx_workflow_node_runs_name ON public.workflow_node_runs(node_name);

-- 20. Audit Events (Security & Operational Immutable Audit Trail)
CREATE TABLE IF NOT EXISTS public.audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    actor_id UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id UUID NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_project ON public.audit_events(project_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_entity ON public.audit_events(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_actor ON public.audit_events(actor_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_type ON public.audit_events(event_type);

-- Enable RLS
ALTER TABLE public.explanations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_node_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_events ENABLE ROW LEVEL SECURITY;

-- Project Member Access RLS Policies
CREATE POLICY "Access explanations for project members" ON public.explanations
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.explanations.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access workflow runs for project members" ON public.workflow_runs
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.workflow_runs.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access workflow node runs for project members" ON public.workflow_node_runs
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.workflow_runs w
            JOIN public.projects p ON p.id = w.project_id
            WHERE w.id = public.workflow_node_runs.workflow_run_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

-- IMMUTABLE AUDIT TRAIL POLICIES:
-- Project members can SELECT audit records, but NO ONE (including owners) can UPDATE or DELETE audit events.
CREATE POLICY "Select audit events for project members" ON public.audit_events
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.audit_events.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Insert audit events for authenticated actors" ON public.audit_events
    FOR INSERT WITH CHECK (
        actor_id = auth.uid() OR actor_id IS NULL
    );
