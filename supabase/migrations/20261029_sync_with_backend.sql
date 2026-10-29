-- AMDA: bring an existing Supabase database up to the current backend (generated 2026-10-29).
-- Additive and idempotent: no DROP, DELETE, TRUNCATE or RENAME. Safe to run more than once.
-- Part 1 adds the 30 columns that existing tables are missing (checked read-only against the live project on
-- 2026-10-29). They are added nullable and without foreign keys, because existing rows have no value for them.
-- Part 2 is supabase/schema.sql verbatim: it creates the 6 missing tables (project_members, reference_states,
-- monitoring_runs, policy_approvals, adaptation_audit_events, champion_promotions), indexes and the atomic
-- champion-swap function; statements for objects that already exist are skipped (IF NOT EXISTS / OR REPLACE).
-- Run it once in the Supabase dashboard: SQL Editor -> New query -> paste -> Run.

-- ===== Part 1: missing columns on existing tables =====
-- model_versions
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS project_id UUID;
ALTER TABLE public.model_versions ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT now();
-- policy_decisions
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS project_id UUID;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS user_id UUID;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS monitoring_run_id UUID;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS model_id UUID;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS model_version_id UUID;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS reference_state_id UUID;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS reason_codes JSONB DEFAULT '[]'::jsonb;
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS execution_status TEXT DEFAULT 'NOT_EXECUTED';
ALTER TABLE public.policy_decisions ADD COLUMN IF NOT EXISTS evidence_fingerprint TEXT;
-- adaptation_executions
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS project_id UUID;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS evidence_fingerprint TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS source_champion_version_id UUID;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS dataset_version_id UUID;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS approved_by UUID;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS rejection_reason TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS execution_metrics JSONB DEFAULT '{}'::jsonb;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS error_details TEXT;
ALTER TABLE public.adaptation_executions ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT now();
-- candidate_validations
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS execution_id UUID;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS candidate_model_version_id UUID;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS baseline_model_version_id UUID;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS candidate_metrics JSONB DEFAULT '{}'::jsonb;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS baseline_metrics JSONB DEFAULT '{}'::jsonb;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS rejection_reasons JSONB DEFAULT '[]'::jsonb;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS policy_version TEXT;
ALTER TABLE public.candidate_validations ADD COLUMN IF NOT EXISTS policy_content_hash TEXT;

-- ===== Part 2: supabase/schema.sql =====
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

CREATE TABLE IF NOT EXISTS public.project_members (
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'editor', 'viewer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_project_members_user ON public.project_members(user_id);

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
    project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    model_type TEXT NOT NULL,
    storage_path TEXT NOT NULL DEFAULT '',
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    feature_schema JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_champion BOOLEAN NOT NULL DEFAULT false,
    status TEXT NOT NULL DEFAULT 'candidate',
    parent_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_model_versions_champion ON public.model_versions(model_id, is_champion);
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_champion_per_project ON public.model_versions(project_id) WHERE is_champion = true;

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

CREATE INDEX IF NOT EXISTS idx_reference_states_project ON public.reference_states(project_id);
CREATE INDEX IF NOT EXISTS idx_reference_states_model ON public.reference_states(model_id);
CREATE INDEX IF NOT EXISTS idx_reference_states_model_version ON public.reference_states(model_version_id);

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

CREATE INDEX IF NOT EXISTS idx_monitoring_runs_project ON public.monitoring_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_monitoring_runs_model_version ON public.monitoring_runs(model_version_id);
CREATE INDEX IF NOT EXISTS idx_monitoring_runs_created_at ON public.monitoring_runs(created_at DESC);

-- ==============================================================================
-- 5. DETERMINISTIC POLICY DECISIONS & EXECUTION
-- ==============================================================================

CREATE TABLE IF NOT EXISTS public.policy_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE,
    user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    window_id UUID REFERENCES public.monitoring_windows(id) ON DELETE SET NULL,
    monitoring_run_id UUID REFERENCES public.monitoring_runs(id) ON DELETE SET NULL,
    model_id UUID REFERENCES public.models(id) ON DELETE SET NULL,
    model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    reference_state_id UUID REFERENCES public.reference_states(id) ON DELETE SET NULL,
    policy_variant TEXT NOT NULL DEFAULT 'A0',
    selected_action TEXT NOT NULL CHECK (selected_action IN ('RETRAIN', 'UPDATE', 'REUSE', 'SKIP')),
    decision_reason TEXT NOT NULL,
    reason_codes JSONB NOT NULL DEFAULT '[]'::jsonb,
    utility_scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    feasible_actions JSONB NOT NULL DEFAULT '[]'::jsonb,
    evidence_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    execution_status TEXT NOT NULL DEFAULT 'NOT_EXECUTED',
    evidence_fingerprint TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_policy_decisions_monitoring_run ON public.policy_decisions(monitoring_run_id);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_fingerprint ON public.policy_decisions(evidence_fingerprint);
CREATE INDEX IF NOT EXISTS idx_policy_decisions_model_version ON public.policy_decisions(model_version_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_policy_decisions_project_fingerprint 
ON public.policy_decisions(project_id, evidence_fingerprint) 
WHERE project_id IS NOT NULL AND evidence_fingerprint IS NOT NULL;

CREATE TABLE IF NOT EXISTS public.adaptation_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE,
    decision_id UUID REFERENCES public.policy_decisions(id) ON DELETE CASCADE,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
    idempotency_key TEXT,
    evidence_fingerprint TEXT,
    source_champion_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    candidate_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    dataset_version_id UUID REFERENCES public.dataset_versions(id) ON DELETE SET NULL,
    approved_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    approved_at TIMESTAMPTZ,
    rejection_reason TEXT,
    execution_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_details TEXT,
    execution_duration_ms DOUBLE PRECISION DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_adaptation_executions_idempotency_key 
ON public.adaptation_executions(idempotency_key) 
WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_adaptation_executions_project ON public.adaptation_executions(project_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_decision ON public.adaptation_executions(decision_id);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_status ON public.adaptation_executions(status);
CREATE INDEX IF NOT EXISTS idx_adaptation_executions_fingerprint ON public.adaptation_executions(evidence_fingerprint);

CREATE TABLE IF NOT EXISTS public.candidate_validations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_id UUID REFERENCES public.adaptation_executions(id) ON DELETE CASCADE,
    candidate_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    baseline_model_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    candidate_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    baseline_metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    gain DOUBLE PRECISION NOT NULL,
    margin_threshold DOUBLE PRECISION NOT NULL DEFAULT 0.0100,
    passed BOOLEAN NOT NULL DEFAULT false,
    rejection_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    policy_version TEXT,
    policy_content_hash TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_candidate_validations_execution ON public.candidate_validations(execution_id);
CREATE INDEX IF NOT EXISTS idx_candidate_validations_candidate ON public.candidate_validations(candidate_model_version_id);

CREATE TABLE IF NOT EXISTS public.policy_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    policy_version TEXT NOT NULL,
    policy_content_hash TEXT NOT NULL,
    approved_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'approved' CHECK (status IN ('approved', 'revoked')),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_project_policy_approval 
ON public.policy_approvals(project_id, policy_version, policy_content_hash) 
WHERE status = 'approved';

CREATE INDEX IF NOT EXISTS idx_policy_approvals_project ON public.policy_approvals(project_id);
CREATE INDEX IF NOT EXISTS idx_policy_approvals_version ON public.policy_approvals(policy_version);
CREATE INDEX IF NOT EXISTS idx_policy_approvals_fingerprint ON public.policy_approvals(policy_content_hash);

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

CREATE TABLE IF NOT EXISTS public.champion_promotions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    candidate_model_version_id UUID NOT NULL REFERENCES public.model_versions(id) ON DELETE CASCADE,
    prior_champion_version_id UUID REFERENCES public.model_versions(id) ON DELETE SET NULL,
    action_type TEXT NOT NULL CHECK (action_type IN ('PROMOTION', 'ROLLBACK')),
    evidence_fingerprint TEXT,
    promoted_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'APPLIED' CHECK (status IN ('APPLIED', 'REVERTED', 'FAILED')),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    idempotency_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_champion_promotions_project ON public.champion_promotions(project_id);
CREATE INDEX IF NOT EXISTS idx_champion_promotions_candidate ON public.champion_promotions(candidate_model_version_id);
CREATE INDEX IF NOT EXISTS idx_champion_promotions_prior ON public.champion_promotions(prior_champion_version_id);
CREATE INDEX IF NOT EXISTS idx_champion_promotions_created ON public.champion_promotions(created_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_champion_promotions_idempotency ON public.champion_promotions(project_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

-- Atomic Champion Swap & Audit RPC Function (Stage 4.3.4)
CREATE OR REPLACE FUNCTION public.atomic_swap_champion_rpc(
    p_project_id UUID,
    p_candidate_model_version_id UUID,
    p_expected_current_champion_version_id UUID,
    p_action_type TEXT DEFAULT 'PROMOTION',
    p_reason TEXT DEFAULT '',
    p_promoted_by UUID DEFAULT NULL,
    p_evidence_fingerprint TEXT DEFAULT NULL,
    p_metadata JSONB DEFAULT '{}'::jsonb,
    p_idempotency_key TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_project_exists UUID;
    v_incumb_rec RECORD;
    v_cand_rec RECORD;
    v_existing_promo RECORD;
    v_demoted_count INT;
    v_promoted_count INT;
    v_champ_count INT;
    v_promotion_id UUID;
    v_now TIMESTAMPTZ := clock_timestamp();
BEGIN
    IF p_action_type NOT IN ('PROMOTION', 'ROLLBACK') THEN
        RAISE EXCEPTION 'INVALID_ACTION_TYPE: Action type must be PROMOTION or ROLLBACK, received %', p_action_type
            USING ERRCODE = 'check_violation';
    END IF;

    IF p_idempotency_key IS NOT NULL AND btrim(p_idempotency_key) <> '' THEN
        SELECT id, candidate_model_version_id, prior_champion_version_id, action_type, created_at, status
        INTO v_existing_promo
        FROM public.champion_promotions
        WHERE project_id = p_project_id AND idempotency_key = btrim(p_idempotency_key);

        IF FOUND THEN
            IF v_existing_promo.candidate_model_version_id = p_candidate_model_version_id
               AND v_existing_promo.action_type = p_action_type
               AND v_existing_promo.status = 'APPLIED' THEN
                RETURN jsonb_build_object(
                    'status', 'REPLAY',
                    'promotion_id', v_existing_promo.id,
                    'project_id', p_project_id,
                    'action_type', v_existing_promo.action_type,
                    'candidate_model_version_id', v_existing_promo.candidate_model_version_id,
                    'prior_champion_version_id', v_existing_promo.prior_champion_version_id,
                    'promoted_at', v_existing_promo.created_at,
                    'idempotency_key', p_idempotency_key,
                    'message', 'Idempotent replay: operation already successfully applied.'
                );
            ELSE
                RAISE EXCEPTION 'IDEMPOTENCY_CONFLICT: Idempotency key % already used with conflicting parameters', p_idempotency_key
                    USING ERRCODE = 'unique_violation';
            END IF;
        END IF;
    END IF;

    IF p_candidate_model_version_id = p_expected_current_champion_version_id THEN
        RAISE EXCEPTION 'SELF_SWAP_REJECTED: Candidate % is identical to expected incumbent %', 
            p_candidate_model_version_id, p_expected_current_champion_version_id
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    SELECT id INTO v_project_exists
    FROM public.projects
    WHERE id = p_project_id
    FOR UPDATE;

    IF v_project_exists IS NULL THEN
        RAISE EXCEPTION 'PROJECT_NOT_FOUND: Project % does not exist', p_project_id
            USING ERRCODE = 'no_data_found';
    END IF;

    SELECT id, status, is_champion, project_id
    INTO v_incumb_rec
    FROM public.model_versions
    WHERE project_id = p_project_id AND is_champion = true
    FOR UPDATE;

    IF v_incumb_rec.id IS NULL THEN
        RAISE EXCEPTION 'NO_ACTIVE_CHAMPION: Project % has no active champion model', p_project_id
            USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;

    IF v_incumb_rec.id <> p_expected_current_champion_version_id THEN
        RAISE EXCEPTION 'STALE_CHAMPION_ERROR: Expected champion % does not match active champion %', 
            p_expected_current_champion_version_id, v_incumb_rec.id
            USING ERRCODE = 'serialization_failure';
    END IF;

    SELECT id, status, is_champion, project_id
    INTO v_cand_rec
    FROM public.model_versions
    WHERE id = p_candidate_model_version_id
    FOR UPDATE;

    IF v_cand_rec.id IS NULL THEN
        RAISE EXCEPTION 'CANDIDATE_NOT_FOUND: Candidate model version % does not exist', p_candidate_model_version_id
            USING ERRCODE = 'no_data_found';
    END IF;

    IF v_cand_rec.project_id <> p_project_id THEN
        RAISE EXCEPTION 'PROJECT_MISMATCH: Candidate % belongs to project %, not %', 
            p_candidate_model_version_id, v_cand_rec.project_id, p_project_id
            USING ERRCODE = 'check_violation';
    END IF;

    IF v_cand_rec.is_champion = true THEN
        RAISE EXCEPTION 'ALREADY_CHAMPION: Candidate % is already the active champion', p_candidate_model_version_id
            USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;

    IF v_cand_rec.status = 'rejected' THEN
        RAISE EXCEPTION 'CANDIDATE_REJECTED: Candidate % was rejected by validation gate and cannot be promoted', p_candidate_model_version_id
            USING ERRCODE = 'object_not_in_prerequisite_state';
    END IF;

    UPDATE public.model_versions
    SET is_champion = false,
        status = 'archived',
        updated_at = v_now
    WHERE id = p_expected_current_champion_version_id
      AND project_id = p_project_id
      AND is_champion = true;

    GET DIAGNOSTICS v_demoted_count = ROW_COUNT;
    IF v_demoted_count <> 1 THEN
        RAISE EXCEPTION 'CONCURRENT_MODIFICATION: Failed demoting incumbent %, affected rows = %', 
            p_expected_current_champion_version_id, v_demoted_count
            USING ERRCODE = 'serialization_failure';
    END IF;

    UPDATE public.model_versions
    SET is_champion = true,
        status = 'active',
        updated_at = v_now
    WHERE id = p_candidate_model_version_id
      AND project_id = p_project_id
      AND is_champion = false;

    GET DIAGNOSTICS v_promoted_count = ROW_COUNT;
    IF v_promoted_count <> 1 THEN
        RAISE EXCEPTION 'CONCURRENT_MODIFICATION: Failed promoting candidate %, affected rows = %', 
            p_candidate_model_version_id, v_promoted_count
            USING ERRCODE = 'serialization_failure';
    END IF;

    SELECT count(*) INTO v_champ_count
    FROM public.model_versions
    WHERE project_id = p_project_id AND is_champion = true;

    IF v_champ_count <> 1 THEN
        RAISE EXCEPTION 'INVARIANT_VIOLATION: Expected exactly 1 champion for project %, found %', 
            p_project_id, v_champ_count
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    INSERT INTO public.champion_promotions (
        project_id,
        candidate_model_version_id,
        prior_champion_version_id,
        action_type,
        reason,
        promoted_by,
        evidence_fingerprint,
        status,
        metadata,
        idempotency_key,
        created_at
    ) VALUES (
        p_project_id,
        p_candidate_model_version_id,
        p_expected_current_champion_version_id,
        p_action_type,
        btrim(p_reason),
        p_promoted_by,
        p_evidence_fingerprint,
        'APPLIED',
        COALESCE(p_metadata, '{}'::jsonb),
        CASE WHEN p_idempotency_key IS NOT NULL AND btrim(p_idempotency_key) <> '' 
             THEN btrim(p_idempotency_key) ELSE NULL END,
        v_now
    )
    RETURNING id INTO v_promotion_id;

    RETURN jsonb_build_object(
        'status', 'SUCCESS',
        'promotion_id', v_promotion_id,
        'project_id', p_project_id,
        'action_type', p_action_type,
        'candidate_model_version_id', p_candidate_model_version_id,
        'prior_champion_version_id', p_expected_current_champion_version_id,
        'promoted_at', v_now,
        'promoted_by', p_promoted_by,
        'evidence_fingerprint', p_evidence_fingerprint,
        'reason', btrim(p_reason),
        'idempotency_key', p_idempotency_key
    );
END;
$$;

REVOKE ALL ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) FROM anon;
REVOKE ALL ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) FROM authenticated;

GRANT EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) TO postgres;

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

-- Security: only the backend (secret / service_role key, which bypasses RLS) talks to the database.
-- RLS is enabled with no policies, and the public roles get no table or RPC access.
-- 1. Row Level Security on every AMDA table. No policies are created: anon and authenticated get no rows,
--    while service_role (the backend) is unaffected.
DO $$
DECLARE
  t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'profiles', 'projects', 'project_members', 'datasets', 'dataset_versions', 'data_profiles', 'models',
    'model_versions', 'monitoring_windows', 'drift_reports', 'feature_drift_scores', 'performance_reports',
    'reference_states', 'monitoring_runs', 'policy_decisions', 'adaptation_executions', 'candidate_validations',
    'policy_approvals', 'adaptation_audit_events', 'champion_promotions', 'workflow_runs', 'workflow_step_logs',
    'xai_explanations', 'research_experiments'
  ] LOOP
    IF to_regclass('public.' || t) IS NOT NULL THEN
      EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
      EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon, authenticated', t);
      EXECUTE format('GRANT ALL ON TABLE public.%I TO service_role', t);
    ELSE
      RAISE NOTICE 'Skipped missing table public.% (run 20261029_sync_with_backend.sql first)', t;
    END IF;
  END LOOP;
END $$;

-- 2. The atomic champion swap may only be called by the backend.
DO $$
BEGIN
  IF to_regprocedure('public.atomic_swap_champion_rpc(uuid, uuid, uuid, text, text, uuid, text, jsonb, text)') IS NOT NULL THEN
    REVOKE EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(uuid, uuid, uuid, text, text, uuid, text, jsonb, text) FROM PUBLIC, anon, authenticated;
    GRANT EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(uuid, uuid, uuid, text, text, uuid, text, jsonb, text) TO service_role;
  ELSE
    RAISE NOTICE 'atomic_swap_champion_rpc not found (run 20261029_sync_with_backend.sql first)';
  END IF;
END $$;

-- 3. Tables, sequences and functions created later in schema public are not opened to the public roles by default.
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;

