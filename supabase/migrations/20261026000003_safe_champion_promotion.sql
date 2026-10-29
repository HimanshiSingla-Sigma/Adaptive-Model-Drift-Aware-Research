-- ==============================================================================
-- AMDA Migration: 20261026000003_safe_champion_promotion.sql
-- Description: Schema extensions for Stage 4.3 Safe Champion Promotion and Rollback Workflow
-- ==============================================================================

-- 0. Ensure project_members exists for multi-tenant RLS policies (DEF-MIG-01)
CREATE TABLE IF NOT EXISTS public.project_members (
    project_id UUID NOT NULL REFERENCES public.projects(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'editor', 'viewer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_project_members_user ON public.project_members(user_id);
ALTER TABLE public.project_members ENABLE ROW LEVEL SECURITY;

-- 1. Ensure project_id on model_versions for project-scoped partial index
ALTER TABLE public.model_versions 
ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES public.projects(id) ON DELETE CASCADE;

-- Backfill project_id from models table where null
UPDATE public.model_versions mv
SET project_id = m.project_id
FROM public.models m
WHERE mv.model_id = m.id AND mv.project_id IS NULL;

-- 2. Enforce the mathematical invariant: at most one champion per project at the database engine level
CREATE UNIQUE INDEX IF NOT EXISTS uq_one_champion_per_project 
ON public.model_versions(project_id) 
WHERE is_champion = true;

-- 3. Create champion_promotions table for immutable promotion and rollback lineage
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
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_champion_promotions_project ON public.champion_promotions(project_id);
CREATE INDEX IF NOT EXISTS idx_champion_promotions_candidate ON public.champion_promotions(candidate_model_version_id);
CREATE INDEX IF NOT EXISTS idx_champion_promotions_prior ON public.champion_promotions(prior_champion_version_id);
CREATE INDEX IF NOT EXISTS idx_champion_promotions_created ON public.champion_promotions(created_at);

-- 4. Enable Row Level Security Policies
ALTER TABLE public.champion_promotions ENABLE ROW LEVEL SECURITY;

DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE tablename = 'champion_promotions' AND policyname = 'Access champion promotions for project members'
    ) THEN
        CREATE POLICY "Access champion promotions for project members" ON public.champion_promotions
            FOR ALL USING (
                EXISTS (
                    SELECT 1 FROM public.projects p
                    WHERE p.id = public.champion_promotions.project_id AND (
                        p.owner_id = auth.uid() OR
                        EXISTS (SELECT 1 FROM public.project_members pm WHERE pm.project_id = p.id AND pm.user_id = auth.uid())
                    )
                )
            );
    END IF;
END $$;
