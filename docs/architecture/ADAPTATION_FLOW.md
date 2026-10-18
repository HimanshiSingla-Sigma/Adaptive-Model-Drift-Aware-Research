# AMDA — ADAPTATION POLICY, VALIDATION & PROMOTION SPECIFICATION

**Document Version:** 1.0.0  
**Phase:** 1 (Architecture & System Design)  
**Date:** October 18, 2026  

---

## 1. Action Decision & Execution State Machine

```mermaid
stateDiagram-v2
    [*] --> EvidenceEvaluation
    
    EvidenceEvaluation --> DecisionMade: Evaluate Conditions & Utility
    
    state DecisionMade {
        [*] --> SelectAction
        SelectAction --> ActionSKIP: Low Drift / Stable
        SelectAction --> ActionREUSE: Concept Recurrence
        SelectAction --> ActionUPDATE: Moderate Drift & Incremental Model
        SelectAction --> ActionRETRAIN: High Drift / Degradation
    }
    
    ActionSKIP --> DecisionPersisted: Keep Incumbent Unchanged
    
    ActionREUSE --> CompatibilityGate
    CompatibilityGate --> ReuseRejected: Schema / Preprocessing Mismatch
    CompatibilityGate --> CandidateValidation: Compatibility Verified
    
    ActionUPDATE --> UpdateCompatibilityCheck
    UpdateCompatibilityCheck --> UpdateRejected: Model Cannot partial_fit
    UpdateCompatibilityCheck --> CandidateValidation: Incremental Update Executed
    
    ActionRETRAIN --> CandidateValidation: Full Retrain Pipeline Executed
    
    ReuseRejected --> DecisionPersisted: Retain Incumbent & Log Reason
    UpdateRejected --> FallbackRetrain: Attempt Full Retrain If Permitted
    FallbackRetrain --> CandidateValidation
    
    CandidateValidation --> ValidationFailed: Gain < delta_margin
    ValidationFailed --> DecisionPersisted: Candidate Rejected
    
    CandidateValidation --> ValidationPassed: Gain >= delta_margin
    ValidationPassed --> ApprovalCheck: Review Policy
    
    ApprovalCheck --> PendingApproval: Human Review Required
    PendingApproval --> ModelPromoted: Approved
    PendingApproval --> DecisionPersisted: Rejected by Reviewer
    
    ApprovalCheck --> ModelPromoted: Auto-Promotion Allowed
    
    ModelPromoted --> ActiveDeployment: Register in Registry
    ActiveDeployment --> DecisionPersisted
    
    ActiveDeployment --> RollbackTriggered: Critical Runtime Error
    RollbackTriggered --> PreviousIncumbentRestored: Rollback to Parent Version
    PreviousIncumbentRestored --> DecisionPersisted
    
    DecisionPersisted --> [*]
```

---

## 2. Compatibility Gate for Model Reuse

Before any historical model from a previous recurring concept can be loaded as a candidate for `REUSE`, it must satisfy the 5-point **Compatibility Gate**:

```text
Compatibility Gate Checklist:
1. Feature Name Invariance: Incoming window column names == historical model feature names.
2. Data Type Compatibility: Numerical and categorical column types match exactly.
3. Feature Order Invariance: Coordinate order matches model input tensor expectations.
4. Preprocessor Pipeline Signature: Compatible scaler parameters and categorical encoder vocabulary.
5. Task & Class Label Consistency: Matching target classes, label encodings, and output probability dimensions.
```

If any check fails, the candidate is flagged with `REUSE_COMPATIBILITY_FAILURE`, and the policy engine rejects the reuse candidate and falls back to `RETRAIN` or `SKIP`.

---

## 3. Incremental Learning Gate for Model Update

`UPDATE` executes `partial_fit()` on the current incumbent. Because tree ensembles (e.g. `RandomForestClassifier`, `XGBClassifier`) do not support native online updates without rebuilding tree topologies, `UPDATE` is strictly gated:

```python
def check_update_compatibility(model: Any) -> bool:
    """Verifies whether an estimator supports genuine incremental updates."""
    has_partial_fit = hasattr(model, "partial_fit") and callable(getattr(model, "partial_fit"))
    # Disallow pseudo-updates on ensembles that do not preserve prior learning
    disallowed_types = ("RandomForestClassifier", "XGBClassifier", "DecisionTreeClassifier")
    if model.__class__.__name__ in disallowed_types:
        return False
    return has_partial_fit
```

If an incumbent does not support `partial_fit()`, the policy engine rejects `UPDATE`, documents `INCREMENTAL_LEARNING_NOT_SUPPORTED`, and evaluates `RETRAIN`.
