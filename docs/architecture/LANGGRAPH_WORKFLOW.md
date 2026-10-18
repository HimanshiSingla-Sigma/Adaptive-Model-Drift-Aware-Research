# AMDA — LANGGRAPH ORCHESTRATION & AGENTIC WORKFLOW SPECIFICATION

**Document Version:** 1.0.0  
**Phase:** 1 (Architecture & System Design)  
**Date:** October 18, 2026  

---

## 1. LangGraph StateGraph Architecture

```mermaid
flowchart TD
    Start([START]) --> LoadContext[Node: Load Context & Incumbent]
    LoadContext --> ValidateData[Node: Validate Ingested Data]
    ValidateData --> RouteValid{Data Quality Valid?}
    
    RouteValid -- Invalid --> LogError[Node: Log Quality Failure]
    LogError --> PersistSkip[Node: Persist SKIP Decision]
    
    RouteValid -- Valid --> CalcDrift[Node: Calculate Multi-Metric Drift]
    CalcDrift --> EvalPerf[Node: Evaluate Predictive Performance]
    EvalPerf --> LoadPolicy[Node: Load Immutable Policy]
    LoadPolicy --> EvalPolicy[Node: Evaluate Deterministic Policy]
    
    EvalPolicy --> RouteAction{Deterministic Action}
    
    RouteAction -- SKIP --> PersistSkip
    RouteAction -- REUSE --> ExecReuse[Node: Compatibility Gate & Load Concept]
    RouteAction -- UPDATE --> ExecUpdate[Node: Validate Incremental & partial_fit]
    RouteAction -- RETRAIN --> ExecRetrain[Node: Execute Training Pipeline]
    
    ExecReuse --> ValidateCand[Node: Validate Candidate on Holdout]
    ExecUpdate --> ValidateCand
    ExecRetrain --> ValidateCand
    
    ValidateCand --> RoutePassed{Candidate Passed?}
    RoutePassed -- Failed --> RejectCand[Node: Record Candidate Rejection]
    RoutePassed -- Passed --> CheckApproval{Approval Required?}
    
    CheckApproval -- Yes --> RequestApproval[Node: Submit Approval Request]
    RequestApproval --> AwaitHuman[Node: Check Approval Status]
    AwaitHuman -- Rejected --> RejectCand
    AwaitHuman -- Approved --> PromoteCand[Node: Promote Active Model]
    CheckApproval -- No --> PromoteCand
    
    PersistSkip --> GenXAI[Node: Generate XAI Evidence]
    RejectCand --> GenXAI
    PromoteCand --> GenXAI
    
    GenXAI --> GroqSummary[Node: Groq Natural Language Explanation]
    GroqSummary --> PersistResults[Node: Persist Workflow State & Lineage]
    PersistResults --> End([END])
```

---

## 2. Typed State Schema (`AgentState`)

```python
class AgentState(TypedDict):
    run_id: str
    project_id: str
    dataset_version_id: str
    model_version_id: str
    reference_window_id: str
    current_window_id: str
    
    # Ingestion & Quality
    data_quality_valid: bool
    data_quality_report: Dict[str, Any]
    sample_count: int
    
    # Mathematical Evidence
    drift_metrics: Dict[str, Any]
    aggregate_severity: float
    severity_category: str
    labels_available: bool
    performance_metrics: Optional[Dict[str, float]]
    performance_degradation: Optional[Dict[str, float]]
    
    # Policy Evaluation
    policy_variant: str
    policy_version_id: str
    selected_action: Literal["RETRAIN", "UPDATE", "REUSE", "SKIP"]
    utility_scores: Dict[str, float]
    feasible_actions: List[str]
    rejection_reasons: Dict[str, str]
    decision_reason: str
    
    # Execution & Candidate Validation
    execution_status: str
    candidate_model_version_id: Optional[str]
    candidate_validation_passed: bool
    approval_required: bool
    approval_status: str
    
    # Explanations & Tracing
    xai_payload: Dict[str, Any]
    natural_language_summary: Optional[str]
    groq_model_used: Optional[str]
    error_summary: Optional[str]
```

---

## 3. Strict Groq Boundaries & Deterministic Fallback

### Boundary Constraints:
1. **Numerical Non-Authority:** Groq does not calculate drift metrics, p-values, performance scores, or utility values.
2. **Deterministic Precedence:** If Groq suggests an action different from the deterministic policy, the system **strictly ignores** the suggestion and logs an audit mismatch.
3. **Graceful Outage Fallback:** If Groq API call fails or times out:
   - The workflow continues uninterrupted.
   - The deterministic policy decision is executed and persisted.
   - A standardized template-based fallback explanation is generated:
     ```text
     [Deterministic Summary]: Drift severity S = {severity:.4f} evaluated under policy {variant}.
     Selected action: {action} because {decision_reason}.
     ```
   - Provider is recorded as `deterministic_fallback`.
