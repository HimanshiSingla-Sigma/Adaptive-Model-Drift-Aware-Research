-- ==============================================================================
-- AMDA Migration: 20261026000001_operational_adaptation_decisions.sql
-- Description: Additive operational decision lineage columns and indexes for Stage 4.1
-- ==============================================================================

-- 1. Additive lineage columns on policy_decisions
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS monitoring_run_id UUID REFERENCES public.monitoring_runs(id) ON DELETE SET NULL;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS model_id UUID REFERENCES public.models(id) ON DELETE SET NULL;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS reference_state_id UUID REFERENCES public.reference_states(id) ON DELETE SET NULL;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS reason_codes JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS execution_status TEXT NOT NULL DEFAULT 'NOT_EXECUTED';
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS evidence_fingerprint TEXT;

-- 2. Indexes for efficient project-scoped queries and idempotency lookup
CREATE INDEX IF NOT EXISTS idx_policy_decisions_monitoring_run ON public.policy_decisions(monitoring_run_id);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_fingerprint ON public.policy_decisions(evidence_fingerprint);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_model_version ON public.policy_decisions(model_version_id);

-- 3. Database-level partial unique index for concurrency-safe idempotency
CREATE UNIQUE INDEX IF NOT EXISTS uq_policy_decisions_project_fingerprint 
ON public.policy_decisions(project_id, evidence_fingerprint) 
WHERE project_id IS NOT NULL AND evidence_fingerprint IS NOT NULL;
