"""Policy Evidence, Decision, and Execution Data Structures."""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, List, Optional
from .actions import AdaptationAction


@dataclass
class EvidenceObject:
    """Structured, immutable evidence object E_t passed to deterministic policy engine."""
    # Data Quality & Sampling
    data_quality_valid: bool
    sample_count: int
    min_sample_threshold: int = 50
    min_update_threshold: int = 30

    # Drift & Distributional Evidence
    drift_severity: float = 0.0
    severity_category: str = "low" # 'low', 'moderate', 'high'
    top_drifting_features: List[Dict[str, Any]] = field(default_factory=list)

    # Performance Evidence (Only when labels exist)
    labels_available: bool = False
    performance_degradation: float = 0.0 # Positive indicates drop in score
    current_performance: Optional[Dict[str, float]] = None
    baseline_performance: Optional[Dict[str, float]] = None

    # Model Staleness
    staleness_score: float = 0.0
    windows_since_training: int = 0

    # Model Capabilities
    model_type: str = "Unknown"
    supports_incremental_update: bool = False

    # Historical Concept Match
    has_compatible_historical_concept: bool = False
    historical_concept_id: Optional[str] = None
    historical_concept_similarity: float = 0.0

    # Resource & Cost Budget
    budget_allows_retraining: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PolicyDecision:
    """Authoritative deterministic adaptation decision output."""
    selected_action: AdaptationAction
    policy_variant: str
    decision_reason: str
    utility_scores: Dict[str, float]
    feasible_actions: List[str]
    rejected_reasons: Dict[str, str]
    evidence_snapshot: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "selected_action": str(self.selected_action),
            "policy_variant": self.policy_variant,
            "decision_reason": self.decision_reason,
            "utility_scores": {k: round(v, 4) for k, v in self.utility_scores.items()},
            "feasible_actions": self.feasible_actions,
            "rejected_reasons": self.rejected_reasons,
            "evidence_snapshot": self.evidence_snapshot,
        }


@dataclass
class ExecutionResult:
    """Outcome of executing a permitted adaptation action."""
    action: AdaptationAction
    success: bool
    candidate_model_id: Optional[str] = None
    validation_passed: bool = False
    validation_metrics: Dict[str, Any] = field(default_factory=dict)
    rejection_reasons: List[str] = field(default_factory=list)
    promoted: bool = False
    error_summary: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": str(self.action),
            "success": self.success,
            "candidate_model_id": self.candidate_model_id,
            "validation_passed": self.validation_passed,
            "validation_metrics": self.validation_metrics,
            "rejection_reasons": self.rejection_reasons,
            "promoted": self.promoted,
            "error_summary": self.error_summary,
        }
