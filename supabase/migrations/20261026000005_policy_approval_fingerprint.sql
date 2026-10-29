-- ==============================================================================
-- AMDA Migration: 20261026000005_policy_approval_fingerprint.sql
-- Description: Structured policy approvals and exact configuration fingerprint binding
-- Stage: 4.3.6 Remediation (DEF-AUDIT-03)
-- ==============================================================================

-- 1. Create policy_approvals table for structured policy approvals with exact content fingerprint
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

-- Partial unique index ensuring at most one active approval per (project, policy_version, policy_content_hash)
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_policy_approval 
ON public.policy_approvals(project_id, policy_version, policy_content_hash) 
WHERE status = 'approved';

CREATE INDEX IF NOT EXISTS idx_policy_approvals_project ON public.policy_approvals(project_id);
CREATE INDEX IF NOT EXISTS idx_policy_approvals_version ON public.policy_approvals(policy_version);
CREATE INDEX IF NOT EXISTS idx_policy_approvals_fingerprint ON public.policy_approvals(policy_content_hash);

-- 2. Ensure candidate_validations has explicit columns for policy_version and policy_content_hash
ALTER TABLE public.candidate_validations 
ADD COLUMN IF NOT EXISTS policy_version TEXT;

ALTER TABLE public.candidate_validations 
ADD COLUMN IF NOT EXISTS policy_content_hash TEXT;

-- 3. Enable Row Level Security Policies
ALTER TABLE public.policy_approvals ENABLE ROW LEVEL SECURITY;

DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'policy_approvals' AND policyname = 'Access policy approvals for project members'
    ) THEN
        CREATE POLICY "Access policy approvals for project members" ON public.policy_approvals
            FOR ALL USING (
                EXISTS (
                    SELECT 1 FROM public.projects p
                    WHERE p.id = public.policy_approvals.project_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
                    )
                )
            );
    END IF;
END $$;
