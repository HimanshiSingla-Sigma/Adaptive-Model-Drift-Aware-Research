"""Operational Model Adaptation Decision API Endpoints (Stage 4.1)."""

from __future__ import annotations
from fastapi import APIRouter, HTTPException, Depends, status
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

from ..security import AuthUser, get_current_user, verify_project_ownership
from ...services.adaptation_decision_service import adaptation_decision_service, OperationalDecisionResult
from ...services.adaptation_execution_service import adaptation_execution_service
from ...services.champion_lifecycle_service import champion_lifecycle_service

router = APIRouter(prefix="/adaptation", tags=["Adaptation Decisions & Execution"])


class EvaluateDecisionRequest(BaseModel):
    project_id: str
    monitoring_run_id: str
    policy_version: str = "amda_policy_v1.1"
    # Recorded for audit; under protocol v1.1 RETRAIN always requires labelled batch rows
    unsupervised_drift_retrain: bool = False
    # None = policy default (frozen min_sample_size = 50 labelled rows)
    min_retrain_samples: Optional[int] = Field(None, ge=1)


@router.post("/decide", response_model=Dict[str, Any])
def evaluate_adaptation_decision(
    req: EvaluateDecisionRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Deterministically evaluates operational adaptation action (REUSE, UPDATE, RETRAIN, SKIP).
    
    Consumes authoritative backend monitoring evidence. Never retrains or promotes models in Stage 4.1.
    """
    res = adaptation_decision_service.evaluate_decision(
        project_id=req.project_id,
        user=user,
        monitoring_run_id=req.monitoring_run_id,
        policy_version=req.policy_version,
        unsupervised_drift_retrain=req.unsupervised_drift_retrain,
        min_retrain_samples=req.min_retrain_samples,
    )
    return res.to_dict()


@router.get("/projects/{project_id}/decisions", response_model=List[Dict[str, Any]])
def list_project_adaptation_decisions(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Retrieves all persisted adaptation decisions scoped strictly to authorized project."""
    return adaptation_decision_service.list_project_decisions(project_id, user)


@router.get("/decisions/{decision_id}", response_model=Dict[str, Any])
def get_adaptation_decision_details(
    decision_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves details of a single adaptation decision with tenant ownership verification."""
    return adaptation_decision_service.get_decision_details(decision_id, user)


@router.post("/decisions/{decision_id}/explain", response_model=Dict[str, Any])
def explain_adaptation_decision(
    decision_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Synthesizes human-readable operational explanation of an already computed, immutable decision."""
    dec = adaptation_decision_service.get_decision_details(decision_id, user)
    action = dec.get("selected_action", "SKIP")
    reason = dec.get("decision_reason", "")
    reason_codes = dec.get("reason_codes", [])
    snap = dec.get("evidence_snapshot", {})

    explanation = (
        f"AMDA Decision Engine evaluated action [{action}] with reason code(s): {', '.join(reason_codes)}. "
        f"Summary: {reason}. "
        f"Evidence: Distribution Severity S={snap.get('distribution_severity', 0.0):.4f}, "
        f"Max Missingness Delta Δ={snap.get('max_missingness_delta', 0.0) * 100:.1f}%, "
        f"Supervised Labels Available: {snap.get('labels_available', False)}, "
        f"Performance Degradation: {snap.get('max_performance_degradation', 0.0):.4f}. "
        f"Execution Status: {dec.get('execution_status', 'NOT_EXECUTED')} (Stage 4.1 Recommendation Only)."
    )

    return {
        "decision_id": decision_id,
        "selected_action": action,
        "explanation": explanation,
        "evidence_snapshot": snap,
        "execution_status": dec.get("execution_status", "NOT_EXECUTED"),
    }


# ==============================================================================
# STAGE 4.2: SAFE ADAPTATION EXECUTION & APPROVAL ENDPOINTS
# ==============================================================================

class ApproveRecommendationRequest(BaseModel):
    expected_fingerprint: str = Field(
        ...,
        min_length=1,
        description="Mandatory evidence fingerprint to verify decision freshness and prevent stale approvals.",
    )
    review_notes: Optional[str] = None


class RejectRecommendationRequest(BaseModel):
    rejection_reason: str
    expected_fingerprint: Optional[str] = None


class StartExecutionRequest(BaseModel):
    execution_id: str


class CancelExecutionRequest(BaseModel):
    execution_id: str


class PromoteCandidateRequest(BaseModel):
    project_id: str
    candidate_model_version_id: str
    expected_current_champion_version_id: str
    expected_evidence_fingerprint: str
    promotion_reason: str


class RollbackChampionRequest(BaseModel):
    project_id: str
    target_model_version_id: str
    expected_current_champion_version_id: str
    rollback_reason: str


@router.get("/decisions/{decision_id}/plan", response_model=Dict[str, Any])
def get_execution_plan(
    decision_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Inspects execution plan and pre-conditions for an adaptation recommendation."""
    return adaptation_execution_service.get_execution_plan(decision_id, user)


@router.post("/decisions/{decision_id}/approve", response_model=Dict[str, Any])
def approve_recommendation(
    decision_id: str,
    req: ApproveRecommendationRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Explicitly authorizes an adaptation recommendation for execution."""
    return adaptation_execution_service.approve_recommendation(
        decision_id=decision_id,
        user=user,
        expected_fingerprint=req.expected_fingerprint,
        review_notes=req.review_notes,
    )


@router.post("/decisions/{decision_id}/reject", response_model=Dict[str, Any])
def reject_recommendation(
    decision_id: str,
    req: RejectRecommendationRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Rejects an adaptation recommendation with a documented rationale."""
    return adaptation_execution_service.reject_recommendation(
        decision_id=decision_id,
        user=user,
        rejection_reason=req.rejection_reason,
        expected_fingerprint=req.expected_fingerprint,
    )


@router.post("/executions/start", response_model=Dict[str, Any])
def start_execution_job(
    req: StartExecutionRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Executes an authorized adaptation job safely without automatic champion promotion."""
    return adaptation_execution_service.start_execution_job(req.execution_id, user)


@router.get("/executions/{execution_id}", response_model=Dict[str, Any])
def get_execution_job(
    execution_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Retrieves execution job status, validation results, and metrics."""
    return adaptation_execution_service.get_execution_job(execution_id, user)


@router.get("/projects/{project_id}/executions", response_model=List[Dict[str, Any]])
def list_project_executions(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Lists all adaptation execution jobs for an authorized project."""
    return adaptation_execution_service.list_project_executions(project_id, user)


@router.post("/executions/{execution_id}/cancel", response_model=Dict[str, Any])
def cancel_execution_job(
    execution_id: str,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Cancels a pending or queued adaptation execution job."""
    return adaptation_execution_service.cancel_execution_job(execution_id, user)


# ==============================================================================
# Champion Promotion & Rollback Lifecycle (Stage 4.3)
# ==============================================================================

@router.post("/models/promote", response_model=Dict[str, Any])
def promote_candidate_to_champion(
    req: PromoteCandidateRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Explicitly promotes an authorized, validated candidate to active champion."""
    return champion_lifecycle_service.promote_candidate(
        project_id=req.project_id,
        candidate_model_version_id=req.candidate_model_version_id,
        expected_current_champion_version_id=req.expected_current_champion_version_id,
        expected_evidence_fingerprint=req.expected_evidence_fingerprint,
        user=user,
        promotion_reason=req.promotion_reason,
    )


@router.post("/models/rollback", response_model=Dict[str, Any])
def rollback_champion(
    req: RollbackChampionRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Rolls back project champion to a previously verified, known-good model version."""
    return champion_lifecycle_service.rollback_champion(
        project_id=req.project_id,
        target_model_version_id=req.target_model_version_id,
        expected_current_champion_version_id=req.expected_current_champion_version_id,
        user=user,
        rollback_reason=req.rollback_reason,
    )


@router.get("/projects/{project_id}/champion/history", response_model=List[Dict[str, Any]])
def get_champion_history(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Retrieves timeline of champion promotions and rollbacks for authorized project."""
    return champion_lifecycle_service.get_champion_history(project_id, user)


class ApproveEvaluationPolicyRequest(BaseModel):
    policy_version: str = Field(..., description="Evaluation policy version to approve (e.g. multi_metric_v1)")
    policy_content_hash: Optional[str] = Field(None, description="Exact configuration fingerprint (SHA-256[:16])")


class RevokeEvaluationPolicyRequest(BaseModel):
    policy_version: str = Field(..., description="Evaluation policy version to revoke")
    policy_content_hash: Optional[str] = Field(None, description="Exact configuration fingerprint to revoke")


@router.post("/projects/{project_id}/policies/approve", response_model=Dict[str, Any])
def approve_evaluation_policy_for_project(
    project_id: str,
    req: ApproveEvaluationPolicyRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Authorizes an evaluation policy version and fingerprint for a project (Admin/Owner only)."""
    return champion_lifecycle_service.approve_evaluation_policy_for_project(
        project_id=project_id,
        policy_version=req.policy_version,
        user=user,
        policy_content_hash=req.policy_content_hash,
    )


@router.post("/projects/{project_id}/policies/revoke", response_model=Dict[str, Any])
def revoke_evaluation_policy_for_project(
    project_id: str,
    req: RevokeEvaluationPolicyRequest,
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Revokes an evaluation policy version and fingerprint for a project (Admin/Owner only)."""
    return champion_lifecycle_service.revoke_evaluation_policy_for_project(
        project_id=project_id,
        policy_version=req.policy_version,
        user=user,
        policy_content_hash=req.policy_content_hash,
    )


@router.get("/projects/{project_id}/policies/approved", response_model=List[str])
def get_approved_evaluation_policies(
    project_id: str,
    user: AuthUser = Depends(get_current_user),
) -> List[str]:
    """Lists all approved evaluation policies for an authorized project."""
    verify_project_ownership(project_id, user, required_role="viewer")
    return champion_lifecycle_service.get_approved_evaluation_policies(project_id)



