# AMDA — Complete Application Technical & Mathematical Specification

**Document Title:** AMDA Complete Application Technical and Mathematical Specification  
**Document Identifier:** `AMDA-SPEC-2026-v1.0`  
**System Name:** Adaptive Model Drift-Aware Autonomous MLOps Platform (AMDA)  
**Authors:** AMDA Systems Engineering, Security, and ML Platform Team  
**Verification Target:** Local PostgreSQL 16.15 Baseline, `LocalMemoryStore`, `ModelRegistry` Filesystem  
**Status:** Canonical Reference Specification  
**Date:** October 27, 2026  

---

## Table of Contents

1. [Full Application Architecture and End-to-End User Workflow](#1-full-application-architecture-and-end-to-end-user-workflow)
2. [Technology Stack, Libraries, and Source Locations](#2-technology-stack-libraries-and-source-locations)
3. [Dataset Ingestion, Preprocessing, Supervised Training, and Registry Lifecycle](#3-dataset-ingestion-preprocessing-supervised-training-and-registry-lifecycle)
4. [Mathematical Monitoring Framework](#4-mathematical-monitoring-framework)
5. [The Deterministic Adaptation Engine (Algorithm 1)](#5-the-deterministic-adaptation-engine-algorithm-1)
6. [Worked Decision Examples](#6-worked-decision-examples)
7. [Candidate Evaluation, Policy Fingerprints, Approval, and CAS Promotion](#7-candidate-evaluation-policy-fingerprints-approval-and-cas-promotion)
8. [Security, Authentication, RBAC, and Persistence Boundaries](#8-security-authentication-rbac-and-persistence-boundaries)
9. [Research Protocol, Frozen Artifacts, and Benchmark Evidence](#9-research-protocol-frozen-artifacts-and-benchmark-evidence)
10. [System Architecture and Interaction Diagrams (Mermaid)](#10-system-architecture-and-interaction-diagrams-mermaid)
11. [Prioritized Implementation Gaps and Highest-Priority Next Step](#11-prioritized-implementation-gaps-and-highest-priority-next-step)

---

## 1. Full Application Architecture and End-to-End User Workflow

AMDA is a dataset-agnostic, research-grade autonomous MLOps platform engineered to continuously monitor multidimensional feature drift, evaluate predictive performance degradation, execute deterministic adaptation policies (Algorithm 1), orchestrate validation through a 9-node agentic graph, generate Explainable AI (XAI) feature attributions, enforce single-source cryptographic policy approval gates, and manage atomic model champion lifecycle transitions.

```mermaid
flowchart TD
    subgraph Client Layer
        Browser[Browser Client / React 19 UI]
        APIClient[Automated Client / SDK]
    end

    subgraph Presentation & Routing Layer
        FastAPIApp["FastAPI 1.0 (src/amda/api/app.py)"]
        StaticRouter["Static SPA Server (/dashboard, /assets)"]
        APIRouters["API v1 Routers (/auth, /projects, /datasets, /models, etc.)"]
    end

    subgraph Security & Access Control
        AuthEngine["Security Core (src/amda/api/security.py)"]
        RBACGate["Multi-Tenant Isolation & Role Checker"]
    end

    subgraph Core Analytical & Decision Engines
        DriftEngine["Mathematical Drift Engine (src/amda/monitoring/)"]
        PolicyEngine["Deterministic Adaptation Engine (src/amda/policy/)"]
        EvaluationGate["Multi-Metric Policy Gate (src/amda/services/candidate_evaluation_policy.py)"]
        LifecycleService["Champion Lifecycle Service (src/amda/services/champion_lifecycle_service.py)"]
        AgentGraph["LangGraph 9-Node Orchestrator (src/amda/orchestration/)"]
    end

    subgraph Hybrid Persistence Layer
        LocalStore[("LocalMemoryStore (src/amda/persistence/client.py)")]
        ModelDisk[("Durable Model Registry (artifacts/models/)")]
        PostgresBaseline[("Local PostgreSQL 16.15 Schema (supabase/migrations/)")]
        SupabaseCloud[("Supabase Cloud PostgREST (Optional External)")]
    end

    Browser --> StaticRouter
    Browser --> APIRouters
    APIClient --> APIRouters
    StaticRouter --> FastAPIApp
    APIRouters --> FastAPIApp

    FastAPIApp --> AuthEngine
    AuthEngine --> RBACGate

    RBACGate --> DriftEngine
    RBACGate --> PolicyEngine
    RBACGate --> EvaluationGate
    RBACGate --> LifecycleService
    RBACGate --> AgentGraph

    LifecycleService --> LocalStore
    LifecycleService --> ModelDisk
    PolicyEngine --> LocalStore
    DriftEngine --> LocalStore
```

### End-to-End User Workflow

1. **User Authentication & Session Initialization:**
   The user submits credentials via `POST /api/v1/auth/signup` or `POST /api/v1/auth/login` ([`src/amda/api/routes/auth.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/auth.py#L43-L174)). Passwords are encrypted with PBKDF2-HMAC-SHA256 (100,000 iterations). An HMAC-SHA256 JWT access token is returned. The user's default workspace is automatically provisioned and retrieved via `GET /api/v1/auth/me`.

2. **Multi-Tenant Workspace Provisioning:**
   The user creates or accesses an isolated project workspace via `POST /api/v1/projects` ([`src/amda/api/routes/projects.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/projects.py#L44-L48)). The authenticated user's ID is stored as `owner_id`. All subsequent actions (datasets, models, monitoring, decisions) are strictly isolated by `project_id`.

3. **Dataset Ingestion & Cryptographic Profiling:**
   Tabular CSV data is ingested via streaming multipart upload at `POST /api/v1/datasets/upload` ([`src/amda/api/routes/datasets.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/datasets.py#L66-L226)). The file is stored under `data/uploads/<project_id>/<file_id>`, an immutable SHA-256 content hash is computed, the schema and dtypes are inferred, missing values and cardinalities are calculated, and a cached profile is persisted into `data_profiles`.

4. **Supervised Model Training & Model Packaging:**
   The user or automated studio trains candidate models via `POST /api/v1/automl/run-pipeline` ([`src/amda/api/routes/automl.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/automl.py#L202-L350)). Feature transformations (`StandardScaler`, missing value imputation) and estimators (`RandomForestClassifier`, `SGDClassifier`) are fitted. Artifacts (`model.joblib`, `preprocessor.joblib`, `metadata.json`) are written by [`ModelRegistry`](file:///Users/himanshi/Desktop/amda_research/src/amda/models/registry.py#L33-L125) to `artifacts/models/<model_name>/v<version>/` and recorded in `registry_manifest.json`.

5. **Reference State Formulation:**
   The initial baseline window ($W_0$) is designated as the reference state. Baseline performance metrics ($M_{\mathrm{base}}$) and reference feature distributions ($X_{\mathrm{ref}}$) are stored in the persistence store.

6. **Continuous Mathematical Drift & Performance Monitoring:**
   As streaming production batches ($W_t$) arrive, `POST /api/v1/monitoring/drift` ([`src/amda/api/routes/monitoring.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/monitoring.py#L36-L76)) evaluates the current window against $W_0$. It computes two-sample Kolmogorov-Smirnov statistics ($d_{\mathrm{KS}}$), asymptotic $p$-values, normalized Wasserstein-1 distances ($d_{\mathrm{W}}$), Jensen-Shannon divergences ($d_{\mathrm{JS}}$), Population Stability Indexes (PSI), and composite drift severity ($S$). If ground truth labels $y_t$ are present, relative degradation $\Delta M$ is computed; otherwise, performance degradation is marked `UNAVAILABLE` without crashing.

7. **Authoritative Deterministic Policy Evaluation (Algorithm 1):**
   The user or monitoring worker calls `POST /api/v1/adaptation/decide` ([`src/amda/api/routes/adaptation.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/adaptation.py#L24-L42)). [`AMDAEngine`](file:///Users/himanshi/Desktop/amda_research/src/amda/policy/engine.py#L13-L200) evaluates the structured evidence vector $E_t$ against pre-defined utility gates. The engine outputs exactly one binding recommendation: `REUSE`, `UPDATE`, `RETRAIN`, or `SKIP`. The decision is recommendation-only; no retraining or weight modification is executed during decision evaluation.

8. **Single-Source Policy Approval Gating:**
   Before any candidate model can be promoted to active champion, the project administrator or owner must explicitly approve the candidate evaluation policy via `POST /api/v1/adaptation/projects/{id}/policies/approve` ([`src/amda/api/routes/adaptation.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/adaptation.py#L263-L276)). The system verifies that the policy version matches registered catalog versions and that the configuration fingerprint exactly matches the canonical SHA-256 hash `e1225fee0ebfff7b`. This approval is recorded authoritatively in `public.policy_approvals`.

9. **Candidate Holdout Validation:**
   When a retrained or updated candidate is proposed, [`MultiMetricEvaluationPolicy`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/candidate_evaluation_policy.py#L180-L310) performs a head-to-head comparison on identical holdout data between the candidate and active incumbent. The candidate must satisfy:
   - Primary metric gain: $\Delta \text{Macro-F1} \ge \delta_{\mathrm{margin}} = +0.0100$.
   - Paired empirical bootstrap uncertainty: $\text{CI}_{0.95, \mathrm{lower}} > 0.0$.
   - Accuracy guardrail: $\Delta \text{Acc} \ge -0.0100$.
   - Per-class recall floor: $\Delta R_k \ge -0.0300$ for all classes $k$.
   - Macro-precision guardrail: $\Delta P \ge -0.0300$.

10. **Atomic Compare-And-Swap (CAS) Promotion & Lineage Tracking:**
    The authorized operator triggers `POST /api/v1/adaptation/models/promote` ([`src/amda/api/routes/adaptation.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/adaptation.py#L213-L227)). [`ChampionLifecycleService`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/champion_lifecycle_service.py#L262-L606) validates pre-flight artifact readability on disk, verifies the active policy approval record, confirms evidence fingerprint binding, and invokes [`atomic_swap_champion`](file:///Users/himanshi/Desktop/amda_research/src/amda/persistence/client.py#L107-L215). In a single serialized transaction, the prior champion is archived, the candidate is set to active champion, timestamps advance, and an immutable audit record is appended to `champion_promotions`.

11. **Rollback & Historical Auditing:**
    If operational instability occurs, `POST /api/v1/adaptation/models/rollback` executes an inverse atomic swap to a verified prior champion. The complete timeline of swaps is queryable via `GET /api/v1/adaptation/projects/{id}/champion/history`.

---

## 2. Technology Stack, Libraries, and Source Locations

All technologies, libraries, their specific system roles, and concrete source code references are detailed below:

| Technology / Library | Version Constraint | System Role | Primary Source-Code Locations |
|:---|:---|:---|:---|
| **Python** | `>=3.10` (Runtime: `3.14.7`) | Core application language, typed backend execution | All backend modules under `src/amda/` |
| **FastAPI** | `>=0.104.0` | Central REST API framework, dependency injection, OpenAPI documentation | [`src/amda/api/app.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/app.py#L84-L158), [`src/amda/api/routes/`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/) |
| **Uvicorn** | `>=0.24.0` | High-performance ASGI web server hosting FastAPI | Entrypoint CLI execution; `amda.api.app:app` |
| **Starlette** | Bundled with FastAPI | Request routing, static files mount, exception handlers, TestClient | [`src/amda/api/app.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/app.py#L9-L10), [`tests/integration/test_final_local_smoke_test.py`](file:///Users/himanshi/Desktop/amda_research/tests/integration/test_final_local_smoke_test.py#L27) |
| **Pydantic** | `>=2.5.0` | Request/response data validation, strict data contracts, configuration models | [`src/amda/policy/models.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/policy/models.py), [`src/amda/api/security.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/security.py#L31-L40), [`src/amda/services/adaptation_decision_service.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/adaptation_decision_service.py#L36-L50) |
| **NumPy** | `>=1.24.0` | Vectorized numerical computing, bootstrap resampling, histogram binning | [`src/amda/monitoring/drift_metrics.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/drift_metrics.py#L42-L198), [`src/amda/services/candidate_evaluation_policy.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/candidate_evaluation_policy.py#L125-L175) |
| **SciPy** | `>=1.10.0` | Statistical tests: `stats.ks_2samp`, `stats.wasserstein_distance`, `jensenshannon` | [`src/amda/monitoring/drift_metrics.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/drift_metrics.py#L9-L10,L63,L85,L134) |
| **Scikit-Learn** | `>=1.3.0` | Estimators (`RandomForestClassifier`, `SGDClassifier`), metrics (`f1_score`, `accuracy_score`), preprocessing | [`src/amda/agents/automl_tools.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/agents/automl_tools.py#L10-L40), [`src/amda/models/training.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/models/training.py) |
| **Joblib** | `>=1.3.0` | High-efficiency object serialization for trained pipelines and preprocessors | [`src/amda/models/registry.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/models/registry.py#L9,L118,L183), [`src/amda/api/routes/orchestration.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/orchestration.py#L11) |
| **Pandas** | `>=2.0.0` | Tabular data manipulation, CSV ingestion, column profiling | [`src/amda/data/profiling.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/data/profiling.py), [`src/amda/api/routes/datasets.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/datasets.py#L9,L129-L160) |
| **PyYAML** | `>=6.0.1` | Immutable research experiment protocol and configuration deserialization | [`src/amda/config/loader.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/config/loader.py#L1-L80) |
| **MLflow** | `>=2.9.0` | Experiment metadata logging, parameter tracking, metrics visualization | [`src/amda/integrations/mlflow.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/integrations/mlflow.py#L1-L115) |
| **LangGraph** | `>=0.0.15` | Multi-node state machine orchestration coordinating agentic workflows | [`src/amda/orchestration/workflow.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/orchestration/workflow.py#L1-L150), [`src/amda/orchestration/nodes.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/orchestration/nodes.py) |
| **LangChain Groq** | `>=0.0.1` | LLaMA-3.3-70B evidence synthesis and explanation with deterministic fallback | [`src/amda/orchestration/groq_client.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/orchestration/groq_client.py#L1-L90) |
| **SHAP** | `>=0.44.0` | TreeSHAP local feature attributions, permutation importance with variance | [`src/amda/xai/explainer.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/xai/explainer.py#L1-L120) |
| **Supabase-py** | `>=2.0.0` | PostgREST client used for hosted Supabase PostgreSQL cloud persistence | [`src/amda/persistence/client.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/persistence/client.py#L227-L251) |
| **React** | `^19.2.8` | Client SPA library for interactive dashboard presentation | [`frontend/src/App.tsx`](file:///Users/himanshi/Desktop/amda_research/frontend/src/App.tsx), [`frontend/src/components/`](file:///Users/himanshi/Desktop/amda_research/frontend/src/components/) |
| **TypeScript** | `~6.0.2` | Strongly-typed client interface definitions | [`frontend/src/types/index.ts`](file:///Users/himanshi/Desktop/amda_research/frontend/src/types/index.ts) |
| **Vite** | `^8.3.0` | Frontend module bundler and production compiler (`frontend/dist/`) | [`frontend/vite.config.ts`](file:///Users/himanshi/Desktop/amda_research/frontend/vite.config.ts) |
| **Lucide React** | `^1.59.0` | Scientific and operational UI iconography | React component tabs under `frontend/src/components/` |

---

## 3. Dataset Ingestion, Preprocessing, Supervised Training, and Registry Lifecycle

### Ingestion Pipeline and Provenance Verification
Ingestion is performed by [`upload_dataset_to_project`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/datasets.py#L66-L226).
1. **Sanitization:** File paths are validated against `UPLOADS_BASE_DIR` using `is_relative_to` to prevent directory traversal attacks.
2. **Streaming Hash Calculation:** An immutable SHA-256 digest is generated via 64 KiB chunked hashing:
   ```python
   hasher = hashlib.sha256()
   with open(file_path, "rb") as f:
       for b in iter(lambda: f.read(65536), b""):
           hasher.update(b)
   file_sha256 = hasher.hexdigest()
   ```
3. **Data Profiling:** [`profile_dataset`](file:///Users/himanshi/Desktop/amda_research/src/amda/data/profiling.py) calculates row counts, column counts, missing values per column, distinct values, and statistical summaries (mean, std, min, max, quartiles), storing results in `data_profiles`.

### Preprocessing Architecture
Tabular preprocessing is encapsulated in [`TabularPreprocessor`](file:///Users/himanshi/Desktop/amda_research/src/amda/agents/automl_tools.py#L15-L85):
- **Numeric Pipeline:** Imputes missing values using median (or mean) strategy, followed by `StandardScaler` standard normal normalization:
  $$x_{\mathrm{scaled}} = \frac{x - \mu}{\sigma + \epsilon}$$
- **Categorical Pipeline:** One-hot encodes nominal variables with `handle_unknown='ignore'`.
- **Fit vs. Transform Boundary:** The preprocessor is fitted strictly on the reference or training split ($X_{\mathrm{train}}$) and serialized alongside the model to prevent data leakage during subsequent inference.

### Supervised AutoML Training
AutoML is coordinated by [`run_automl_multi_agent_pipeline`](file:///Users/himanshi/Desktop/amda_research/src/amda/agents/automl_pipeline.py#L35-L160):
- **Model Support:**
  - *Tree Ensemble:* `RandomForestClassifier(n_estimators=100, random_state=seed, n_jobs=-1)`
  - *Gradient Boosting:* `GradientBoostingClassifier(random_state=seed)`
  - *Online Incremental:* `SGDClassifier(loss='log_loss', random_state=seed)`
- **Cross-Validation & Splitting:** Stratified split (default 80/20 train/test). Metrics computed on validation holdout include Macro-F1, Accuracy, Precision, Recall, and ROC-AUC.

### Artifact Packaging and Model Registry
Model serialization is governed by [`ModelRegistry`](file:///Users/himanshi/Desktop/amda_research/src/amda/models/registry.py#L33-L188):
1. **Directory Structure:**
   ```
   artifacts/models/
   ├── registry_manifest.json
   └── <model_name>/
       └── v<version>/
           ├── model.joblib
           ├── preprocessor.joblib
           └── metadata.json
   ```
2. **Metadata Contract ([`RegisteredModel`](file:///Users/himanshi/Desktop/amda_research/src/amda/models/registry.py#L13-L31)):**
   Records `model_id`, `model_name`, `version_number`, `model_type`, `task_type`, `artifact_path`, `preprocessor_path`, `metrics`, `feature_schema`, `status` (`'candidate'`, `'active'`, `'archived'`, `'rejected'`), `parent_version_id`, `project_id`, and `created_at`.
3. **Registry Manifest Synchronization:** `registry_manifest.json` acts as the durable local catalog. On application restart, `_load_manifest()` re-instantiates all models directly from disk.

---

## 4. Mathematical Monitoring Framework

Continuous monitoring evaluates differences between reference distribution $P_{\mathrm{ref}}(X)$ and production window $P_{\mathrm{cur}}(X)$ across each continuous feature $j \in \{1, \dots, D\}$.

### 1. Two-Sample Kolmogorov-Smirnov Test ($d_{\mathrm{KS}}$)
Implements [`kolmogorov_smirnov_statistic`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/drift_metrics.py#L42-L68):
- **Empirical Cumulative Distribution Functions (ECDF):**
  $$F_{\mathrm{ref}, j}(x) = \frac{1}{N_{\mathrm{ref}}} \sum_{i=1}^{N_{\mathrm{ref}}} \mathbb{I}(X_{i, j}^{\mathrm{ref}} \le x), \quad F_{\mathrm{cur}, j}(x) = \frac{1}{N_{\mathrm{cur}}} \sum_{i=1}^{N_{\mathrm{cur}}} \mathbb{I}(X_{i, j}^{\mathrm{cur}} \le x)$$
- **Test Statistic:**
  $$d_{\mathrm{KS}, j} = \sup_{x \in \mathbb{R}} \left| F_{\mathrm{ref}, j}(x) - F_{\mathrm{cur}, j}(x) \right|$$
- **Asymptotic $p$-value:** Calculated via `scipy.stats.ks_2samp(ref, cur)`. Feature drift is flagged when $p_j < \alpha_{\mathrm{ks}} = 0.05$. Constant features are protected against NaN division.

### 2. Empirical Normalized Wasserstein-1 Distance ($d_{\mathrm{W}}$)
Implements [`wasserstein_1_distance`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/drift_metrics.py#L71-L107):
- **Earth Mover's Distance:**
  $$\mathcal{W}_1(P_{\mathrm{ref}}, P_{\mathrm{cur}}) = \int_{-\infty}^{\infty} \left| F_{\mathrm{ref}, j}(x) - F_{\mathrm{cur}, j}(x) \right| dx$$
- **Range Normalization:** To ensure scale invariance and bounding in $[0, 1]$, AMDA normalizes by the pooled empirical range:
  $$d_{\mathrm{W}, j} = \min\left(1.0, \frac{\mathcal{W}_1(P_{\mathrm{ref}}, P_{\mathrm{cur}})}{\max(X_{\mathrm{pooled}, j}) - \min(X_{\mathrm{pooled}, j}) + \epsilon}\right)$$
  where $\epsilon = 10^{-7}$. If pooled range $< \epsilon$, $d_{\mathrm{W}, j} = 0.0$.

### 3. Bounded Jensen-Shannon Divergence ($d_{\mathrm{JS}}$)
Implements [`jensen_shannon_divergence`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/drift_metrics.py#L110-L147):
- **Empirical Probability Distributions:** Constructed over $B = 10$ uniform histogram bins spanning $[\min(X_{\mathrm{pooled}, j}), \max(X_{\mathrm{pooled}, j})]$.
- **Laplace Additive Smoothing:** $\tilde{p}_b = \frac{C_{\mathrm{ref}, b} + \delta}{\sum_k (C_{\mathrm{ref}, k} + \delta)}$ where $\delta = 10^{-7}$.
- **Symmetric Formulation:** With midpoint distribution $M = \frac{1}{2}(P + Q)$:
  $$d_{\mathrm{JS}}(P \parallel Q) = \sqrt{\frac{D_{\mathrm{KL}}(P \parallel M) + D_{\mathrm{KL}}(Q \parallel M)}{2}}$$
  where $D_{\mathrm{KL}}(P \parallel M) = \sum_{b=1}^B P(b) \log_2 \left(\frac{P(b)}{M(b)}\right)$. Bounded strictly in $[0, 1]$.

### 4. Population Stability Index (PSI)
Implements [`population_stability_index`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/drift_metrics.py#L150-L184):
- **Quantile Binning:** Bins are established from empirical quantiles of the reference distribution ($q_0, q_{10}, \dots, q_{100}$).
- **Formula:**
  $$\mathrm{PSI}_j = \sum_{b=1}^B \left( \hat{q}_b - \hat{p}_b \right) \cdot \ln\left( \frac{\hat{q}_b}{\hat{p}_b} \right)$$
  where $\hat{p}_b, \hat{q}_b$ are proportions of reference and current samples in bin $b$, smoothed by $\delta = 10^{-4}$.
- **Thresholds:** $\mathrm{PSI} < 0.10$ indicates stable distribution; $\mathrm{PSI} \ge 0.10$ flags operational shift.

### 5. Composite Drift Severity Metric ($S$)
Implements [`calculate_drift_severity`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/severity.py#L32-L85) after Shakhovska & Pukach (2025):
- **Per-Feature Severity:**
  $$s_j = \alpha \cdot d_{\mathrm{KS}, j} + \beta \cdot d_{\mathrm{W}, j} + \gamma \cdot d_{\mathrm{JS}, j}$$
  with canonical weights $\alpha = 0.40, \beta = 0.30, \gamma = 0.30$ ($\alpha + \beta + \gamma = 1.0$).
- **Aggregate Window Severity:**
  $$S = \frac{\sum_{j=1}^D w_j \cdot s_j}{\sum_{j=1}^D w_j}$$
  where $w_j = 1.0$ by default or set to TreeSHAP feature importance.
- **Categorization Boundaries:**
  $$\text{Category}(S) = \begin{cases} 
  \text{LOW}, & S < \theta_1 = 0.05 \\ 
  \text{MODERATE}, & \theta_1 \le S < \theta_2 = 0.10 \\ 
  \text{HIGH}, & S \ge \theta_2 = 0.10 
  \end{cases}$$

### 6. Relative Predictive Performance Degradation ($\Delta M$)
Implements [`calculate_performance_degradation`](file:///Users/himanshi/Desktop/amda_research/src/amda/monitoring/performance_metrics.py#L32-L60):
- **Higher-is-Better Metrics (Macro-F1, Accuracy, ROC-AUC):**
  $$\Delta M = \frac{M_{\mathrm{base}} - M_t}{|M_{\mathrm{base}}| + \epsilon}$$
- **Lower-is-Better Metrics (Log-Loss, MAE, RMSE):**
  $$\Delta L = \frac{L_t - L_{\mathrm{base}}}{|L_{\mathrm{base}}| + \epsilon}$$
- A positive degradation value ($\Delta > 0$) strictly represents performance deterioration.

---

## 5. The Deterministic Adaptation Engine (Algorithm 1)

The deterministic adaptation policy engine ([`AMDAEngine`](file:///Users/himanshi/Desktop/amda_research/src/amda/policy/engine.py#L13-L200)) evaluates structured operational evidence $E_t$ against a multi-gate utility framework. The LLM is never part of the adaptation decision loop.

### Structured Evidence Input ($E_t$)
Defined by [`EvidenceObject`](file:///Users/himanshi/Desktop/amda_research/src/amda/policy/models.py#L10-L45):
- `drift_severity`: float ($S \in [0, 1]$)
- `performance_degradation`: float ($\Delta M \in \mathbb{R}$)
- `labels_available`: bool
- `data_quality_valid`: bool
- `sample_count`: int
- `min_sample_threshold`: int (default: 50)
- `min_update_threshold`: int (default: 30)
- `supports_incremental_update`: bool (True for `SGDClassifier`; False for `RandomForestClassifier`)
- `has_compatible_historical_concept`: bool
- `historical_concept_similarity`: float ($\in [0, 1]$)
- `budget_allows_retraining`: bool
- `staleness_score`: float ($\in [0, 1]$)
- `model_type`: str

### Action Feasibility Logic
Encapsulated in [`get_feasible_actions`](file:///Users/himanshi/Desktop/amda_research/src/amda/policy/conditions.py#L10-L40):
1. `SKIP`: Unconditionally feasible.
2. `RETRAIN`: Requires `budget_allows_retraining == True` and `sample_count >= min_sample_threshold`.
3. `UPDATE`: Requires `supports_incremental_update == True`, `sample_count >= min_update_threshold`, and `labels_available == True`.
4. `REUSE`: Requires `has_compatible_historical_concept == True`.

### Multi-Criteria Utility Formulation
Encapsulated in [`calculate_action_utilities`](file:///Users/himanshi/Desktop/amda_research/src/amda/policy/utility.py#L10-L65):
$$U(a \mid E_t) = \text{Expected Gain}(a) - \lambda_{\mathrm{cost}} \cdot \text{Cost}(a)$$
Canonical cost parameters: $c_{\mathrm{retrain}} = 1.00$, $c_{\mathrm{update}} = 0.30$, $c_{\mathrm{reuse}} = 0.10$, $c_{\mathrm{skip}} = 0.00$, $c_{\mathrm{stale}} = 0.20$, with tradeoff weight $\lambda_{\mathrm{cost}} = 0.50$:

- **Retrain Utility:**
  $$U(\text{RETRAIN}) = \max\left(\frac{S}{\theta_2}, \frac{\Delta M}{\tau_{\mathrm{perf\_severe}}}\right) - \lambda_{\mathrm{cost}} \cdot c_{\mathrm{retrain}}$$
  where $\tau_{\mathrm{perf\_severe}} = 0.10$.
- **Update Utility (if feasible):**
  $$U(\text{UPDATE}) = \min\left(\frac{S}{\theta_1}, 2.0\right) - \lambda_{\mathrm{cost}} \cdot c_{\mathrm{update}}$$
  *(If infeasible, $U(\text{UPDATE}) = -999.0$.)*
- **Reuse Utility (if feasible):**
  $$U(\text{REUSE}) = \left(\frac{\mathrm{Sim}_{\mathrm{hist}}}{0.85}\right) - \lambda_{\mathrm{cost}} \cdot c_{\mathrm{reuse}}$$
  *(If infeasible, $U(\text{REUSE}) = -999.0$.)*
- **Skip Utility:**
  $$U(\text{SKIP}) = -\lambda_{\mathrm{cost}} \cdot (c_{\mathrm{stale}} \cdot \text{Staleness})$$

### Precedence Hierarchy (Algorithm 1)

```mermaid
flowchart TD
    Start([Evaluate Evidence E_t]) --> G1{"Gate 1: Data Quality & Sample Size<br>valid == True AND N >= N_min?"}
    G1 -- No --> A_SKIP1["SKIP<br>(Data invalid or insufficient)"]
    G1 -- Yes --> G2{"Gate 2: Stability Invariance<br>labels == True AND Delta < tau_1 AND S < theta_1?"}
    G2 -- Yes --> A_SKIP2["SKIP<br>(Model stable, drift negligible)"]
    G2 -- No --> G3{"Gate 3: Concept Recurrence<br>Variant != A1 AND compatible concept == True<br>AND U(REUSE) > U(SKIP)?"}
    G3 -- Yes --> A_REUSE["REUSE<br>(Historical concept matched)"]
    G3 -- No --> G4{"Gate 4: Incremental Update<br>(theta_1 <= S < theta_2 OR tau_1 <= Delta < tau_2)<br>AND partial_fit == True AND U(UPDATE) > U(SKIP)?"}
    G4 -- Yes --> A_UPDATE["UPDATE<br>(Incremental learning executed)"]
    G4 -- No --> G5{"Gate 5: Full Retraining<br>(S >= theta_2 OR Delta >= tau_2)<br>AND budget == True AND U(RETRAIN) > U(SKIP)?"}
    G5 -- Yes --> A_RETRAIN["RETRAIN<br>(Full training workflow justified)"]
    G5 -- No --> A_SKIP3["SKIP<br>(Utility did not exceed cost; fallback)"]
```

---

## 6. Worked Decision Examples

### Example 1: Covariate Shift with Invariant Performance $\to$ `SKIP` (Real Fixture)
- **Source:** ELEC2 Benchmark window ($N = 500$, `RandomForestClassifier`).
- **Inputs:**
  - $S = 0.0820$ (Moderate covariate shift, $\theta_1 \le S < \theta_2$)
  - $\Delta M = 0.0120$ (Negligible Macro-F1 degradation, $\Delta M < \tau_{\mathrm{perf\_moderate}} = 0.05$)
  - `labels_available`: True, `sample_count`: 500, `budget_allows_retraining`: True
  - `supports_incremental_update`: False (`RandomForestClassifier`)
- **Evaluation Trace:**
  - Gate 1: $N = 500 \ge 50$, quality valid $\to$ Pass.
  - Gate 2: $\Delta M = 0.012 < 0.05$, but $S = 0.082 \ge 0.05$ $\to$ Fail (does not immediately trigger Gate 2 skip).
  - Gate 3: No historical concept $\to$ Infeasible.
  - Gate 4: `RandomForestClassifier` lacks `partial_fit` $\to$ Rejected by capability gate.
  - Gate 5: $S = 0.082 < \theta_2 = 0.10$ and $\Delta M = 0.012 < \tau_{\mathrm{severe}} = 0.10 \to$ High severity conditions not met.
  - Gate 6: Default fallback $\to$ **`SKIP`**.
- **Result:**
  - `selected_action`: `SKIP`
  - `decision_reason`: "No adaptation action met execution thresholds or expected utility exceeded cost; incumbent retained."

### Example 2: Moderate Drift on Online Model with Ground Truth $\to$ `UPDATE` (Real Fixture)
- **Source:** Continuous grid monitoring batch ($N = 250$, `SGDClassifier`).
- **Inputs:**
  - $S = 0.0750$ (Moderate severity, $0.05 \le S < 0.10$)
  - $\Delta M = 0.0650$ (Moderate degradation, $0.05 \le \Delta M < 0.10$)
  - `labels_available`: True, `sample_count`: 250
  - `supports_incremental_update`: True (`SGDClassifier`)
  - `has_compatible_historical_concept`: False
- **Utilities:**
  - $U(\text{UPDATE}) = \min(0.0750 / 0.05, 2.0) - (0.50 \times 0.30) = 1.50 - 0.15 = 1.35$
  - $U(\text{SKIP}) = -(0.50 \times 0.20 \times 0.0) = 0.0$
- **Evaluation Trace:**
  - Gate 4 condition satisfied: $S$ is moderate, model supports `partial_fit`, labels exist, $U(\text{UPDATE}) = 1.35 > 0.0$.
- **Result:**
  - `selected_action`: `UPDATE`
  - `decision_reason`: "Incremental learning supported on SGDClassifier and justified by moderate drift (S=0.0750)."

### Example 3: Severe Performance Degradation with Tree Ensemble $\to$ `RETRAIN` (Real Fixture)
- **Source:** Abrupt distribution shock batch ($N = 600$, `RandomForestClassifier`).
- **Inputs:**
  - $S = 0.1420$ (High drift severity, $S \ge \theta_2 = 0.10$)
  - $\Delta M = 0.1250$ (Severe degradation, $\Delta M \ge \tau_{\mathrm{perf\_severe}} = 0.10$)
  - `labels_available`: True, `sample_count`: 600, `budget_allows_retraining`: True
  - `supports_incremental_update`: False
- **Utilities:**
  - $U(\text{RETRAIN}) = \max(0.1420 / 0.10, 0.1250 / 0.10) - (0.50 \times 1.00) = 1.42 - 0.50 = 0.92$
  - $U(\text{SKIP}) = 0.0$
- **Evaluation Trace:**
  - Gate 4: UPDATE infeasible (Random Forest).
  - Gate 5: Severe drift ($S \ge 0.10$) and severe performance drop ($\Delta M \ge 0.10$). Feasible and $U(\text{RETRAIN}) = 0.92 > 0.0$.
- **Result:**
  - `selected_action`: `RETRAIN`
  - `decision_reason`: "Full retraining justified by high drift severity (S=0.1420, degradation=0.1250)."

### Example 4: Concept Recurrence Matching Historical Concept $\to$ `REUSE` (Hypothetical Fixture)
- **Source:** Cyclic seasonal demand dataset ($N = 400$, `RandomForestClassifier`).
- **Inputs:**
  - $S = 0.1100$ (High drift severity relative to active champion)
  - `has_compatible_historical_concept`: True
  - `historical_concept_similarity`: $0.9200$ (Similarity $\ge 0.85$ to archived model $M_{\mathrm{hist\_4}}$)
  - `policy_variant`: "A0" (Full AMDA with Reuse enabled)
- **Utilities:**
  - $U(\text{REUSE}) = (0.9200 / 0.85) - (0.50 \times 0.10) = 1.0824 - 0.0500 = 1.0324$
  - $U(\text{SKIP}) = 0.0$
- **Evaluation Trace:**
  - Gate 3: Compatible concept exists, variant allows reuse, $U(\text{REUSE}) = 1.0324 > 0.0$. Evaluated before retraining gate.
- **Result:**
  - `selected_action`: `REUSE`
  - `decision_reason`: "Compatible historical concept matched (Similarity=0.9200 >= 0.85); REUSE maximizes expected utility."

---

## 7. Candidate Evaluation, Policy Fingerprints, Approval, and CAS Promotion

```mermaid
sequenceDiagram
    autonumber
    actor Admin as Workspace Admin / Owner
    participant API as FastAPI REST API
    participant Lifecycle as ChampionLifecycleService
    participant Gate as MultiMetricEvaluationPolicy
    participant Store as LocalMemoryStore / PostgREST
    participant Disk as Filesystem (artifacts/models)

    Admin->>API: POST /adaptation/projects/{pid}/policies/approve (policy_version="multi_metric_v1")
    API->>Lifecycle: approve_evaluation_policy_for_project()
    Lifecycle->>Lifecycle: Verify Canonical Fingerprint ("e1225fee0ebfff7b")
    Lifecycle->>Store: INSERT INTO public.policy_approvals (status='approved')
    Store-->>Lifecycle: OK
    Lifecycle-->>API: 200 OK (Policy Approved)

    Note over Admin,API: Retrained Candidate Model Proposed
    Admin->>Gate: evaluate(y_true, y_cand, y_incumb)
    Gate->>Gate: Vectorized Bootstrap (B=1000)
    Gate->>Gate: Check Delta Macro-F1 >= 0.0100 AND CI_lower > 0.0
    Gate-->>Admin: EvaluationResult(passed=True, evidence_fp="...")

    Admin->>API: POST /adaptation/models/promote (expected_current_champ, candidate_id, evidence_fp)
    API->>Lifecycle: promote_candidate()
    Lifecycle->>Store: SELECT policy_approvals (Single-Source Gate)
    Store-->>Lifecycle: Active Approval Found
    Lifecycle->>Disk: Pre-Flight Check (joblib.load candidate model & preprocessor)
    Disk-->>Lifecycle: Files Valid & Readable
    Lifecycle->>Store: atomic_swap_champion(expected_prior, target_cand, idempotency_key)
    Store->>Store: Verify incumbent is active champion (CAS check)
    Store->>Store: Prior: is_champion=False, status='archived', updated_at=now()
    Store->>Store: Target: is_champion=True, status='active', updated_at=now()
    Store->>Store: INSERT INTO champion_promotions (status='APPLIED')
    Store-->>Lifecycle: Tuple(prior_rec, target_rec, promo_rec)
    Lifecycle-->>API: 200 OK (status="SUCCESS", action_type="PROMOTION")
    API-->>Admin: Candidate Successfully Promoted to Champion
```

### 1. The Multi-Metric Candidate Evaluation Policy
Implemented in [`src/amda/services/candidate_evaluation_policy.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/candidate_evaluation_policy.py):
- **Contract Parameters ([`MultiMetricPolicyConfig`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/candidate_evaluation_policy.py#L42-L55)):**
  - `policy_version`: `"multi_metric_v1"`
  - `margin_threshold`: $0.0100$ ($+1.0\%$ Macro-F1)
  - `accuracy_epsilon`: $0.0100$ (Max $1.0\%$ accuracy regression)
  - `recall_epsilon`: $0.0300$ (Max $3.0\%$ recall regression per class)
  - `precision_epsilon`: $0.0300$ (Max $3.0\%$ precision regression)
  - `bootstrap_b`: $1000$ paired resamples
  - `confidence_level`: $0.95$ ($\alpha = 0.05$)
  - `min_holdout_samples`: $20$, `min_class_support`: $5$

### 2. Policy Configuration Fingerprint Derivation
- To ensure absolute audit integrity, [`content_hash()`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/candidate_evaluation_policy.py#L52-L55) serializes the configuration as canonical, sorted JSON:
  ```python
  canonical = json.dumps(asdict(self), sort_keys=True)
  return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
  ```
- **Canonical Approved Hash:** `e1225fee0ebfff7b`.
- **Reconciliation Note:** Stage 4.3.8 resolved an earlier discrepancy (`56191b702ec4c9a6` vs `e1225fee0ebfff7b`). The hash `e1225fee0ebfff7b` was proven canonical because it includes all operational fields (`min_holdout_samples` and `min_class_support`) in the dictionary serialization.

### 3. Single-Source Policy Approval Hardening (Stage 4.3.9)
- Legacy versions maintained non-authoritative approval lists in `projects.metadata`.
- Stage 4.3.9 hardened [`ChampionLifecycleService.promote_candidate`](file:///Users/himanshi/Desktop/amda_research/src/amda/services/champion_lifecycle_service.py#L444-L477) to mandate that `public.policy_approvals` is the **sole authoritative source**.
- If a policy approval is missing, revoked, or has a mismatched fingerprint, promotion fails closed with `HTTP 400 Bad Request (POLICY_APPROVAL_PENDING)`. Legacy metadata cannot authorize promotion.

### 4. Atomic Compare-And-Swap (CAS) Champion Swap
Implemented in [`atomic_swap_champion`](file:///Users/himanshi/Desktop/amda_research/src/amda/persistence/client.py#L107-L215) and PostgreSQL RPC [`atomic_swap_champion_rpc`](file:///Users/himanshi/Desktop/amda_research/supabase/migrations/20261026000004_atomic_champion_swap_rpc.sql):
- **Optimistic Concurrency Check:** Confirms that `expected_prior_champion_id` is currently active and `is_champion = True`. If a concurrent process swapped or archived it, the CAS check fails with `STALE_CHAMPION_ERROR` (HTTP 409 Conflict).
- **Target Eligibility:** Validates that candidate is not already champion, belongs to the project, and is not in `rejected` status.
- **Timestamp Advancement:** Both prior and target records advance `updated_at` to the identical transaction timestamp.
- **Audit Invariant:** Creates a row in `champion_promotions` with `status = 'APPLIED'`. Exactly one model version per project maintains `is_champion = True`.
- **Idempotency:** A composite idempotency key (`promo_<pid>_<candidate_id>_<evidence_fp>`) ensures repeated API requests replay the original response without duplicating audit records.

---

## 8. Security, Authentication, RBAC, and Persistence Boundaries

### Cryptographic Security Engine
Implemented in [`src/amda/api/security.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/security.py):
- **Password Hashing:** PBKDF2-HMAC-SHA256 with 100,000 iterations and 16-byte cryptographically secure random salt (`secrets.token_hex(16)`):
  $$\text{Key} = \text{PBKDF2}(\text{SHA256}, \text{password}, \text{salt}, 100000, 32)$$
  Passwords matching `pbkdf2_sha256$<iterations>$<salt>$<hash>` are verified via constant-time comparison `hmac.compare_digest`.
- **JWT Access Tokens:** Standard HMAC-SHA256 signed JSON Web Tokens (`create_access_token`). Payload contains `sub` (user ID), `email`, `display_name`, `iat` (issued at), and `exp` (12-hour expiration).
- **Tenant Containment:** Path validation functions `resolve_secure_dataset_path` strictly reject `..` directory traversal attempts and resolve symlinks.

### Multi-Tenant Role-Based Access Control (RBAC)
Role hierarchy enforced by [`verify_project_ownership`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/security.py#L250-L330):
$$\text{owner} > \text{admin} > \text{editor} > \text{viewer}$$

| Operation | Minimum Role Required | Enforced Endpoint |
|:---|:---:|:---|
| View project, models, datasets, metrics | `viewer` | `GET /projects/{id}`, `GET /models`, `GET /datasets` |
| Upload datasets, trigger training, run monitoring | `editor` | `POST /datasets/upload`, `POST /automl/run-pipeline`, `POST /monitoring/drift` |
| Approve/revoke evaluation policies, promote/rollback champions | `admin` | `POST /adaptation/projects/{id}/policies/approve`, `POST /adaptation/models/promote` |
| Delete project, modify workspace ownership | `owner` | Project root management |

### Persistence Layer Architecture: Explicit Demarcation

AMDA contains three distinct persistence layers. Sources must not conflate these:

```mermaid
flowchart LR
    subgraph Layer 1: Ephemeral Runtime
        L1["LocalMemoryStore<br>(src/amda/persistence/client.py)<br>• Thread-safe memory dicts<br>• CAS lock simulation<br>• Resets on restart"]
    end

    subgraph Layer 2: Durable Filesystem
        L2["ModelRegistry Manifest & Binaries<br>(artifacts/models/)<br>• registry_manifest.json<br>• model.joblib, preprocessor.joblib<br>• Survives restart"]
    end

    subgraph Layer 3: Relational Schema Baseline
        L3["PostgreSQL 16.15 Database<br>(amda_stage_4313_test_db)<br>• Migrations 000001-000005<br>• Verified SQL schema & RPC<br>• No direct Python adapter"]
    end
```

1. **`LocalMemoryStore` (Ephemeral Relational Metadata):**
   - Implemented in [`src/amda/persistence/client.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/persistence/client.py#L18-L221).
   - Manages memory tables: `projects`, `project_members`, `datasets`, `models`, `model_versions`, `policy_approvals`, `champion_promotions`, and `monitoring_runs`.
   - Active when `AMDA_PERSISTENCE_MODE=local_memory`.
   - **Durability:** Ephemeral. Memory tables clear on application restart.

2. **`ModelRegistry` (Durable Filesystem Persistence):**
   - Implemented in [`src/amda/models/registry.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/models/registry.py#L33-L188).
   - Manages physical artifacts under `artifacts/models/` and index file `registry_manifest.json`.
   - **Durability:** Durable. Survives process kills and restarts. Validated in `test_10` of the smoke test.

3. **Local PostgreSQL 16.15 Baseline (Verified Relational Target):**
   - Located on loopback `/tmp/.s.PGSQL.5432` (`amda_stage_4313_test_db`).
   - All migrations (`000001` through `000005`), constraints, RLS policies, and `atomic_swap_champion_rpc` were verified in Stage 4.3.13.
   - **Architectural Reality:** `AMDARepository` does not currently import a direct PostgreSQL driver (`psycopg2` or `asyncpg`). Direct SQL access is tested via integration harnesses, while application runtime uses `LocalMemoryStore` locally and PostgREST in Supabase cloud mode.

---

## 9. Research Protocol, Frozen Artifacts, and Benchmark Evidence

### Protocol Specification ([`protocol_v1.yaml`](file:///Users/himanshi/Desktop/amda_research/protocol_v1.yaml))
- **Version:** `1.0.0` (Immutable reference specification).
- **Multi-Seed Protocol:** 5 canonical seeds: `[42, 123, 456, 789, 1024]`.
- **Drift Weights:** $\alpha = 0.40$ (KS), $\beta = 0.30$ (Wasserstein-1), $\gamma = 0.30$ (Jensen-Shannon).
- **Severity Thresholds:** $\theta_1 = 0.05$ (Low/Moderate boundary), $\theta_2 = 0.10$ (Moderate/High boundary).
- **Degradation Thresholds:** $\tau_{\mathrm{perf\_moderate}} = 0.05$, $\tau_{\mathrm{perf\_severe}} = 0.10$.
- **Cost Weights:** $c_{\mathrm{retrain}} = 1.00, c_{\mathrm{update}} = 0.30, c_{\mathrm{reuse}} = 0.10, c_{\mathrm{skip}} = 0.00, c_{\mathrm{stale}} = 0.20, \lambda = 0.50$.

### Frozen Baseline Artifacts
The ELEC2 benchmark champion classifier artifacts are permanently frozen. SHA-256 verification confirms zero bitwise drift:

| Artifact Path | Frozen SHA-256 Checksum | Verification Status |
|:---|:---:|:---:|
| `artifacts/models/ELEC2_Champion_Classifier/v1/metadata.json` | `9157f989d7c872946d8ee8707991a4a50ed860db9cdfce0d5509483acda2f733` | Verified Match |
| `artifacts/models/ELEC2_Champion_Classifier/v1/model.joblib` | `0dbea4d4f1600f89a4db6f5fb7f991af986b4b70e774c487d11d81f8457ff5ef` | Verified Match |
| `artifacts/models/ELEC2_Champion_Classifier/v1/preprocessor.joblib` | `e0b9aa473566d1e9fb1c4250149020f6aceda6a17937119e8a599ff47091da0c` | Verified Match |

### Empirical Comparative Benchmark Matrix
Extracted from [`src/amda/api/routes/research.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/api/routes/research.py#L48-L135) across 5 protocol seeds on the Australian Electricity Market (ELEC2) dataset:

| Policy Variant | Mean Macro-F1 | Std Macro-F1 | Mean Accuracy | Adaptation Rate | Compute Cost Index |
|:---|:---:|:---:|:---:|:---:|:---:|
| **`A0_AMDA_FULL`** | **0.8069** | **±0.0082** | **0.8133** | **0.18** | **0.32** |
| `A1_NO_REUSE` | 0.8042 | ±0.0091 | 0.8095 | 0.28 | 0.85 |
| `A2_NO_COST` | 0.8081 | ±0.0079 | 0.8140 | 0.42 | 1.20 |
| `A5_AMDA_NO_LLM` | 0.8069 | ±0.0082 | 0.8133 | 0.18 | 0.31 |
| `B0_NO_ADAPTATION` | 0.7612 | ±0.0145 | 0.7680 | 0.00 | 0.00 |
| `B1_PERIODIC_RETRAINING` | 0.7985 | ±0.0102 | 0.8021 | 1.00 | 2.50 |
| `B2_DRIFT_TRIGGERED` | 0.8015 | ±0.0098 | 0.8070 | 0.35 | 1.05 |

### Demonstrated Empirical Conclusions
1. **Utility Optimization Efficiency:** `A0_AMDA_FULL` achieves $0.8069$ Macro-F1 at an adaptation rate of only $18\%$, cutting compute cost by **$74.4\%$** relative to unconstrained retraining (`A2_NO_COST`, Cost: $1.20$) and by **$87.2\%$** relative to periodic retraining (`B1`, Cost: $2.50$).
2. **Concept Reuse Value:** Comparing `A0` (Cost: $0.32$) to `A1_NO_REUSE` (Cost: $0.85$) proves that historical concept reuse reduces adaptation overhead by **$62.3\%$** while preserving accuracy.
3. **LLM Independence in Decisioning:** `A5_AMDA_NO_LLM` yields the exact identical Macro-F1 ($0.8069$) as `A0_AMDA_FULL`, proving that deterministic Algorithm 1—not the LLM—governs adaptation effectiveness.

---

## 10. System Architecture and Interaction Diagrams (Mermaid)

### 1. LangGraph 9-Node Agentic Execution Flow
Governed by [`src/amda/orchestration/workflow.py`](file:///Users/himanshi/Desktop/amda_research/src/amda/orchestration/workflow.py):

```mermaid
flowchart TD
    N1([Node 1: Validate Data Quality]) -->|data_quality_valid == True| N2([Node 2: Calculate Mathematical Drift])
    N1 -->|data_quality_valid == False| N9([Node 9: Audit Persistence & Store State])
    
    N2 --> N3([Node 3: Evaluate Performance])
    N3 --> N4([Node 4: Evaluate Adaptation Policy])
    
    N4 -->|selected_action == SKIP| N7([Node 7: Generate XAI Attributions])
    N4 -->|selected_action in RETRAIN, UPDATE, REUSE| N5([Node 5: Execute ML Action])
    
    N5 --> N6([Node 6: Validate Candidate Gate])
    N6 --> N7
    
    N7 --> N8([Node 8: Groq LLaMA-3.3 Synthesis])
    N8 --> N9
```

### 2. End-to-End Operational Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as MLOps Engineer
    participant API as FastAPI REST Gateway
    participant Monitor as Drift & Performance Service
    participant Engine as AMDAEngine (Algorithm 1)
    participant Gate as Candidate Validation Gate
    participant CAS as Atomic Swap CAS Engine
    participant Repo as AMDARepository / Store

    User->>API: POST /monitoring/drift (batch data W_t)
    API->>Monitor: Compute KS, Wasserstein, JS, PSI, Severity S
    Monitor-->>API: SeverityAssessment(S, category, feature_scores)
    API-->>User: 200 OK (Drift Report)

    User->>API: POST /adaptation/decide (monitoring_run_id)
    API->>Engine: evaluate(EvidenceObject E_t)
    Engine->>Engine: Algorithm 1 (Gates 1-6)
    Engine-->>API: PolicyDecision(action, reason, utilities)
    API-->>User: 200 OK (Recommended Action: RETRAIN / UPDATE / REUSE / SKIP)

    opt If Retraining or Updating Executed
        User->>Gate: Evaluate candidate vs active incumbent on holdout
        Gate->>Gate: Paired bootstrap CI (B=1000)
        Gate-->>User: EvaluationOutcome (PASSED, evidence_fp)
        User->>API: POST /adaptation/models/promote (expected_champ, cand_id, evidence_fp)
        API->>CAS: atomic_swap_champion()
        CAS->>Repo: Demote incumbent, activate candidate, write audit
        Repo-->>CAS: Swap committed
        CAS-->>API: Swap result
        API-->>User: 200 OK (Candidate Promoted to Champion)
    end
```

---

## 11. Prioritized Implementation Gaps and Highest-Priority Next Step

### Prioritized Gap Analysis

| Priority | Area | Identified Gap | Architectural Impact |
|:---:|:---|:---|:---|
| **P1** | **Database Persistence Adapter** | `AMDARepository` routes to `LocalMemoryStore` locally or PostgREST in cloud mode; it lacks a native `psycopg2`/`asyncpg` connection pool to directly persist against the local PostgreSQL 16.15 database. | High: Restarting local application resets in-memory metadata unless hosted Supabase is connected. |
| **P2** | **Asynchronous Job Worker** | AutoML training and drift batch jobs execute synchronously within the FastAPI request lifecycle rather than via an asynchronous worker queue (e.g. Celery or ARQ). | Medium: Large datasets (>100 MB) can cause HTTP request timeout during model fitting. |
| **P3** | **Streaming WebSockets** | Monitoring tab in React UI polls REST endpoints periodically rather than subscribing to live WebSocket streams of incoming batch drift metrics. | Low: User experience optimization for high-frequency continuous data streams. |
| **P4** | **Automated Staging PostgREST** | Local integration testing relies on direct SQL harness or `LocalMemoryStore` because no local PostgREST gateway container is maintained in the default dev script. | Low: Relevant only when local tests specifically require PostgREST HTTP emulation. |

### Single Highest-Priority Next Implementation Task

> **Task 1: Native Direct PostgreSQL Adapter for `AMDARepository`**
>
> **Objective:** Implement a direct relational database adapter in `src/amda/persistence/postgres_adapter.py` using `psycopg` (or `asyncpg`) connected to `postgresql://localhost:5432/amda_stage_4313_test_db`.
>
> **Scope:**
> 1. Add connection pooling via `psycopg_pool.ConnectionPool`.
> 2. Implement the standard repository interface (`insert`, `select`, `update`, `get_by_id`, `atomic_swap_champion`).
> 3. Update `get_persistence_mode()` to support `AMDA_PERSISTENCE_MODE=local_postgres`.
> 4. Ensure that project workspaces, user profiles, policy approvals, and champion promotions persist durably across server restarts without requiring PostgREST or Supabase Cloud.
