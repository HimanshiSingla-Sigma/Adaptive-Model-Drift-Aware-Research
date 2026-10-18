# AMDA — COMPREHENSIVE REPOSITORY AUDIT & BASELINE ASSESSMENT

**Deliverable for Phase 0**  
**Date:** October 18, 2026  
**Auditor:** Senior ML Systems Architect & Research Evaluation Engineer  
**Workspace:** `/Users/himanshi/Desktop/amda_research`  
**Target Repository:** AMDA (Adaptive Model Drift-Aware Autonomous MLOps Platform)

---

## EXECUTIVE SUMMARY

This audit report delivers an exhaustive, evidence-grounded assessment of the current state of the AMDA repository before any code refactoring, file migration, or environment mutation.

### Core Audit Findings

1. **Foundational Assets Present:**
   - **Research Skeletons and Literature:** `faltu/AMDA_IEEE_Paper_Skeleton.docx` (852 paragraphs), `faltu/AMDA_IEEE_Research_Paper.docx` (291 paragraphs), `faltu/Literature survey.docx` (1,348 paragraphs), and `paper_skeleton/AMDA_Research_Paper_Skeleton_with_References (1).docx`.
   - **System Architecture Blueprint:** `faltu/flowchart.xml` containing an 8-lane architecture spanning from User/Frontend to Continuous Monitoring, AMDA Decision Engine, Candidate Validation, and Infrastructure/Auditability.
   - **Foundational Literature:** Six primary research papers in `research_papers_google_scholar/` (Katalay et al., Shakhovska & Pukach, Mahadevan & Mathioudakis [CARA], Komorniczak & Ksieniewicz [PADD], Yang et al. [DriftVis], and Gunasekara / Majidi et al. [Recurrent Drift]).
   - **Supervised ML Pipeline & ELEC2 Baseline Artifacts:** In `amda_notebook.ipynb/`, a complete exploratory and model-training pipeline (`ELEC2_complete_ML_pipeline.ipynb`) trained on `electricity-normalized.csv` (45,312 rows, binary classification DOWN vs UP), with frozen artifacts in `amda_notebook.ipynb/elec2_artifacts/` (`elec2_final_pipeline.joblib`, `elec2_model_metadata.json`, `elec2_model_comparison.csv`, `elec2_selected_features.json`, `elec2_test_errors.csv`).

2. **Gaps and Missing Modules:**
   - **No Python Package (`src/amda/`):** The repository does not yet have a modularized Python codebase.
   - **No Git Repository:** The workspace is not yet initialized as a Git repository (`fatal: not a git repository`).
   - **No Database / Supabase Schema:** No SQL migrations, configuration, or connection code exist (`supabase/` directory is absent).
   - **No Backend API:** No FastAPI server, routers, or Pydantic validation models exist.
   - **No Frontend Application:** No React/TypeScript application or `package.json` exists in `frontend/`.
   - **No LangGraph / Groq Orchestration:** The agent graph, state definitions, tools, and LLM integrations exist only as conceptual specifications in `flowchart.xml` and paper skeletons.
   - **No Automated Monitoring / Adaptation Engine:** The mathematical monitoring functions (KS, Wasserstein, JS, PSI) and the deterministic 4-action decision engine (`RETRAIN`, `UPDATE`, `REUSE`, `SKIP`) are formulated in the paper skeletons but not yet implemented as production Python modules.
   - **No Test Suite:** 0 tests exist on disk (`Ran 0 tests in 0.000s`).
   - **No Existing Phase 4A / Phase 4B Run Artifacts:** The 560-run experiment matrix mentioned in the research prompt is documented as an experimental protocol in the paper draft, but **zero execution runs or artifact files from this matrix exist on disk**. The paper drafts explicitly denote all result table cells as `[RESULT]`, `[PLACEHOLDER]`, or `[TO BE CONFIRMED FROM IMPLEMENTATION]`.

---

## 1. CURRENT ARCHITECTURE & COMPARISON

The architectural foundation of AMDA is documented in `faltu/flowchart.xml`, structured across 8 distinct architectural lanes:

```mermaid
flowchart TD
    subgraph L1["Lane 1 — User & Frontend"]
        UI_Create["Create Project"] --> UI_Upload["Upload Dataset"]
        UI_Upload --> UI_Target["Select Target & Task"]
        UI_Target --> UI_Run["Run AMDA / Configure Monitoring"]
    end

    subgraph L2["Lane 2 — Ingestion & Profiling"]
        Ingest["Dataset Ingestion"] --> Profiling["Data Profiling & Schema Extraction"]
        Profiling --> DQ_Check{"Data Quality Valid?"}
        DQ_Check -- No --> DQ_Error["Show Validation Errors"]
        DQ_Check -- Yes --> Clean["Data Cleaning & Preprocessing"]
    end

    subgraph L3["Lane 3 — Supervised ML Pipeline"]
        Clean --> FeatEng["Leakage-Safe Feature Engineering"]
        FeatEng --> FeatSel["Feature Selection & PCA"]
        FeatSel --> Split["Train / Val / Test Split"]
        Split --> CandidateModels["Train Models: LogReg, SGD, DT, RF, XGB"]
        CandidateModels --> ModelEval["Validation Evaluation (F1, AUC, Acc)"]
        ModelEval --> BestModel["Select Final Model (Random Forest)"]
        BestModel --> TestEval["Holdout Test Evaluation"]
    end

    subgraph L4["Lane 4 — MLOps & Deployment"]
        TestEval --> ModelPkg["Model Packaging & MLflow Lineage"]
        ModelPkg --> Registry["Model Registry & Active Model Deployment"]
    end

    subgraph L5["Lane 5 — Continuous Monitoring & Signal Generation"]
        ProdData["Incoming Batch Window"] --> DQ_Mon["Data Quality Monitoring"]
        ProdData --> Drift_Mon["Drift Monitoring (KS, Wasserstein, JS, PSI)"]
        ProdData --> Perf_Mon["Performance Monitoring (when labels exist)"]
        Drift_Mon --> Severity_Calc["Severity Assessment (Low / Med / High)"]
        ProdData --> Stale_Calc["Model Staleness Evaluation"]
        ProdData --> Hist_Search["Historical Concept Search"]
        Hist_Search --> Compat_Gate["Compatibility Gate"]
    end

    subgraph L6["Lane 6 — AMDA Decision Engine & Orchestration"]
        DQ_Mon & Severity_Calc & Perf_Mon & Stale_Calc & Compat_Gate --> EvidenceEngine["AMDA Evidence Engine"]
        EvidenceEngine --> DeterministicPolicy["Deterministic AMDA Decision Engine"]
        EvidenceEngine --> LangGraphOrch["LangGraph + Groq Orchestration"]
        LangGraphOrch -.->|Evidence Interpretation Only| EvidenceSummary["Natural Language Explanation"]
    end

    subgraph L7["Lane 7 — Adaptation, Validation & Promotion"]
        DeterministicPolicy --> DecisionAction{"Selected Action"}
        DecisionAction -- RETRAIN --> ActRetrain["Full Retraining Pipeline"]
        DecisionAction -- UPDATE --> ActUpdate["Incremental Update (partial_fit)"]
        DecisionAction -- REUSE --> ActReuse["Load Historical Concept Model"]
        DecisionAction -- SKIP --> ActSkip["Preserve Incumbent Model"]
        ActRetrain & ActUpdate & ActReuse --> CandValidation{"Candidate Validation Passed?"}
        CandValidation -- No --> CandReject["Reject Candidate & Log"]
        CandValidation -- Yes --> HumanApproval{"Approval Required?"}
        HumanApproval -- Yes --> ApprovalWait["Await Human Review"]
        HumanApproval -- No --> PromoteCandidate["Promote & Deploy New Incumbent"]
        ApprovalWait -- Approved --> PromoteCandidate
        ApprovalWait -- Rejected --> CandReject
    end

    subgraph L8["Lane 8 — Infrastructure & Persistence"]
        PromoteCandidate & CandReject & ActSkip --> Postgres["Supabase PostgreSQL (Entities & Decisions)"]
        PromoteCandidate & CandReject --> AuditLog["Audit Events & Workflow Traces"]
        PromoteCandidate --> ArtifactStorage["Supabase / Artifact Storage"]
    end

    L1 --> L2
    L2 --> L3
    L3 --> L4
    L4 --> L5
    L5 --> L6
    L6 --> L7
    L7 --> L8
```

### Contrast: Conceptual Architecture vs. Current Physical State

| Architectural Layer | Specification in `flowchart.xml` & Papers | Physical Implementation on Disk |
|---|---|---|
| **Lane 1: Frontend** | Interactive web dashboard (Projects, Datasets, Training, Monitoring, Policy, XAI, Research Results) | **Absent** (No frontend files) |
| **Lane 2: Ingestion** | Ingestion, profiling, missing value/schema analysis | Implemented in notebook cells 3–7 |
| **Lane 3: Supervised ML** | End-to-end pipeline (cleaning, FE, MI selection, PCA, CV, 5 models, tuning, holdout test) | **Fully implemented in notebook** + saved artifacts |
| **Lane 4: MLOps** | MLflow logging, DVC tracking, model registry | **Absent** (Models saved as standalone `.joblib`) |
| **Lane 5: Monitoring** | Multi-metric drift (KS, W1, JS, PSI), severity, staleness, concept search, compatibility | **Absent** as code; specified in paper draft |
| **Lane 6: Decision** | Deterministic 4-action policy, LangGraph agent, Groq interpretation | **Absent** as code; specified in paper draft |
| **Lane 7: Adaptation** | RETRAIN, UPDATE, REUSE, SKIP execution, candidate validation, human approval | **Absent** as code; specified in paper draft |
| **Lane 8: Persistence** | PostgreSQL metadata, artifact storage, immutable audit log | **Absent** (no database setup) |

---

## 2. ACTUAL FOLDER STRUCTURE ON DISK

The actual filesystem structure of `/Users/himanshi/Desktop/amda_research` as of October 18, 2026:

```text
/Users/himanshi/Desktop/amda_research/
├── .DS_Store
├── amda_notebook.ipynb/
│   ├── ELEC2_complete_ML_pipeline.ipynb            # Jupyter notebook with 28 cells
│   ├── electricity-normalized.csv                  # ELEC2 dataset (45,312 rows, 9 cols)
│   └── elec2_artifacts/
│       ├── elec2_final_pipeline.joblib             # Fitted sklearn pipeline (Random Forest)
│       ├── elec2_model_comparison.csv              # Baseline vs tuned metrics for 5 models
│       ├── elec2_model_metadata.json               # JSON metadata (hyperparameters, CV, test)
│       ├── elec2_selected_features.json            # 14 selected feature names
│       └── elec2_test_errors.csv                   # 1,728 test error rows with probabilities
├── faltu/
│   ├── AMDA_IEEE_Paper_Skeleton.docx               # 852 paragraphs research draft
│   ├── AMDA_IEEE_Paper_Skeleton.pdf                # PDF compiled version of skeleton
│   ├── AMDA_IEEE_Research_Paper.docx               # 291 paragraphs paper draft
│   ├── Literature survey.docx                      # 1,348 paragraphs literature analysis
│   └── flowchart.xml                               # 8-lane draw.io / mxGraph model
├── paper_skeleton/
│   ├── .DS_Store
│   ├── AMDA_Research_Paper_Skeleton.pdf            # Earlier draft PDF
│   ├── AMDA_Research_Paper_Skeleton_with_References (1).docx
│   ├── ~$DA_Research_Paper_Skeleton.docx           # Word lock file (temporary)
│   └── ~$DA_Research_Paper_Skeleton_with_References.docx
├── project/
│   ├── .DS_Store
│   └── amda/                                       # Empty directory
└── research_papers_google_scholar/
    ├── .DS_Store
    ├── 0888 (1).pdf                                # Majidi et al. (Recurrent Drift / SimReuse)
    ├── 2512.11541v1.pdf                            # Recent MLOps drift paper
    ├── CRML.pdf                                    # Mahadevan & Mathioudakis (CARA paper)
    ├── Diagnosing_Concept_Drift_with_Visual_Analytics.pdf # Yang et al. (DriftVis)
    ├── Severity-Aware_Drift_Adaptatio.pdf          # Shakhovska & Pukach (2025)
    └── unuoper.pdf                                 # Komorniczak & Ksieniewicz (PADD)
```

**Notable Absences:**
- No `.git/` directory.
- No `configs/` directory (no `elec2.yaml`, `mimic.yaml`, or other config files).
- No `protocol_v1.yaml`.
- No `src/` directory.
- No `supabase/` directory.
- No `frontend/` directory.
- No `tests/` directory.
- No `experiments/` directory.
- No `mlruns/` or `.dvc/` directories.

---

## 3. EXISTING FEATURES VS. MISSING FEATURES

| Functional Area | Current Status | Implemented Details | Missing / Required Actions |
|---|---|---|---|
| **Dataset Ingestion & Validation** | Partially Existing (Notebook) | Notebook loads CSV, checks shape, data types, nulls, duplicates. | Modularize into dataset-agnostic `src/amda/data/` (Pydantic schemas, CSV/Parquet support, automated validation). |
| **Leakage-Safe Preprocessing** | Existing (Notebook) | Feature engineering transformer, median imputer, StandardScaler, MI selection, PCA fitted only on train. | Extract to `src/amda/data/preprocessing.py`, save reproducible preprocessing artifacts with schema signatures. |
| **Supervised Model Training** | Existing (Notebook) | Logistic Regression, Decision Tree, Random Forest, SGD Classifier, XGBoost with GridSearchCV / RandomizedSearchCV. | Modularize into `src/amda/models/training.py`, add support for user-configurable model registry and task types. |
| **Model Evaluation** | Existing (Notebook) | Accuracy, Precision, Recall, F1, ROC-AUC on train/val/test splits. | Modularize into `src/amda/models/evaluation.py` supporting classification and regression. |
| **Model Artifact Storage** | Existing (Joblib) | Model + preprocessor saved in `elec2_artifacts/elec2_final_pipeline.joblib`. | Formalize in `src/amda/models/registry.py` with MLflow and Supabase Storage integration. |
| **Drift Monitoring Metrics** | Missing (Specified in Paper) | Equations for KS, W1, JS, PSI detailed in research text. | Implement `src/amda/monitoring/drift_metrics.py` with numerical unit tests. |
| **Performance Monitoring** | Missing (Specified in Paper) | Formulation of $\Delta_t$ degradation when labels exist. | Implement `src/amda/monitoring/performance_metrics.py`. |
| **Drift Severity Assessment** | Missing (Specified in Paper) | Shakhovska & Pukach weighted formula: $S = 0.4 d_{KS} + 0.3 d_W + 0.3 d_{JS}$. | Implement `src/amda/monitoring/severity.py` with configurable weights and thresholds. |
| **Model Staleness Assessment** | Missing (Specified in Paper) | Concept from CARA (Mahadevan & Mathioudakis 2023). | Implement `src/amda/monitoring/staleness.py`. |
| **Historical Model Search & Reuse** | Missing (Specified in Paper) | Concept from Majidi et al. / Gunasekara et al. | Implement historical concept repository and compatibility gate in `src/amda/policy/`. |
| **Deterministic Policy Engine** | Missing (Specified in Paper) | 4-action logic (`RETRAIN`, `UPDATE`, `REUSE`, `SKIP`), utility $U(a \mid E_t)$. | Implement `src/amda/policy/engine.py` with strict priority order and action validators. |
| **Candidate Validation & Approval** | Missing (Specified in Paper) | Promotion gate, holdout validation, human-in-the-loop approval. | Implement `src/amda/policy/candidate_validation.py` and approval workflow. |
| **LangGraph Orchestration** | Missing | Specified in `flowchart.xml` and paper draft. | Implement `src/amda/agents/graph.py` with state, nodes, tools, and checkpointing. |
| **Groq LLM Integration** | Missing | Conceptualized as evidence summarizer and decision explainer. | Implement `src/amda/integrations/groq.py` with strict fallback when offline. |
| **Explainable AI (XAI)** | Partially Existing (Errors) | `elec2_test_errors.csv` has misclassified instances and probabilities. | Implement SHAP, permutation importance, decision explanation in `src/amda/explainability/`. |
| **Supabase PostgreSQL** | Missing | 20+ tables designed in prompt. | Create SQL migrations in `supabase/migrations/` with RLS and foreign keys. |
| **FastAPI Backend** | Missing | Endpoint list defined in architecture prompt. | Implement `src/amda/api/` with `/api/v1/` routes and dependencies. |
| **React / TypeScript Frontend** | Missing | UI pages conceptualized in `flowchart.xml`. | Implement complete React + Vite + TypeScript dashboard in `frontend/`. |
| **Research Reporting & Tables** | Missing | Tables I–XIX specified in paper drafts. | Implement `src/amda/reporting/` (loaders, aggregation, LaTeX/Markdown/CSV exporters). |
| **Test Suite** | Missing | 0 tests currently running. | Implement comprehensive unit, integration, and E2E test suites in `tests/`. |

---

## 4. ACTUAL MATHEMATICAL FORMULAS

The mathematical formulation for AMDA has been extracted directly from `faltu/AMDA_IEEE_Paper_Skeleton.docx` and the foundational research papers:

### 4.1 Kolmogorov–Smirnov Statistic & Test
For reference empirical distribution $F_{\mathrm{ref}}$ and current distribution $F_{\mathrm{cur}}$ of continuous feature $j$:
$$D_{KS} = \sup_{x} \left| F_{\mathrm{ref}}(x) - F_{\mathrm{cur}}(x) \right|$$
- **Asymptotic p-value:** Computed via two-sample Kolmogorov–Smirnov test.
- **Role in AMDA:** Measures maximum vertical discrepancy between empirical CDFs. Independent of feature scale.

### 4.2 Wasserstein-1 Distance (Earth Mover's Distance)
$$W_1(P, Q) = \inf_{\gamma \in \Pi(P, Q)} \mathbb{E}_{(X, Y) \sim \gamma}[|X - Y|] = \int_{-\infty}^{\infty} |F_{\mathrm{ref}}(x) - F_{\mathrm{cur}}(x)| \, dx$$
- **Scaled Normalization (Shakhovska & Pukach 2025):**
  $$d_{W} = \frac{W_1(P, Q)}{\max(X_{\mathrm{pooled}}) - \min(X_{\mathrm{pooled}}) + \epsilon}$$
- **Role in AMDA:** Accounts for the magnitude of shift along the feature coordinate axis, complementing the supremum-focused KS metric.

### 4.3 Jensen–Shannon Divergence
Let $M = \frac{1}{2}(P + Q)$:
$$JS(P, Q) = \frac{1}{2} KL(P \parallel M) + \frac{1}{2} KL(Q \parallel M)$$
where Kullback–Leibler divergence is:
$$KL(P \parallel M) = \sum_{i=1}^k p_i \ln\left(\frac{p_i}{m_i}\right)$$
- **Properties:** Symmetric ($JS(P, Q) = JS(Q, P)$), bounded in $[0, \ln(2)]$ (or $[0, 1]$ when using $\log_2$).
- **Smoothing:** Additive Laplace smoothing $\epsilon = 10^{-7}$ applied to zero bins.
- **Distance Metric:** $d_{JS} = \sqrt{JS(P, Q)}$.

### 4.4 Population Stability Index (PSI)
$$PSI = \sum_{i=1}^k (q_i - p_i) \ln\left(\frac{q_i}{p_i}\right)$$
- Reference data divided into $k=10$ quantile bins (equal frequency $p_i \approx 0.10$).
- $q_i$ is the empirical proportion in bin $i$ for the current window.
- Zero-smoothing: $\epsilon = 10^{-4}$ to avoid division by zero.
- Standard Industry Gating:
  - $PSI < 0.10$: No significant change.
  - $0.10 \le PSI < 0.25$: Moderate drift; monitoring heightened.
  - $PSI \ge 0.25$: Significant distributional shift.

### 4.5 Shakhovska & Pukach (2025) Severity Assessment
For each feature $j$, drift severity is aggregated as:
$$S_j = \alpha \cdot d_{KS, j} + \beta \cdot d_{W, j} + \gamma \cdot d_{JS, j}$$
- **Validated Literature Weights:** $\alpha = 0.4$ (KS), $\beta = 0.3$ (Wasserstein), $\gamma = 0.3$ (Jensen–Shannon).
- **Aggregate Window Severity:**
  $$S = \frac{\sum_{j=1}^m w_j S_j}{\sum_{j=1}^m w_j}$$
  *(Default equal feature weights $w_j = 1$, or weighted by model feature importance $I_j$)*.
- **Severity Thresholds:**
  - $S < \theta_1$ ($0.05$): Low drift $\rightarrow$ Action candidate: `SKIP` / `REUSE`.
  - $\theta_1 \le S < \theta_2$ ($0.05 \le S < 0.10$): Moderate drift $\rightarrow$ Action candidate: `UPDATE`.
  - $S \ge \theta_2$ ($S \ge 0.10$): High / Critical drift $\rightarrow$ Action candidate: `RETRAIN`.
  *(Note: An internal paper discrepancy where a table caption cites $\theta_2 = 0.15$ is documented; the default is parameterized at $\theta_2 = 0.10$ with configurable sensitivity).*

### 4.6 Performance Degradation Metric
When true labels $y$ are available in the monitoring window:
- For higher-is-better metrics (e.g., Macro-F1, ROC-AUC, Accuracy):
  $$\Delta_t = \frac{M_{\mathrm{base}} - M_t}{|M_{\mathrm{base}}| + \epsilon}$$
- For lower-is-better losses (e.g., Log Loss, MAE, RMSE):
  $$\Delta_t = \frac{L_t - L_{\mathrm{base}}}{|L_{\mathrm{base}}| + \epsilon}$$
- **Constraint:** If ground-truth labels are absent, $\Delta_t$ is strictly recorded as `None` / `UNAVAILABLE`. It is never synthesized from unsupervised feature drift.

### 4.7 Model Staleness (CARA Formulation)
From Mahadevan & Mathioudakis (2023):
$$\psi(q, D, M) = \frac{1}{|D|} \sum_{(x, y) \in D} \mathrm{sim}(q, x) \cdot \ell(M, x, y)$$
Relative staleness between training batch $t'$ and current batch $t$:
$$\Psi_{t, t'} = \Psi(Q_t, D_t, M_{t'}) - \Psi(Q_t, D_{t'}, M_{t'})$$

### 4.8 AMDA Utility Formulation
$$U(a \mid E_t) = \Delta \hat{P}(a \mid E_t) - \lambda \cdot \hat{C}(a), \quad a \in \mathcal{A}_t^{\mathrm{feas}}$$
where:
- $\Delta \hat{P}(a \mid E_t)$ is expected performance recovery or benefit.
- $\hat{C}(a)$ is the cost of action $a$ ($C_{\mathrm{retrain}} > C_{\mathrm{update}} > C_{\mathrm{reuse}} > C_{\mathrm{skip}} = 0$).
- $\lambda \ge 0$ is the cost-sensitivity trade-off parameter.

Under drift-severity weighting:
$$U(\mathrm{RETRAIN}) = w_d S_t - c_{\mathrm{retrain}}$$
$$U(\mathrm{UPDATE}) = w_d S_t^{\mathrm{mod}} - c_{\mathrm{update}}$$
$$U(\mathrm{REUSE}) = w_s \cdot \mathrm{Sim}(D_t, D_{\mathrm{hist}}) - c_{\mathrm{reuse}}$$
$$U(\mathrm{SKIP}) = 0 - c_{\mathrm{stale}}$$

---

## 5. ACTUAL POLICY VARIANTS & DECISION CONDITIONS

The four action labels in AMDA have rigorous operational semantics:

### 5.1 Action Semantics

1. **`RETRAIN` (Full Retraining):**
   - **Trigger Conditions:** High drift severity ($S \ge \theta_2$) OR significant verified degradation ($\Delta_t \ge \tau_{\mathrm{perf}}$), sample count $\ge N_{\mathrm{min}}$, no compatible historical concept available for reuse.
   - **Execution Effect:** Trains an entirely new model on the accumulated / windowed dataset using full hyperparameter search and pipeline validation. Generates a new candidate model version.

2. **`UPDATE` (Incremental Update):**
   - **Trigger Conditions:** Moderate drift ($\theta_1 \le S < \theta_2$), labels available in window ($\ge N_{\mathrm{upd}}$), and incumbent estimator satisfies `cap_inc(M) == True`.
   - **Model Compatibility Check:**
     - `SGDClassifier`, `SGDRegressor`, `PassiveAggressiveClassifier`, `MultinomialNB`, incremental neural networks support `partial_fit()`.
     - `RandomForestClassifier`, `DecisionTreeClassifier`, `XGBClassifier` do **not** support native incremental update. If incumbent is RF or XGBoost, `UPDATE` is strictly infeasible and rejected.

3. **`REUSE` (Historical Concept Model Reuse):**
   - **Trigger Conditions:** High concept similarity $\mathrm{Sim}(D_t, D_{\mathrm{hist}}) \ge \tau_{\mathrm{sim}}$ with a registered historical concept, and candidate satisfies the **Compatibility Gate**:
     - Strict schema match (identical feature names, types, ordering).
     - Compatible preprocessing pipeline (encoder categories, scaler parameters).
     - Candidate validation on current window yields performance $\ge$ incumbent $+ \delta_{\mathrm{margin}}$.

4. **`SKIP` (No Adaptation / Retain Incumbent):**
   - **Trigger Conditions:** Drift is negligible ($S < \theta_1$), or performance degradation is within tolerance ($\Delta_t < \tau_{\mathrm{perf}}$), or evidence is insufficient (e.g. sample count $< N_{\mathrm{min}}$), or cost of adaptation exceeds expected utility.
   - **Execution Effect:** Incumbent model remains active; execution logs record the explicit skip rationale.

### 5.2 Deterministic Decision Priority Order (Algorithm 1)

```text
Algorithm 1: Deterministic AMDA Decision Logic
Input: Evidence Object E_t = {quality, drift_metrics, severity S, performance P, staleness, candidate_history, costs}
Output: Action a* in {RETRAIN, UPDATE, REUSE, SKIP}, Rationale

1.  IF NOT E_t.data_quality_valid OR E_t.sample_count < N_min:
        RETURN (SKIP, "Data quality invalid or sample size insufficient for reliable decision")

2.  IF E_t.labels_available AND E_t.degradation < tau_perf AND E_t.severity < theta_1:
        RETURN (SKIP, "Performance stable and drift severity below threshold")

3.  IF E_t.historical_candidates IS NOT EMPTY:
        candidate = BestMatchingCandidate(E_t.historical_candidates)
        IF CompatibilityGate(candidate, E_t.schema, E_t.preprocessor) == PASSED:
            IF ValidateCandidate(candidate, E_t.current_window) >= E_t.incumbent_score + delta_margin:
                RETURN (REUSE, "Compatible historical model matches recurring distribution with validated performance gain")

4.  IF E_t.model_capabilities.supports_incremental AND E_t.labels_available AND E_t.sample_count >= N_upd:
        IF theta_1 <= E_t.severity < theta_2 OR E_t.degradation >= tau_perf_moderate:
            RETURN (UPDATE, "Incremental update supported and justified by moderate drift/degradation")

5.  IF E_t.severity >= theta_2 OR E_t.degradation >= tau_perf:
        IF E_t.budget_permits(cost_retrain):
            RETURN (RETRAIN, "High drift severity or severe performance degradation justifies full retraining")

6.  RETURN (SKIP, "No adaptation criterion satisfied; preserving incumbent")
```

### 5.3 Baseline & Policy Variant Matrix (A0–A6 and B0–B6)

| Code | Variant Name | Nature | Core Decision Mechanism | Primary Purpose |
|---|---|---|---|---|
| **B0** | `NO_ADAPTATION` | Baseline | Always retains initial model; never adapts | Control baseline for drift degradation |
| **B1** | `PERIODIC_RETRAINING` | Baseline | Retrains unconditionally every $P$ batches | Tests fixed-interval maintenance |
| **B2** | `DRIFT_TRIGGERED` | Baseline | Retrains whenever raw drift detector fires | Tests naive drift-triggered retraining |
| **B3** | `ALWAYS_UPDATE` | Baseline | Runs `partial_fit()` every batch (if supported) | Tests unconditional continuous updating |
| **B4** | `HISTORICAL_REUSE` | Baseline | Reuses best matching historical model on drift | Tests unconstrained similarity reuse |
| **B5** | `SEVERITY_THRESHOLD` | Baseline | 3-tier policy after Shakhovska & Pukach (2025) | Literature baseline for multi-metric severity |
| **B6** | `CARA_STYLE` | Baseline | Cost-aware staleness vs. retraining after Mahadevan (2023) | Literature baseline for cost-awareness |
| **A0** | `AMDA_FULL` | Proposed | Full multi-criteria evidence + deterministic 4-action engine + LangGraph | Authoritative complete AMDA platform |
| **A1** | `AMDA_NO_REUSE` | Ablation | Disables `REUSE` action (restricts to RETRAIN, UPDATE, SKIP) | Isolates contribution of historical concept reuse |
| **A2** | `AMDA_NO_COST` | Ablation | Disables cost penalties ($\lambda = 0$, $C = 0$) | Isolates effect of adaptation cost awareness |
| **A3** | `AMDA_NO_SEVERITY` | Ablation | Replaces multi-metric severity $S$ with single raw KS statistic | Isolates value of multi-metric severity aggregation |
| **A4** | `AMDA_NO_MULTICRITERIA`| Ablation | Uses single drift signal without data quality or staleness checks | Isolates value of heterogeneous evidence integration |
| **A5** | `AMDA_NO_LLM` | Ablation | Removes Groq natural language interpretation layer | Verifies deterministic decision equivalence without LLM |
| **A6** | `AMDA_CONSERVATIVE_GATE`| Ablation | Increases candidate promotion margin $\delta_{\mathrm{margin}}$ and requires human approval | Evaluates high-safety / regulated deployment policy |

---

## 6. EXISTING FRONTEND, BACKEND, DATABASE, MLFLOW & DVC STATUS

### 6.1 Frontend Status
- **Current State:** **Non-existent.** No frontend files, no `package.json`, no React/TypeScript templates exist.
- **Requirement:** A modern, research-grade dashboard in React + Vite + TypeScript + Tailwind CSS covering all 17 required application views.

### 6.2 Backend Status
- **Current State:** **Non-existent.** No FastAPI application, routers, dependencies, or schemas exist on disk.
- **Requirement:** FastAPI service under `src/amda/api/` exposing versioned endpoints `/api/v1/`, backed by typed Pydantic models.

### 6.3 Database (Supabase PostgreSQL) Status
- **Current State:** **Non-existent.** No SQL migrations or schemas exist on disk.
- **Requirement:** 20 core tables + 4 research result tables organized in `supabase/migrations/` with foreign keys, checks, and Row-Level Security (RLS) policies.

### 6.4 MLflow Status
- **Current State:** **Non-existent.** No `mlruns/` directory or MLflow tracking URI is configured.
- **Requirement:** Preserve and integrate MLflow client in `src/amda/integrations/mlflow.py` for logging experiment parameters, runs, metrics, and registered models.

### 6.5 DVC Status
- **Current State:** **Non-existent.** No `.dvc/` directory or `.dvcignore` file exists in the workspace.
- **Requirement:** Initialize and integrate DVC tracking in `src/amda/integrations/dvc.py` for versioning datasets, model weights, and pipeline artifacts.

---

## 7. EXISTING TESTS & ACTUAL VERIFICATION RESULTS

An execution of test discovery commands within the workspace was conducted:

```bash
python3 -m unittest discover .
```
**Execution Result:**
```text
----------------------------------------------------------------------
Ran 0 tests in 0.000s

NO TESTS RAN
```

- **Pytest:** `pytest: command not found` (not pre-installed in default Python 3.14 Homebrew environment).
- **Test Files Present:** 0 test files on disk.
- **Historical Test Logs:** None found.
- **Actual Coverage:** 0.0%.

---

## 8. EXISTING EXPERIMENT PROTOCOLS & RUN MANIFESTS

### 8.1 Configuration Files Status
- `configs/datasets/elec2.yaml`: **Does not exist.**
- `configs/datasets/mimic.yaml`: **Does not exist.**
- `protocol_v1.yaml`: **Does not exist.**
- `experiments/manifests/`: **Does not exist.**

### 8.2 Protocol Specifications in Paper Drafts
In `faltu/AMDA_IEEE_Paper_Skeleton.docx`, Section X ("Experimental Methodology"), the following protocol parameters are specified:
- **Datasets Defined for Evaluation:**
  1. `ELEC2` (Australian New South Wales electricity market benchmark, 45,312 rows, binary target `class` UP/DOWN, 8 raw continuous/temporal features). Present on disk.
  2. `MIMIC` (Medical Information Mart for Intensive Care clinical benchmark, mortality / length-of-stay binary classification). Dataset files not present in workspace.
- **Target Seeds:** $N = 30$ target or the 5 fixed seeds: `[42, 123, 456, 789, 1024]`.
- **Drift Scenarios Specified:**
  1. `Stable` (No change in $P(X)$ or $P(y|X)$).
  2. `Covariate Drift` ($P(X)$ changes, $P(y|X)$ invariant).
  3. `Prior Drift` ($P(y)$ shifts).
  4. `Concept Drift / Degradation` ($P(y|X)$ shifts, labeled performance falls).
  5. `Recurring Drift` ($C_1 \rightarrow C_2 \rightarrow C_1$).
  6. `Transient vs. Persistent Drift`.

---

## 9. HISTORICAL RESULTS AVAILABILITY & INTEGRITY

A rigorous inspection of all directories, CSV files, JSON files, and joblib artifacts was conducted:

### 9.1 Verified Existing Results (ELEC2 Baseline)
The only verified, authentic experiment results in the repository are in `amda_notebook.ipynb/elec2_artifacts/`:

1. **Model Comparison (`elec2_model_comparison.csv`):**
   - **Random Forest (Tuned):** Accuracy: $81.11\%$, Precision: $78.91\%$, Recall: $75.75\%$, Macro-F1: $77.29\%$, ROC-AUC: $0.8906$.
   - **Random Forest (Baseline):** Accuracy: $81.12\%$, Precision: $80.29\%$, Recall: $73.59\%$, Macro-F1: $76.79\%$, ROC-AUC: $0.8923$.
   - **XGBoost (Tuned):** Accuracy: $80.80\%$, Precision: $80.35\%$, Recall: $72.50\%$, Macro-F1: $76.22\%$, ROC-AUC: $0.8903$.
   - **XGBoost (Baseline):** Accuracy: $79.57\%$, Precision: $79.65\%$, Recall: $69.69\%$, Macro-F1: $74.34\%$, ROC-AUC: $0.8771$.
   - **Decision Tree (Tuned):** Accuracy: $76.70\%$, Precision: $75.04\%$, Recall: $67.61\%$, Macro-F1: $71.13\%$, ROC-AUC: $0.8393$.
   - **Logistic Regression (Tuned):** Accuracy: $75.60\%$, Precision: $72.45\%$, Recall: $68.62\%$, Macro-F1: $70.48\%$, ROC-AUC: $0.8279$.
   - **SGD Classifier (Tuned):** Accuracy: $75.86\%$, Precision: $75.05\%$, Recall: $64.60\%$, Macro-F1: $69.43\%$, ROC-AUC: $0.8195$.

2. **Final Model Holdout Test Metrics (`elec2_model_metadata.json`):**
   - **Selected Champion Model:** Random Forest (Tuned, 200 estimators, min_samples_leaf=4, class_weight='balanced').
   - **Holdout Test Accuracy:** $0.8154$ ($81.54\%$)
   - **Holdout Test Precision:** $0.7932$ ($79.32\%$)
   - **Holdout Test Recall:** $0.7646$ ($76.46\%$)
   - **Holdout Test F1-Score:** $0.7786$ ($77.86\%$)
   - **Holdout Test ROC-AUC:** $0.8973$ ($89.73\%$)
   - **Dimensionality Reduction:** PCA with 9 components preserving $95.66\%$ explained variance.

3. **Test Errors Dataset (`elec2_test_errors.csv`):**
   - 1,728 misclassified holdout test instances with predicted probabilities, confidence scores, and raw feature values.

### 9.2 Verification of the "560-Run Phase 4B Experiment"
- **Manifests Found:** **0**.
- **Execution Run Records Found:** **0**.
- **Artifact Files Found:** **0**.
- **Audit Conclusion:** The 560-run matrix ($2 \text{ datasets} \times 8 \text{ policy variants} \times 7 \text{ drift scenarios} \times 5 \text{ seeds} = 560 \text{ runs}$) was designed in the research protocol draft but **has not yet been executed**.
- **Confirmation from Author Drafts:**
  - `AMDA_IEEE_Paper_Skeleton.docx`, Paragraph 561: *"No results are reported in this draft. Every value below is to be inserted from actual experiments."*
  - `AMDA_IEEE_Paper_Skeleton.docx`, Table XVIII: *"Software pipeline is functional: UNVERIFIED; End-to-end lifecycle is functional: UNVERIFIED; All four actions are reachable: UNVERIFIED."*
  - `AMDA_IEEE_Research_Paper.docx`, Paragraph 228: *"All entries in Table V are placeholders pending verification against the corresponding experimental logs..."*

In adherence to strict scientific integrity constraints (Constraint 7 & 16), **no fabricated numbers will be presented**. We will build the exact execution and aggregation engine to run and generate these tables from real executions.

---

## 10. EXISTING RESULT TABLES & AGGREGATION SCRIPTS

- **Existing Aggregation Scripts:** None found in the workspace.
- **Existing Tabular Files:** Only `elec2_artifacts/elec2_model_comparison.csv`.
- **Target Tables to be Generated by AMDA Reporting Engine:**
  - `Table 0`: Run Completeness & State Distribution (Planned vs Completed vs Failed vs Skipped).
  - `Table 1`: Dataset & Experimental Configuration.
  - `Table 2`: Predictive Performance Comparison (Accuracy, F1, AUC, Precision, Recall).
  - `Table 3`: Drift Detection Evidence (Feature-level and aggregate KS, W1, JS, PSI).
  - `Table 4`: Adaptation Policy Comparison (#RETRAIN, #UPDATE, #REUSE, #SKIP, Candidate Acceptance Rate).
  - `Table 5`: Adaptation Effectiveness (Pre- vs Post-adaptation performance recovery).
  - `Table 6`: Policy Utility & Decision Evidence.
  - `Table 7`: Candidate Validation & Model Promotion Lineage.
  - `Table 8`: Ablation Study (A0 vs A1–A6).
  - `Table 9`: Computational Runtime & Cost Comparison.
  - `Table 10`: Reproducibility Manifest (Config hashes, seeds, code versions, artifact hashes).
  - `Table 11`: Statistical Significance (Friedman omnibus test, Wilcoxon signed-rank pairwise test with Holm–Bonferroni correction).
  - `Table 12`: Final Research Synthesis & Hypothesis Verification (H1–H4).

---

## 11. RESEARCH RISKS & TECHNICAL DEBT

1. **Airflow Remnants:** Legacy references to Apache Airflow in early notes must be completely excised; AMDA relies on LangGraph for workflow coordination and Supabase for state persistence.
2. **Model Update Incompatibility:** Tree ensembles (Random Forest, XGBoost) do not support genuine incremental updates. Attempting to run `partial_fit()` on them will crash. AMDA must enforce strict model-capability gating so `UPDATE` is routed only to compatible estimators (e.g., `SGDClassifier`), falling back to `RETRAIN` or `REUSE` for tree ensembles.
3. **Severity Threshold Discrepancy:** The Shakhovska & Pukach (2025) paper cites $\theta_2 = 0.10$ in its body text and $0.15$ in a table caption. AMDA parameterizes this threshold in configuration with $0.10$ as default and supports empirical sensitivity sweeps.
4. **Unsupervised vs. Supervised Drift Conflation:** Distributional drift in $P(X)$ does not imply performance degradation in $P(y|X)$. AMDA's evidence engine must strictly decouple unsupervised drift statistics from supervised predictive degradation $\Delta_t$.
5. **Execution Budget for 560 Runs:** Executing 560 complete training/adaptation runs requires verification of machine resources, timeouts, and batch checkpointing. A modular runner with persistent progress logging is necessary to avoid corrupted partial runs.

---

## 12. PROPOSED IMPLEMENTATION PLAN

We propose implementing AMDA in strict accordance with the approved phased roadmap:

```mermaid
flowchart LR
    P0["Phase 0<br/>Audit & Baseline<br/>(COMPLETED)"] --> P1["Phase 1<br/>Architecture & Supabase"]
    P1 --> P2["Phase 2<br/>Supervised ML Lifecycle"]
    P2 --> P3["Phase 3<br/>Mathematical Monitoring & Policy"]
    P3 --> P4["Phase 4<br/>LangGraph & Groq Agents"]
    P4 --> P5["Phase 5<br/>Explainable AI (XAI)"]
    P5 --> P6["Phase 6<br/>Frontend Dashboard"]
    P6 --> P7["Phase 7<br/>Research Tables & Experiments"]
    P7 --> P8["Phase 8<br/>Hardening & E2E Verification"]
```

- **Phase 1 — Architecture, Contracts & Supabase Schema:**
  Initialize Git; create `pyproject.toml`, directory structure, typed configuration system (`protocol_v1.yaml`, dataset configs), Supabase PostgreSQL migrations (24 tables + RLS), and API contracts.
- **Phase 2 — Dataset & Supervised ML Lifecycle:**
  Modularize `src/amda/data/` and `src/amda/models/`; integrate MLflow and DVC; test end-to-end model training, validation, holdout evaluation, and registry persistence.
- **Phase 3 — Mathematical Monitoring & Deterministic Policy:**
  Implement `src/amda/monitoring/` (KS, W1, JS, PSI, severity, degradation) and `src/amda/policy/` (engine, validators, utility, 4 actions). Build unit tests verifying mathematical correctness independently of any LLM.
- **Phase 4 — LangGraph & Groq Agent Orchestration:**
  Implement LangGraph workflow graph, state schema, deterministic tool bindings, Groq interpretation node, and safe deterministic fallback.
- **Phase 5 — Explainable AI (XAI):**
  Implement SHAP, permutation importance, class-wise error analysis, and decision explanation generator.
- **Phase 6 — Frontend Dashboard:**
  Implement React + TypeScript application with Tailwind CSS covering all 17 views (Overview, Datasets, Training, Monitoring, Policy, LangGraph Viewer, XAI, Research Results, etc.).
- **Phase 7 — Research Experiments, Analysis & Result Tables:**
  Implement the experiment execution matrix runner, reconciliation pipeline, statistical tests (Friedman, Wilcoxon + Holm), and export pipeline generating Tables 0–12 in CSV, Markdown, and LaTeX.
- **Phase 8 — Hardening, E2E Testing & Release:**
  Run end-to-end integration tests, security checks, and document research provenance.

---

## 13. FILE-BY-FILE CHANGE PLAN

### A. New Modules to Create

```text
AMDA/
├── pyproject.toml
├── .env.example
├── .gitignore
├── protocol_v1.yaml
├── configs/
│   ├── datasets/
│   │   ├── elec2.yaml
│   │   └── mimic.yaml
│   ├── policies/
│   │   ├── default_amda.yaml
│   │   └── ablations.yaml
│   ├── models/
│   │   ├── random_forest.yaml
│   │   ├── xgboost.yaml
│   │   └── sgd.yaml
│   └── experiments/
│       ├── reachability.yaml
│       └── matrix_560.yaml
├── src/amda/
│   ├── __init__.py
│   ├── config/
│   │   ├── __init__.py
│   │   ├── loader.py
│   │   └── validation.py
│   ├── data/
│   │   ├── __init__.py
│   │   ├── ingestion.py
│   │   ├── profiling.py
│   │   ├── schema.py
│   │   ├── validation.py
│   │   └── preprocessing.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── registry.py
│   │   ├── training.py
│   │   ├── prediction.py
│   │   └── evaluation.py
│   ├── monitoring/
│   │   ├── __init__.py
│   │   ├── drift_metrics.py
│   │   ├── performance_metrics.py
│   │   ├── severity.py
│   │   ├── staleness.py
│   │   └── windows.py
│   ├── policy/
│   │   ├── __init__.py
│   │   ├── engine.py
│   │   ├── conditions.py
│   │   ├── utility.py
│   │   ├── actions.py
│   │   ├── models.py
│   │   ├── compatibility.py
│   │   └── candidate_validation.py
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── state.py
│   │   ├── graph.py
│   │   ├── schemas.py
│   │   ├── checkpointing.py
│   │   ├── nodes/
│   │   │   ├── __init__.py
│   │   │   ├── evidence_collector.py
│   │   │   ├── policy_evaluator.py
│   │   │   ├── action_executor.py
│   │   │   └── groq_explainer.py
│   │   ├── tools/
│   │   │   ├── __init__.py
│   │   │   ├── drift_tools.py
│   │   │   ├── policy_tools.py
│   │   │   └── registry_tools.py
│   │   └── prompts/
│   ├── explainability/
│   │   ├── __init__.py
│   │   ├── feature_importance.py
│   │   ├── permutation.py
│   │   ├── shap_explainer.py
│   │   ├── error_analysis.py
│   │   └── decision_explainer.py
│   ├── integrations/
│   │   ├── __init__.py
│   │   ├── supabase.py
│   │   ├── mlflow.py
│   │   ├── dvc.py
│   │   └── groq.py
│   ├── persistence/
│   │   ├── __init__.py
│   │   ├── repositories/
│   │   └── audit.py
│   ├── reporting/
│   │   ├── __init__.py
│   │   ├── result_loader.py
│   │   ├── validation.py
│   │   ├── aggregation.py
│   │   ├── statistical_tests.py
│   │   ├── table_generator.py
│   │   └── exporters.py
│   └── api/
│       ├── __init__.py
│       ├── main.py
│       ├── dependencies.py
│       ├── routes/
│       │   ├── projects.py
│       │   ├── datasets.py
│       │   ├── models.py
│       │   ├── monitoring.py
│       │   ├── policy.py
│       │   ├── workflows.py
│       │   ├── research.py
│       │   └── xai.py
│       └── schemas/
├── supabase/
│   ├── config.toml
│   ├── migrations/
│   │   ├── 20261018000001_core_schema.sql
│   │   ├── 20261018000002_monitoring_and_policy.sql
│   │   ├── 20261018000003_orchestration_and_audit.sql
│   │   └── 20261018000004_research_tables.sql
│   └── seed.sql
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── src/
├── tests/
│   ├── unit/
│   │   ├── test_drift_metrics.py
│   │   ├── test_performance_metrics.py
│   │   ├── test_policy_engine.py
│   │   ├── test_preprocessing.py
│   │   └── test_table_generator.py
│   ├── integration/
│   └── e2e/
├── experiments/
│   ├── runners/
│   │   ├── run_reachability.py
│   │   └── run_matrix.py
│   ├── manifests/
│   └── analysis/
└── docs/
    ├── audit/
    │   └── REPOSITORY_AUDIT.md
    ├── architecture/
    └── research/
```

### B. Existing Files to Preserve Immutably
- `amda_notebook.ipynb/electricity-normalized.csv`
- `amda_notebook.ipynb/elec2_artifacts/*`
- `amda_notebook.ipynb/ELEC2_complete_ML_pipeline.ipynb`
- `faltu/AMDA_IEEE_Paper_Skeleton.docx`
- `faltu/AMDA_IEEE_Research_Paper.docx`
- `faltu/Literature survey.docx`
- `faltu/flowchart.xml`
- `research_papers_google_scholar/*.pdf`

---

## 14. POTENTIAL INCOMPATIBILITIES & UNRESOLVED DECISIONS

1. **Python Virtual Environment:**
   - The global environment currently has Python 3.14 with minimal packages. A dedicated virtual environment (`.venv`) should be created to host required dependencies (`scikit-learn`, `fastapi`, `pydantic`, `pandas`, `numpy`, `scipy`, `langgraph`, `langchain-groq`, `shap`, `supabase`, `mlflow`, `pytest`).
2. **MIMIC Dataset Access / Substitution:**
   - `electricity-normalized.csv` is present. MIMIC is a restricted-access clinical dataset requiring credentialed PhysioNet approval. For reproducible automated research benchmarks, should we support a standard open clinical/healthcare drift benchmark or synthetic clinical drift stream derived from MIMIC schema?
3. **Execution Approval for 560-Run Matrix:**
   - In accordance with Constraint 19 ("Do not run a potentially expensive experiment matrix without first verifying its configuration, resource requirements and approval status"), the 560-run matrix will be staged with a 4-run Reachability Smoke Test first, followed by approval before the full matrix run.

---

## 15. VERIFICATION COMMANDS EXECUTED DURING AUDIT

The following commands were run in the workspace to gather empirical evidence for this audit:

```bash
# 1. Directory and file discovery
pwd && ls -la
find . -maxdepth 4 -not -path '*/.*'
find . -type f
find . -type d

# 2. Config and data file search
find . -name "*.yaml" -o -name "*.yml" -o -name "*.py" -o -name "*.json" -o -name "*.csv"

# 3. Git repository check
git status; git branch -a; git log -n 5 2>&1

# 4. Docx text and paragraph extraction
python3 -c "import zipfile, xml.etree.ElementTree as ET..." (extracted and parsed all paragraphs)

# 5. ELEC2 artifact and metadata inspection
cat amda_notebook.ipynb/elec2_artifacts/elec2_model_metadata.json
cat amda_notebook.ipynb/elec2_artifacts/elec2_model_comparison.csv
head -n 5 amda_notebook.ipynb/elec2_artifacts/elec2_test_errors.csv

# 6. Architecture and flowchart parsing
head -n 50 faltu/flowchart.xml (extracted 8 swimlanes and node definitions)

# 7. Test discovery
python3 -m unittest discover . 2>&1

# 8. Environment and dependency checks
python3 --version
python3 -m pip list
which node; which npm; which git; node -v; npm -v; git --version
which supabase
```

---

## AUDIT SIGN-OFF & APPROVAL GATE

**Status:** Phase 0 (Audit) is Complete.  
**Deliverable:** `docs/audit/REPOSITORY_AUDIT.md` has been created.  
**Strict Mandate:** In compliance with Part 17 and Part 19 of the master implementation instructions:

> **"STOP after Phase 0. Show me the audit and wait for my approval."**  
> **"Do not begin implementation, install dependencies, alter configurations, change formulas, execute expensive experiments or modify frozen artifacts before the audit has been presented and approved."**

Awaiting explicit user review and approval before proceeding to Phase 1.
