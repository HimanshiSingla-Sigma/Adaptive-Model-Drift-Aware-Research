# AMDA: System Architecture & Engineering Blueprint

## Adaptive Model Drift-Aware Autonomous MLOps Platform

AMDA is a dataset-agnostic, research-grade adaptive MLOps system that connects continuous multidimensional feature drift detection, predictive-performance degradation tracking, deterministic adaptation policies (Algorithm 1), supervised ML execution, LangGraph agentic orchestration, TreeSHAP feature attributions, Groq LLM synthesis, Supabase persistence, and a modern React/TypeScript dashboard.

---

## 1. High-Level Architectural Topology

```mermaid
flowchart TD
    subgraph Data Layer
        D1[(Raw Stream Batches)] --> D2[Data Ingestion & SHA-256 Hashing]
        D2 --> D3[Leakage-Safe Preprocessor & Scaling]
        D3 --> D4[Sliding & Tumbling Windows]
    end

    subgraph Mathematical Monitoring
        D4 --> M1[Kolmogorov-Smirnov Statistic with p-value]
        D4 --> M2[Normalized Wasserstein-1 Distance]
        D4 --> M3[Jensen-Shannon Divergence]
        D4 --> M4[Population Stability Index]
        M1 & M2 & M3 --> M5["Composite Severity: S = 0.4 d_KS + 0.3 d_W + 0.3 d_JS"]
        D4 --> M6[Predictive Performance Monitor: Macro-F1 / ROC-AUC]
        D4 --> M7[Model Staleness & Temporal Decay]
    end

    subgraph Deterministic Adaptation Engine
        M5 & M6 & M7 --> E1[Evidence Object Assembler E_t]
        E1 --> E2{"Algorithm 1 Deterministic Policy"}
        E2 -- Stable / Negligible --> A1[Action: SKIP]
        E2 -- Historical Recurrence --> A2[Action: REUSE]
        E2 -- Moderate & Compatible --> A3[Action: UPDATE]
        E2 -- Severe Novel Drift --> A4[Action: RETRAIN]
    end

    subgraph Execution & Validation Gate
        A4 --> X1[Train Candidate Model]
        A3 --> X2[Incremental SGD partial_fit]
        A2 --> X3[Switch to Historical Model]
        A1 --> X4[Preserve Incumbent Model]
        X1 & X2 --> V1{"Holdout Validation Gate: Delta >= +0.0100"}
        V1 -- Passed --> V2[Promote / Register Version]
        V1 -- Failed --> V3[Reject Candidate & Keep Incumbent]
    end

    subgraph Explainable AI & Agent Synthesis
        V2 & V3 & X3 & X4 --> XAI1[TreeSHAP Global & Local Feature Attributions]
        XAI1 --> XAI2[Permutation Feature Importance]
        XAI2 --> XAI3[Quartile Error Slice Analysis]
        XAI3 --> AG1[LangGraph 9-Node Orchestration Engine]
        AG1 --> AG2[Groq LLaMA-3.3 Evidence Synthesis]
        AG1 --> AG3[Deterministic Fallback: A5_AMDA_NO_LLM]
    end

    subgraph Persistence & Client Interfaces
        AG2 & AG3 --> P1[Supabase PostgreSQL / LocalMemoryStore Fallback]
        AG2 & AG3 --> P2[MLflow Run Tracking & DVC Data Versioning]
        P1 --> API[FastAPI REST API: /api/v1/*]
        API --> UI[React 19 + TypeScript Scientific Dashboard: /dashboard]
    end
```

---

## 2. Core Technological Components

| Layer | Implementation | Key Capabilities |
|---|---|---|
| **Mathematical Monitoring** | `scipy.stats`, `scipy.spatial.distance` | KS statistic ($d_{\mathrm{KS}}$), asymptotic $p$-value, normalized Wasserstein-1 ($d_{\mathrm{W}}$), JS divergence ($d_{\mathrm{JS}}$), PSI |
| **Deterministic Policy** | Pure Python (`AMDAEngine`) | Algorithm 1 evaluation, 4 action gates, utility calculation, estimator capability guarding |
| **ML Lifecycle** | `scikit-learn` | Leakage-safe preprocessing, PCA feature engineering, Random Forest, Logistic Regression, SGDClassifier |
| **Orchestration** | `langgraph` (v0.2+) | 9-node state graph, conditional branching, candidate validation gate, immutable audit trace |
| **Explainable AI** | `shap`, `scikit-learn` | TreeSHAP explainer, Permutation Importance with variance, Quartile Error Slicing |
| **Evidence Synthesis** | Groq (`langchain-groq`) | LLaMA-3.3-70b-versatile natural language evidence synthesis; rule-based fallback (`A5_AMDA_NO_LLM`) |
| **Persistence** | Supabase Cloud + LocalMemoryStore | Dual-engine repository pattern; 24 relational tables across 4 migrations |
| **Tracking & Versioning** | MLflow + DVC | Run parameters, holdout metrics, model artifacts, cryptographic SHA-256 / MD5 tracking |
| **REST API** | FastAPI + Pydantic v2 | 8 domain routers, OpenAPI/Swagger docs, CORS, content-negotiated root endpoint |
| **Frontend UI** | React 19 + TypeScript + Vite | 7 scientific tabs, dark mode, Lucide icons, paper-ready exports (LaTeX, Markdown, CSV, JSON) |

---

## 3. Mathematical Drift Formulations

### 3.1 Composite Drift Severity
Following Shakhovska & Pukach (2025), aggregate drift severity $S$ across $D$ features is defined as:
$$S = \frac{1}{D} \sum_{i=1}^D \left[ \alpha \cdot d_{\mathrm{KS}}^{(i)} + \beta \cdot d_{\mathrm{W}}^{(i)} + \gamma \cdot d_{\mathrm{JS}}^{(i)} \right]$$
where the frozen protocol parameters are:
- $\alpha = 0.40$ (Kolmogorov-Smirnov weight)
- $\beta = 0.30$ (Normalized Wasserstein-1 weight)
- $\gamma = 0.30$ (Jensen-Shannon divergence weight)
- $\alpha + \beta + \gamma = 1.00$

### 3.2 Severity Decision Boundaries
- $S < \theta_1 = 0.05$: **Low / Negligible Drift** (Safe for `SKIP` or `REUSE`)
- $\theta_1 \le S < \theta_2 = 0.10$: **Moderate Drift** (Eligible for incremental `UPDATE` on capable estimators)
- $S \ge \theta_2 = 0.10$: **Severe Drift** (Mandates candidate `RETRAIN`)

### 3.3 Candidate Holdout Validation Gate
Candidate models must exceed the active incumbent by a non-trivial performance margin:
$$\Delta_{\mathrm{Holdout}} = \mathrm{Score}_{\mathrm{candidate}} - \mathrm{Score}_{\mathrm{incumbent}} \ge \delta_{\mathrm{margin}} = +0.0100$$

---

## 4. Policy Execution Rules (Algorithm 1)

1. **Gate 1 (Data Quality):** If sample count $N < 50$ or nullity checks fail, action is forced to `SKIP`.
2. **Gate 2 (Stability):** If drift $S < 0.05$ and performance degradation $< 0.05$, action is `SKIP` (preserve active model without adaptation overhead).
3. **Gate 3 (Recurrence):** If a compatible historical concept is detected ($\text{Similarity} \ge 0.85$), action is `REUSE`.
4. **Gate 4 (Incremental Update):** If $\theta_1 \le S < \theta_2$, labels are present, and the active estimator supports partial fitting (e.g. `SGDClassifier`), action is `UPDATE`. Non-incremental estimators (`RandomForestClassifier`) are strictly blocked from `UPDATE`.
5. **Gate 5 (Full Retraining):** If $S \ge \theta_2$ or severe performance degradation occurs ($\tau \ge 0.10$), action is `RETRAIN`.
6. **Strict Label Independence:** When labels are delayed or absent, predictive performance degradation is marked `UNAVAILABLE` without crashing, and decisions are evaluated using distributional drift severity.

---

## 5. Security & Isolation Guarantee
- **No Client Credentials:** Groq API keys and Supabase service-role secrets are never exposed to the frontend browser bundle.
- **Authoritative Determinism:** LLM synthesis is strictly *post hoc*; LLM inference never selects or overrides the deterministic adaptation decision.
- **Airflow-Free:** Zero Apache Airflow dependencies across all modules and environments.
