-- ==============================================================================
-- AMDA Migration: 20261026000004_atomic_champion_swap_rpc.sql
-- Description: Genuinely atomic PostgreSQL RPC for Champion Demotion,
--              Candidate Promotion, and Audit Lineage Insertion (Stage 4.3.4).
-- ==============================================================================

-- 1. Prerequisites: Idempotency support and model_versions lifecycle timestamp (DEF-MIG-02)
ALTER TABLE public.model_versions 
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

ALTER TABLE public.champion_promotions 
ADD COLUMN IF NOT EXISTS idempotency_key TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_champion_promotions_idempotency 
ON public.champion_promotions(project_id, idempotency_key) 
WHERE idempotency_key IS NOT NULL;

-- 2. Atomic Champion Swap & Audit RPC Function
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
    -- -------------------------------------------------------------------------
    -- Step 1: Validate Action Type
    -- -------------------------------------------------------------------------
    IF p_action_type NOT IN ('PROMOTION', 'ROLLBACK') THEN
        RAISE EXCEPTION 'INVALID_ACTION_TYPE: Action type must be PROMOTION or ROLLBACK, received %', p_action_type
            USING ERRCODE = 'check_violation';
    END IF;

    -- -------------------------------------------------------------------------
    -- Step 2: Idempotent Replay Check
    -- -------------------------------------------------------------------------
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

    -- -------------------------------------------------------------------------
    -- Step 3: Reject Self-Promotion / Self-Rollback
    -- -------------------------------------------------------------------------
    IF p_candidate_model_version_id = p_expected_current_champion_version_id THEN
        RAISE EXCEPTION 'SELF_SWAP_REJECTED: Candidate % is identical to expected incumbent %', 
            p_candidate_model_version_id, p_expected_current_champion_version_id
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    -- -------------------------------------------------------------------------
    -- Step 4: Serialize Concurrent Swaps on Project (Row Lock)
    -- -------------------------------------------------------------------------
    SELECT id INTO v_project_exists
    FROM public.projects
    WHERE id = p_project_id
    FOR UPDATE;

    IF v_project_exists IS NULL THEN
        RAISE EXCEPTION 'PROJECT_NOT_FOUND: Project % does not exist', p_project_id
            USING ERRCODE = 'no_data_found';
    END IF;

    -- -------------------------------------------------------------------------
    -- Step 5: Verify Active Incumbent Champion (Optimistic CAS Lock)
    -- -------------------------------------------------------------------------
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

    -- -------------------------------------------------------------------------
    -- Step 6: Verify Target Candidate Eligibility
    -- -------------------------------------------------------------------------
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

    -- -------------------------------------------------------------------------
    -- Step 7: Atomic Champion Swap
    -- Demote incumbent first to prevent violating unique index uq_one_champion_per_project
    -- -------------------------------------------------------------------------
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

    -- -------------------------------------------------------------------------
    -- Step 8: Verify Mathematical Exact-One Champion Invariant
    -- -------------------------------------------------------------------------
    SELECT count(*) INTO v_champ_count
    FROM public.model_versions
    WHERE project_id = p_project_id AND is_champion = true;

    IF v_champ_count <> 1 THEN
        RAISE EXCEPTION 'INVARIANT_VIOLATION: Expected exactly 1 champion for project %, found %', 
            p_project_id, v_champ_count
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    -- -------------------------------------------------------------------------
    -- Step 9: Insert Audit Record in the Same Transaction
    -- -------------------------------------------------------------------------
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

    -- -------------------------------------------------------------------------
    -- Step 10: Return Structured Success Payload
    -- -------------------------------------------------------------------------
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

-- 3. Restrict Execution Privileges
REVOKE ALL ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) FROM anon;
REVOKE ALL ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) FROM authenticated;

GRANT EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.atomic_swap_champion_rpc(UUID, UUID, UUID, TEXT, TEXT, UUID, TEXT, JSONB, TEXT) TO postgres;
