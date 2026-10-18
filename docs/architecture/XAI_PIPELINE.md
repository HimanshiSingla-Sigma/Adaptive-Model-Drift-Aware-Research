# AMDA — EXPLAINABLE AI (XAI) PIPELINE & DECISION EXPLANATIONS

**Document Version:** 1.0.0  
**Phase:** 1 (Architecture & System Design)  
**Date:** October 18, 2026  

---

## 1. Five Distinct Explanation Modalities

```mermaid
flowchart TD
    subgraph ModelLevel["1. Model-Level Explainability"]
        TreeModels["Fitted Model (RF, XGB, LogReg)"] --> SHAP_Global["TreeExplainer / KernelExplainer (Global SHAP)"]
        TreeModels --> Permutation["Permutation Feature Importance"]
        TreeModels --> NativeImp["Model-Native Importance (Gini / Weights)"]
    end

    subgraph InstanceLevel["2. Prediction & Local Explainability"]
        SingleInstance["Single Prediction Query"] --> SHAP_Local["Local Shapley Value Attribution"]
        SHAP_Local --> Waterfall["Waterfall & Force Plot Payloads"]
    end

    subgraph ErrorLevel["3. Error & Class-Wise Diagnostics"]
        HoldoutTest["Holdout / Test Errors (e.g. 1,728 ELEC2 Errors)"] --> MisclassProfile["Misclassification Analysis & Subgroup Profiling"]
        MisclassProfile --> ConfAnalysis["Confidence Distribution & Calibration"]
    end

    subgraph DriftLevel["4. Feature Drift Explanations"]
        DriftMetrics["Per-Feature KS, W1, JS, PSI Scores"] --> DriftRanking["Rank Features by Drift Magnitude"]
        DriftRanking --> DistComparison["Reference vs Current Empirical Histogram Overlays"]
    end

    subgraph DecisionLevel["5. Adaptation Decision Explainability"]
        PolicyEvidence["Evidence Snapshot: Severity S, Degradation, Costs, Compatibility"] --> DecisionBreakdown["Action Selection Rationale & Rejected Alternatives"]
        DecisionBreakdown --> GroqNarrative["Groq Natural Language Explanation (Human Readable)"]
    end
```

---

## 2. Mathematical Formulations

### 2.1 Permutation Feature Importance
For scoring metric $S$ (e.g., Macro-F1), fitted model $f$, feature matrix $X$, and ground truth $y$:
$$I_j = S(f, X, y) - S(f, \pi_j(X), y)$$
where $\pi_j(X)$ denotes the feature matrix with column $j$ randomly permuted across $B$ repetitions:
$$\bar{I}_j = \frac{1}{B} \sum_{b=1}^B I_{j, b}, \quad \sigma_j = \sqrt{\frac{1}{B-1} \sum_{b=1}^B (I_{j, b} - \bar{I}_j)^2}$$

### 2.2 Shapley Values (SHAP)
For feature set $N$ of size $M$, the attribution $\phi_i$ of feature $i$ to prediction $f(x)$ is:
$$\phi_i(v) = \sum_{S \subseteq N \setminus \{i\}} \frac{|S|! \, (M - |S| - 1)!}{M!} \left[ v(S \cup \{i\}) - v(S) \right]$$
- **TreeExplainer:** Used for tree models (`RandomForestClassifier`, `XGBClassifier`) for exact polynomial-time Shapley attribution.
- **LinearExplainer / KernelExplainer:** Used for `LogisticRegression` and `SGDClassifier`.

---

## 3. Adaptation Decision Explanation Payload Schema

For every adaptation decision, the system compiles a deterministic explanation payload:

```json
{
  "decision_id": "uuid",
  "selected_action": "RETRAIN",
  "policy_variant": "A0",
  "evidence": {
    "aggregate_drift_severity": 0.1425,
    "severity_threshold_theta_2": 0.1000,
    "performance_degradation": "UNAVAILABLE",
    "labels_available": false,
    "sample_count": 500,
    "top_drifting_features": [
      {"feature": "nswprice", "ks_stat": 0.245, "p_value": 0.0001, "psi": 0.312},
      {"feature": "vicprice", "ks_stat": 0.188, "p_value": 0.0024, "psi": 0.220}
    ]
  },
  "feasible_actions": ["RETRAIN", "SKIP"],
  "rejected_alternatives": {
    "UPDATE": "Incumbent RandomForestClassifier does not support incremental learning",
    "REUSE": "No historical concept in repository matched current distribution (Sim < 0.85)",
    "SKIP": "Drift severity 0.1425 exceeds threshold theta_2 (0.1000); utility of retrain exceeds skip"
  },
  "utility_calculations": {
    "U_retrain": 0.6425,
    "U_skip": -0.2000
  },
  "groq_synthesis": {
    "summary": "Full model retraining was triggered because high distribution drift (severity S = 0.1425) was detected in electricity price features (nswprice, vicprice), exceeding the policy threshold of 0.10. Incremental update was infeasible because the active Random Forest does not support partial_fit.",
    "model_used": "llama-3.3-70b-versatile",
    "provider": "groq"
  }
}
```
