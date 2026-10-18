# AMDA — DATABASE SCHEMA SPECIFICATION & ENTITY RELATIONSHIPS

**Document Version:** 1.0.0  
**Target Persistence:** Supabase PostgreSQL 15  
**Migration Path:** `supabase/migrations/`  

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    PROFILES ||--o{ PROJECTS : owns
    PROFILES ||--o{ PROJECT_MEMBERS : participates
    PROJECTS ||--o{ PROJECT_MEMBERS : includes
    PROJECTS ||--o{ DATASETS : contains
    DATASETS ||--o{ DATASET_VERSIONS : versions
    PROJECTS ||--o{ EXPERIMENTS : conducts
    DATASET_VERSIONS ||--o{ EXPERIMENTS : trains_on
    EXPERIMENTS ||--o{ EXPERIMENT_RUNS : executes
    PROJECTS ||--o{ MODEL_VERSIONS : registers
    EXPERIMENT_RUNS ||--o{ MODEL_VERSIONS : produces
    DATASET_VERSIONS ||--o{ MODEL_VERSIONS : based_on
    MODEL_VERSIONS ||--o{ MODEL_VERSIONS : parent_lineage

    PROJECTS ||--o{ MONITORING_WINDOWS : tracks
    MODEL_VERSIONS ||--o{ MONITORING_WINDOWS : monitors
    DATASET_VERSIONS ||--o{ MONITORING_WINDOWS : window_source
    MONITORING_WINDOWS ||--o{ DRIFT_RESULTS : computes
    MONITORING_WINDOWS ||--o{ PERFORMANCE_RESULTS : computes
    MODEL_VERSIONS ||--o{ PERFORMANCE_RESULTS : evaluated_for

    PROJECTS ||--o{ POLICY_VERSIONS : configures
    PROJECTS ||--o{ ADAPTATION_DECISIONS : records
    MODEL_VERSIONS ||--o{ ADAPTATION_DECISIONS : incumbent_for
    MONITORING_WINDOWS ||--o{ ADAPTATION_DECISIONS : evidence_for
    POLICY_VERSIONS ||--o{ ADAPTATION_DECISIONS : governed_by

    ADAPTATION_DECISIONS ||--o{ ADAPTATION_EXECUTIONS : triggers
    ADAPTATION_EXECUTIONS ||--o{ CANDIDATE_VALIDATIONS : validates
    MODEL_VERSIONS ||--o{ CANDIDATE_VALIDATIONS : candidate
    MODEL_VERSIONS ||--o{ CANDIDATE_VALIDATIONS : baseline
    ADAPTATION_DECISIONS ||--o{ APPROVAL_REQUESTS : requires
    ADAPTATION_EXECUTIONS ||--o{ APPROVAL_REQUESTS : gates

    PROJECTS ||--o{ EXPLANATIONS : generates
    MODEL_VERSIONS ||--o{ EXPLANATIONS : explains
    ADAPTATION_DECISIONS ||--o{ EXPLANATIONS : explains_decision

    PROJECTS ||--o{ WORKFLOW_RUNS : orchestrates
    ADAPTATION_DECISIONS ||--o{ WORKFLOW_RUNS : traced_for
    WORKFLOW_RUNS ||--o{ WORKFLOW_NODE_RUNS : contains

    PROJECTS ||--o{ AUDIT_EVENTS : logs

    PROJECTS ||--o{ RESEARCH_EXPERIMENTS : defines
    RESEARCH_EXPERIMENTS ||--o{ RESEARCH_RUN_RECORDS : plans_and_tracks
    RESEARCH_EXPERIMENTS ||--o{ RESEARCH_RESULT_TABLES : produces
    RESEARCH_EXPERIMENTS ||--o{ RESEARCH_ANALYSIS_RUNS : analyzes
```

---

## 2. Table Specifications Summary (24 Entities)

### Migration 1: Core Schema (`20261018000001_core_schema.sql`)
1. **`profiles`**: User metadata linked 1-to-1 with Supabase `auth.users(id)`.
2. **`projects`**: Top-level workspace boundaries with owner and project-specific settings.
3. **`project_members`**: Multi-tenant authorization table mapping users to roles (`owner`, `editor`, `viewer`).
4. **`datasets`**: Logical dataset identifiers within projects.
5. **`dataset_versions`**: Immutable dataset snapshots with SHA-256 content hashes, row counts, and schema JSON.
6. **`experiments`**: Supervised training experiment configurations linked to dataset versions.
7. **`experiment_runs`**: Atomic model-training runs recording seed, parameters, metrics, and MLflow run ID.
8. **`model_versions`**: Registered model artifacts, preprocessing pipelines, metrics, signatures, and parent-child lineage.

### Migration 2: Monitoring & Policy (`20261018000002_monitoring_and_policy.sql`)
9. **`monitoring_windows`**: Reference, current, and validation data windows with timestamps and schema hashes.
10. **`drift_results`**: Feature-level and aggregate drift evidence (KS, Wasserstein-1, JS, PSI, p-values).
11. **`performance_results`**: Predictive metrics (Accuracy, F1, AUC, MAE, RMSE) and degradation $\Delta_t$ when labels are available.
12. **`policy_versions`**: Versioned, immutable AMDA adaptation policy configurations and parameter hashes.
13. **`adaptation_decisions`**: Authoritative record of deterministic policy decisions (`RETRAIN`, `UPDATE`, `REUSE`, `SKIP`) with evidence snapshots and utility calculations.
14. **`adaptation_executions`**: Operational execution log with unique idempotency keys, execution statuses, and candidate model links.
15. **`candidate_validations`**: Pre-promotion holdout validation comparisons between candidate and active incumbent.
16. **`approval_requests`**: Human-in-the-loop review workflow for high-safety or regulated deployment gates.

### Migration 3: Orchestration & Audit (`20261018000003_orchestration_and_audit.sql`)
17. **`explanations`**: SHAP feature importance, permutation importances, error analyses, and natural language decision summaries.
18. **`workflow_runs`**: LangGraph execution sessions, thread identifiers, and final state summaries.
19. **`workflow_node_runs`**: Individual node traces within the LangGraph execution graph with input/output summaries.
20. **`audit_events`**: Immutable append-only operational audit log. Updates and deletions are strictly blocked via RLS.

### Migration 4: Research Result Tables (`20261018000004_research_tables.sql`)
21. **`research_experiments`**: Versioned research experiment matrix definitions (e.g., Reachability, 560-run matrix).
22. **`research_run_records`**: Comprehensive ledger of every planned run, recording status (`planned`, `running`, `completed`, `failed`, `skipped`).
23. **`research_result_tables`**: Metadata, column schemas, and generated JSON data for scientific publication tables (Tables 0–12).
24. **`research_analysis_runs`**: Execution log of statistical aggregation, Friedman tests, and Wilcoxon post-hoc comparisons.

---

## 3. Row-Level Security (RLS) & Authorization Matrix

| Table Category | SELECT | INSERT | UPDATE | DELETE |
|---|---|---|---|---|
| **Projects & Members** | Project Members | Authenticated Users | Project Owners | Project Owners |
| **Datasets & Models** | Project Members | Editors & Owners | Editors & Owners | Owners |
| **Decisions & Executions** | Project Members | Backend Service / Editors | Backend Service / Editors | Prohibited |
| **Audit Events** | Project Members | Authenticated Actors | **PROHIBITED** | **PROHIBITED** |
| **Research Tables** | Project Members | Editors & Owners | Editors & Owners | Owners |
