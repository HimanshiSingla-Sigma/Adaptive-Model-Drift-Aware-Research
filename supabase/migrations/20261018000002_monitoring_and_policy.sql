-- ==============================================================================
-- AMDA MIGRATION 02: MONITORING, EVIDENCE, POLICIES & ADAPTATION EXECUTIONS
-- ==============================================================================

-- 9. Monitoring Windows (Reference, Current, Validation windows)
CREATE TABLE IF NOT EXISTS public.monitoring_windows (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    window_type TEXT NOT NULL CHECK (window_type IN ('reference', 'current', 'validation')),
    window_start TIMESTAMPTZ,
    window_end TIMESTAMPTZ,
    sample_count BIGINT NOT NULL DEFAULT 0,
    label_available BOOLEAN NOT NULL DEFAULT false,
    schema_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_monitoring_windows_project ON public.monitoring_windows(project_id);
CREATE INDEX IF NOT EXISTS idx_monitoring_windows_model ON public.monitoring_windows(model_version_id);

-- 10. Drift Results (Feature-level and aggregate drift evidence)
CREATE TABLE IF NOT EXISTS public.drift_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    monitoring_window_id UUID NOT NULL REFERENCES public.monitoring_windows(id) ON DELETE CASCADE,
    reference_window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    metric_name TEXT NOT NULL,
    feature_name TEXT, -- NULL denotes aggregate window-level score
    metric_value DOUBLE PRECISION NOT NULL,
    threshold_value DOUBLE PRECISION,
    p_value DOUBLE PRECISION,
    is_drift_detected BOOLEAN NOT NULL DEFAULT false,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_drift_results_window ON public.drift_results(monitoring_window_id);
CREATE INDEX IF NOT EXISTS idx_drift_results_metric ON public.drift_results(metric_name, feature_name);

-- 11. Performance Results (Predictive performance when labels are available)
CREATE TABLE IF NOT EXISTS public.performance_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    monitoring_window_id UUID NOT NULL REFERENCES public.monitoring_windows(id) ON DELETE CASCADE,
    model_version_id UUID NOT NULL REFERENCES public.model_versions(id) ON DELETE CASCADE,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    baseline_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    degradation JSONB NOT NULL DEFAULT '{}'::jsonb,
    sample_count BIGINT NOT NULL DEFAULT 0,
    label_available BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_performance_results_window ON public.performance_results(monitoring_window_id);
CREATE INDEX IF NOT EXISTS idx_performance_results_model ON public.performance_results(model_version_id);

-- 12. Policy Versions (Immutable versioned AMDA policy configurations)
CREATE TABLE IF NOT EXISTS public.policy_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    variant TEXT NOT NULL, -- 'A0', 'A1', ... 'B0', 'B6'
    version TEXT NOT NULL DEFAULT '1.0.0',
    configuration JSONB NOT NULL,
    configuration_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT false,
    created_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (project_id, variant, version)
);

CREATE INDEX IF NOT EXISTS idx_policy_versions_project ON public.policy_versions(project_id);
CREATE INDEX IF NOT EXISTS idx_policy_versions_active ON public.policy_versions(project_id, is_active);

-- 13. Adaptation Decisions (Authoritative deterministic policy outcome)
CREATE TABLE IF NOT EXISTS public.adaptation_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    model_version_id UUID NOT NULL REFERENCES public.model_versions(id) ON DELETE RESTRICT,
    monitoring_window_id UUID NOT NULL REFERENCES public.monitoring_windows(id) ON DELETE RESTRICT,
    policy_version_id UUID NOT NULL REFERENCES public.policy_versions(id) ON DELETE RESTRICT,
    selected_action TEXT NOT NULL CHECK (selected_action IN ('RETRAIN', 'UPDATE', 'REUSE', 'SKIP')),
    policy_variant TEXT NOT NULL,
    evidence_snapshot JSONB NOT NULL,
    utility_calculations JSONB NOT NULL DEFAULT '{}'::jsonb,
    feasible_actions JSONB NOT NULL DEFAULT '[]'::jsonb,
    rejected_action_reasons JSONB NOT NULL DEFAULT '{}'::jsonb,
    decision_status TEXT NOT NULL DEFAULT 'pending' CHECK (decision_status IN ('pending', 'executed', 'failed', 'cancelled')),
    decision_reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_adaptation_decisions_project ON public.adaptation_decisions(project_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_decisions_action ON public.adaptation_decisions(selected_action);
CREATE INDEX IF NOT EXISTS idx_adaptation_decisions_model ON public.adaptation_decisions(model_version_id);

-- 14. Adaptation Executions (Actual operational execution tracking)
CREATE TABLE IF NOT EXISTS public.adaptation_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    decision_id UUID NOT NULL REFERENCES public.adaptation_decisions(id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK (action IN ('RETRAIN', 'UPDATE', 'REUSE', 'SKIP')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'completed', 'failed', 'cancelled')),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    candidate_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    execution_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_summary TEXT,
    idempotency_key TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_adaptation_executions_decision ON public.adaptation_executions(decision_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_status ON public.adaptation_executions(status);

-- 15. Candidate Validations (Validation before model promotion)
CREATE TABLE IF NOT EXISTS public.candidate_validations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_id UUID NOT NULL REFERENCES public.adaptation_executions(id) ON DELETE CASCADE,
    candidate_model_version_id UUID NOT NULL REFERENCES public.model_versions(id) ON DELETE CASCADE,
    baseline_model_version_id UUID NOT NULL REFERENCES public.model_versions(id) ON DELETE CASCADE,
    acceptance_criteria JSONB NOT NULL,
    validation_metrics JSONB NOT NULL,
    passed BOOLEAN NOT NULL DEFAULT false,
    rejection_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_candidate_validations_execution ON public.candidate_validations(execution_id);
CREATE INDEX IF NOT EXISTS idx_candidate_validations_passed ON public.candidate_validations(passed);

-- 16. Approval Requests (Human-in-the-loop review workflow)
CREATE TABLE IF NOT EXISTS public.approval_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    decision_id UUID NOT NULL REFERENCES public.adaptation_decisions(id) ON DELETE CASCADE,
    execution_id UUID REFERENCES public.adaptation_executions(id) ON DELETE SET NULL,
    requested_by UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    assigned_to UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    review_comment TEXT,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_approval_requests_decision ON public.approval_requests(decision_id);
CREATE INDEX IF NOT EXISTS idx_approval_requests_status ON public.approval_requests(status);

-- Enable RLS
ALTER TABLE public.monitoring_windows ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.drift_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.performance_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.adaptation_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.adaptation_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_validations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.approval_requests ENABLE ROW LEVEL SECURITY;

-- Project Member Access RLS Policies
CREATE POLICY "Access monitoring windows for project members" ON public.monitoring_windows
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.monitoring_windows.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access drift results for project members" ON public.drift_results
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.monitoring_windows w
            JOIN public.projects p ON p.id = w.project_id
            WHERE w.id = public.drift_results.monitoring_window_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access performance results for project members" ON public.performance_results
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.monitoring_windows w
            JOIN public.projects p ON p.id = w.project_id
            WHERE w.id = public.performance_results.monitoring_window_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access policy versions for project members" ON public.policy_versions
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.policy_versions.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access adaptation decisions for project members" ON public.adaptation_decisions
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.projects p
            WHERE p.id = public.adaptation_decisions.project_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access adaptation executions for project members" ON public.adaptation_executions
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.adaptation_decisions d
            JOIN public.projects p ON p.id = d.project_id
            WHERE d.id = public.adaptation_executions.decision_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access candidate validations for project members" ON public.candidate_validations
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.adaptation_executions e
            JOIN public.adaptation_decisions d ON d.id = e.decision_id
            JOIN public.projects p ON p.id = d.project_id
            WHERE e.id = public.candidate_validations.execution_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );

CREATE POLICY "Access approval requests for project members" ON public.approval_requests
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.adaptation_decisions d
            JOIN public.projects p ON p.id = d.project_id
            WHERE d.id = public.approval_requests.decision_id AND (
                p.owner_id = auth.uid() OR
                EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
            )
        )
    );
