# AMDA — END-TO-END APPLICATION FLOW & WORKFLOW ARCHITECTURE

**Document Version:** 1.0.0  
**Phase:** 1 (Architecture & System Design)  
**Date:** October 18, 2026  

---

## 1. High-Level Application Flow

The AMDA platform connects 4 distinct, cohesive workflows:

```mermaid
flowchart TD
    A[Start AMDA] --> B[Authenticate User]
    B --> C[Select or Create Project]
    C --> D[Ingest Dataset]
    D --> E[Validate Schema & Profile Data]
    E --> F{Dataset Valid?}
    F -- No --> G[Display Data Quality Errors]
    G --> D
    F -- Yes --> H[Configure Target, Preprocessing & Task]
    H --> I[Run Supervised Training & CV]
    I --> J[Evaluate on Validation & Holdout Sets]
    J --> K[Register Model Version & Pipeline]
    
    K --> L[Define Reference Monitoring Window]
    L --> M[Ingest Production Current Window]
    M --> N[Compute Multi-Metric Drift: KS, W1, JS, PSI]
    N --> O{Ground Truth Labels Available?}
    O -- Yes --> P[Compute Performance & Degradation Delta_t]
    O -- No --> Q[Mark Performance UNAVAILABLE]
    P --> R[Assemble Evidence Object E_t]
    Q --> R
    
    R --> S[Load Immutable Policy Version]
    S --> T[Evaluate Deterministic AMDA Policy]
    T --> U{Authoritative Action}
    
    U -- SKIP --> V[Log Skip Rationale & Preserve Incumbent]
    U -- REUSE --> W[Load Historical Model & Run Compatibility Gate]
    U -- UPDATE --> X[Run partial_fit on Compatible Estimator]
    U -- RETRAIN --> Y[Execute Full Retraining Pipeline]
    
    W --> Z{Candidate Validated?}
    X --> Z
    Y --> Z
    
    Z -- Rejected --> AA[Reject Candidate & Retain Incumbent]
    Z -- Passed --> AB{Human Approval Required?}
    
    AB -- Yes --> AC[Create Approval Request]
    AC --> AD{Approved by Reviewer?}
    AD -- No --> AA
    AD -- Yes --> AE[Promote Candidate as Active Incumbent]
    AB -- No --> AE
    
    V --> AF[Persist Decision, Execution & Audit Log]
    AA --> AF
    AE --> AF
    
    AF --> AG[Compute SHAP & Permutation Explanations]
    AG --> AH[Synthesize Decision Summary with Groq]
    AH --> AI[Update Real-Time Dashboard & Lineage]
    AI --> AJ[Generate Research Result Tables & Reports]
```

---

## 2. Four Connected Workflows

### A. Supervised Training Workflow
1. **Dataset Ingestion:** Upload CSV/Parquet dataset with metadata.
2. **Data Profiling & Quality Validation:** Detect null rates, column types, duplicate rows, class imbalance.
3. **Leakage-Safe Preprocessing:** Split dataset into Train, Validation, and Test subsets before fitting any transformer. Fit imputers, scalers, feature selectors, and PCA solely on training data.
4. **Candidate Generation & Tuning:** Train Logistic Regression, Decision Tree, Random Forest, SGDClassifier, and XGBoost using Stratified K-Fold CV.
5. **Model Registration:** Package best validation candidate with feature transformation pipeline into `model_versions` with metrics signature and SHA-256 artifact hash.

### B. Continuous Monitoring Workflow
1. **Reference Window Definition:** Select training or validation data as reference baseline.
2. **Current Window Ingestion:** Receive streaming or micro-batch production data.
3. **Statistical Drift Measurement:** Compute feature-level $D_{KS}$, normalized $d_W$, bounded $d_{JS}$, and $PSI$.
4. **Drift Severity Aggregation:** Calculate $S = 0.4 d_{KS} + 0.3 d_W + 0.3 d_{JS}$.
5. **Performance Tracking:** If labels exist, calculate Macro-F1, Accuracy, ROC-AUC and compute relative degradation $\Delta_t$. If labels are absent, strictly flag as unavailable.

### C. Deterministic Adaptation Workflow
1. **Evidence Assembly:** Construct immutable evidence record $E_t$.
2. **Deterministic Evaluation:** Apply Algorithm 1 conditions; calculate utility $U(a \mid E_t)$.
3. **Action Gating:** Verify update compatibility (`SGDClassifier` supports `partial_fit`; tree ensembles strictly route to `RETRAIN` or `REUSE`).
4. **Execution:** Run selected action under idempotency constraints.
5. **Candidate Validation Gate:** Compare candidate against incumbent on holdout window ($\ge \delta_{\mathrm{margin}}$).
6. **Promotion & Rollback:** Promote validated model or rollback on failure.

### D. Explanation & Research Workflow
1. **Explainable AI:** Generate SHAP values, permutation importances, and misclassification error breakdowns.
2. **Groq Interpretation:** Natural language explanation summarizing verified evidence and decision rationale.
3. **Research Aggregation:** Reconcile manifests against stored runs, verify completeness rates, run statistical tests (Friedman, Wilcoxon + Holm), and export LaTeX, Markdown, and CSV tables.
