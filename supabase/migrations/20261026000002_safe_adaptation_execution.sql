-- ==============================================================================
-- AMDA Migration: 20261026000002_safe_adaptation_execution.sql
-- Description: Schema extensions for Stage 4.2 Safe Adaptation Execution Engine
-- ==============================================================================

-- 1. Extend adaptation_executions table for operational lifecycle and idempotency
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS evidence_fingerprint TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS source_champion_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS approved_by UUID REFERENCES auth.users(id) ON DELETE SET NULL;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS rejection_reason TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS execution_metrics JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS error_details TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

-- Unique constraint on idempotency_key for concurrency and replay protection
CREATE UNIQUE INDEX IF NOT EXISTS uq_adaptation_executions_idempotency_key 
ON public.adaptation_executions(idempotency_key) 
WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_adaptation_executions_project ON public.adaptation_executions(project_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_decision ON public.adaptation_executions(decision_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_status ON public.adaptation_executions(status);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_fingerprint ON public.adaptation_executions(evidence_fingerprint);

-- 2. Extend candidate_validations table
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS execution_id UUID REFERENCES public.adaptation_executions(id) ON DELETE CASCADE;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS candidate_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS baseline_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS candidate_metrics JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS baseline_metrics JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS rejection_reasons JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX IF NOT EXISTS idx_candidate_validations_execution ON public.candidate_validations(execution_id);
CREATE INDEX IF NOT EXISTS idx_candidate_validations_candidate ON public.candidate_validations(candidate_model_version_id);

-- 3. Create adaptation_audit_events table for append-only audit trail
CREATE TABLE IF NOT EXISTS public.adaptation_audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_id UUID REFERENCES public.adaptation_executions(id) ON DELETE CASCADE,
    project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    performed_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_adaptation_audit_events_execution ON public.adaptation_audit_events(execution_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_audit_events_project ON public.adaptation_audit_events(project_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_audit_events_type ON public.adaptation_audit_events(event_type);

-- 4. Row Level Security Policies
ALTER TABLE public.adaptation_executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidate_validations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.adaptation_audit_events ENABLE ROW LEVEL SECURITY;

DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'adaptation_executions' AND policyname = 'Access adaptation executions for project members'
    ) THEN
        CREATE POLICY "Access adaptation executions for project members" ON public.adaptation_executions
            FOR ALL USING (
                EXISTS (
                    SELECT 1 FROM public.projects p
                    WHERE p.id = public.adaptation_executions.project_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
                    )
                )
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'candidate_validations' AND policyname = 'Access candidate validations for project members'
    ) THEN
        CREATE POLICY "Access candidate validations for project members" ON public.candidate_validations
            FOR ALL USING (
                EXISTS (
                    SELECT 1 FROM public.adaptation_executions e
                    JOIN public.projects p ON p.id = e.project_id
                    WHERE e.id = public.candidate_validations.execution_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
                    )
                )
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'adaptation_audit_events' AND policyname = 'Access adaptation audit events for project members'
    ) THEN
        CREATE POLICY "Access adaptation audit events for project members" ON public.adaptation_audit_events
            FOR ALL USING (
                EXISTS (
                    SELECT 1 FROM public.projects p
                    WHERE p.id = public.adaptation_audit_events.project_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
                    )
                )
            );
    END IF;
END $$;
