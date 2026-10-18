# AMDA — DETERMINISTIC ADAPTATION POLICY SPECIFICATION

**Document Version:** 1.0.0  
**Phase:** 3 (Policy Engine)  
**Date:** October 18, 2026  

---

## 1. Action Semantics & Operational Execution

| Action | Necessary Prerequisites | Operational Execution | Final State |
|---|---|---|---|
| **`RETRAIN`** | High drift ($S \ge \theta_2$) OR severe degradation ($\Delta_t \ge \tau_{\mathrm{perf}}$), sample count $\ge N_{\mathrm{min}}$, resource budget allows. | Full pipeline training on accumulated data with cross-validation. Holdout candidate validation. | If validated and approved: Promotes candidate to active incumbent; parent-child lineage recorded. |
| **`UPDATE`** | Moderate drift ($\theta_1 \le S < \theta_2$), labels available ($\ge N_{\mathrm{upd}}$), estimator supports `partial_fit` (`cap_inc(M) == True`). | Executes `partial_fit()` on incumbent copy. Validates on holdout window. | If validated: Promotes updated model as new minor version; incumbent archived. |
| **`REUSE`** | High concept similarity ($\ge \tau_{\mathrm{sim}}$) to registered concept, passes **Compatibility Gate** (5-point schema invariance). | Loads historical artifact from registry. Evaluates on current window ($\text{gain} \ge \delta_{\mathrm{margin}}$). | If validated: Promotes historical model as active incumbent; links reuse event in audit. |
| **`SKIP`** | Low drift ($S < \theta_1$), stable performance ($\Delta_t < \tau_{\mathrm{perf}}$), insufficient data quality, or expected utility does not justify cost. | Retains current incumbent unchanged. No training or deployment operations executed. | Execution logs record the exact skip rationale; active model remains invariant. |

---

## 2. Algorithm 1: Authoritative Deterministic Decision Logic

```text
Algorithm 1: Authoritative AMDA Decision Priority
Input: Evidence Object E_t = {quality, drift, severity S, performance P, staleness, candidate_history, costs}
Output: Authoritative Action a* in {RETRAIN, UPDATE, REUSE, SKIP}, Rationale

1.  IF NOT E_t.data_quality_valid OR E_t.sample_count < N_min:
        RETURN (SKIP, "Data quality invalid or sample count insufficient for safe adaptation")

2.  IF E_t.labels_available AND E_t.degradation < tau_perf AND E_t.severity < theta_1:
        RETURN (SKIP, "Performance stable and drift severity below threshold")

3.  IF policy_variant != 'A1' AND E_t.has_compatible_historical_concept:
        IF U(REUSE) > U(SKIP):
            RETURN (REUSE, "Compatible historical concept matched (Sim >= 0.85); REUSE maximizes utility")

4.  IF E_t.supports_incremental_update AND E_t.labels_available:
        IF (theta_1 <= E_t.severity < theta_2) OR (tau_perf_moderate <= E_t.degradation < tau_perf_severe):
            IF U(UPDATE) > U(SKIP):
                RETURN (UPDATE, "Incremental update supported and justified by moderate drift/degradation")

5.  IF (E_t.severity >= theta_2) OR (E_t.degradation >= tau_perf_severe):
        IF E_t.budget_allows_retraining:
            IF U(RETRAIN) > U(SKIP):
                RETURN (RETRAIN, "Full retraining justified by high drift severity or severe degradation")

6.  RETURN (SKIP, "No adaptation criterion satisfied or expected utility does not exceed cost; incumbent retained")
```

---

## 3. Strict Decoupling from Groq LLM

1. **Numerical Invariance:** Policy evaluation evaluates solely numerical Python objects (`EvidenceObject`).
2. **Authority:** The output `PolicyDecision.selected_action` is authoritative. Groq receives this output *post hoc* to generate natural language explanations and cannot alter the selected action.
3. **Execution Safety:** If Groq is completely disabled, times out, or errors, the policy execution executes with zero operational difference (`A5_AMDA_NO_LLM` equivalent).
