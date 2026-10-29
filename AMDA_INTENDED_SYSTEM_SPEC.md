# AMDA — Intended System Specification (Frozen Target)

**Status:** target design, frozen 2026-10-28 from the operator's specification.
**Authoritative configuration sources (read, not modified):** `protocol_v1.yaml` (protocol v1.0.0), `configs/policies/default_amda.yaml` (policy A0 v1.0.0), `configs/policies/ablations.yaml`.

This document describes what AMDA **should** do. It is not evidence that the repository does any of it. For the current state, see `AMDA_IMPLEMENTATION_GAP_ANALYSIS.md`.

---

## 1. Purpose and research contribution

AMDA decides whether a deployed model should be **reused, updated, retrained or left unchanged (skip)** when its input distribution or predictive performance changes.

The contribution is **unified, deterministic routing of adaptation decisions from multiple factors**:
- severity;
- confidence;
- history;
- root-cause evidence;
- cost;
- model feasibility.

It is not the individual metrics (KS, Wasserstein, JSD) or cost-aware optimisation on their own.

AMDA answers five questions:
1. Has the incoming data changed significantly?
2. Is the change affecting performance, or creating a credible risk?
3. Can an existing or previously validated model handle it?
4. Which action gives the best expected benefit relative to cost and risk?
5. Should the resulting candidate become the champion?

**LLM constraint:** a deterministic policy selects the action. The LLM may explain the recorded decision. It must never select, alter or authorise an action, and it must never supply metrics.

---

## 2. End-to-end architecture and stage responsibilities

| # | Stage | Technology | Responsibility | Output |
|---|---|---|---|---|
| 1 | User, project, dataset setup | React/TS, FastAPI, Pydantic, JWT, PostgreSQL | Authentication; server-side project isolation; upload with server-side size limit; explicit target selection | Project-scoped dataset record, SHA-256 fingerprint, schema/profile, explicit validation result |
| 2 | Validation and preprocessing | Pandas, NumPy, sklearn Pipelines | Check features, target, types, missingness, cardinality, class support, duplicate columns; **explicit task type**; split before fitting; fit transforms on train only | Persisted fitted preprocessor **and target mapping** |
| 3 | Initial training and **bootstrap registration** | sklearn, MLflow, filesystem registry, PostgreSQL | Train the selected supported estimator; task-appropriate metrics; register the first champion via an explicit bootstrap workflow, **separate from replacement promotion** | Baseline: artifact + version, preprocessor, dataset fingerprint, feature schema, target mapping, metrics, config, timestamp |
| 4 | Monitoring and drift | NumPy/SciPy, drift utilities, monitoring API | Compare a **project-specific** reference with the current batch; compute configured metrics and the combined score; missingness, unseen categories; performance only when labels exist | Monitoring run (persisted) or an **explicit unavailable state** |
| 5 | Deterministic decision engine | One authoritative pure-Python policy | Build $z_t$, find feasible actions, apply safety gates, select exactly one action | Action, structured reason, evidence, policy version, model/candidate reference, execution status (separate) |
| 6 | Action execution | Python services, registry | Execute the approved action with its exact semantics (Section 6) | Execution record; never reports unsupported or failed actions as success |
| 7 | Candidate gate and promotion | Existing evaluation service, sklearn metrics, NumPy bootstrap, atomic swap | Champion vs candidate on comparable holdout; frozen multi-metric policy; promote only if every criterion and required approval passes | Validation record; atomic promotion, or retained champion with recorded reason |
| 8 | Govern, observe, learn | PostgreSQL, MLflow, filesystem registry, audit | Durable decisions, outcomes, validations, promotions, failures, model versions, **history** | Audit trail; historical regime/outcome records |
| 9 | Explanation and dashboard | React/TS, chart library; Groq/LangGraph optional | Present **real API data**; explain the already-recorded decision | No random or mock operational values |

No component should exist just for the stack. LangGraph is not required to orchestrate the core decision. MLflow tracking does not make the database durable.

**Explicitly unsupported unless verified:** regression, automatic model selection, historical-model reuse. Each drift metric must also be individually verified before it is claimed.

---

## 3. Drift mathematics (frozen protocol v1.0.0)

### 3.1 KS
$D_{KS}=\sup_x|F_{ref}(x)-F_t(x)|$, with p-value $p_{KS}$ from the two-sample test.
Flag: $I_{KS}=\mathbf 1[p_{KS}<\alpha]$ with **$\alpha = 0.05$** (`protocol_v1.yaml: drift_detection.kolmogorov_smirnov.alpha_significance`, `default_amda.yaml: thresholds.drift.ks_p_value`).
The aggregation **weight** 0.4 is a separate parameter and must never be used as $\alpha$.

### 3.2 Wasserstein-1
$W_1(P,Q)=\int|F_P-F_Q|\,dx$, normalised by **pooled range** (`normalization_method: pooled_range`):
$d_W=\min(1, W_1/(\max-\min))$.

### 3.3 Jensen–Shannon
$JSD(P,Q)=\tfrac12 KL(P\|M)+\tfrac12 KL(Q\|M)$, with $M=(P+Q)/2$.
Protocol settings: log base 2, Laplace smoothing $10^{-7}$, **quantile binning**, 10 bins.
- Categorical support: the union of observed categories.
- Unseen categories: counted and reported.
- Smoothing: identical in every experiment.

### 3.4 PSI
Reference-quantile bins, 10 bins, zero smoothing $10^{-4}$. Stable < 0.10, moderate < 0.25. **PSI is a reported signal and is not part of $D_t$.**

### 3.5 Combined score and severity
$D_t=\sum_j w_j d_{j,t}$, with $w=(0.4_{KS}, 0.3_{W}, 0.3_{JS})$, $w_j\ge0$, $\sum w_j=1$ (`severity_assessment.weights`).
- Per feature: $s_j = 0.4\,D_{KS,j} + 0.3\,d_{W,j} + 0.3\,d_{JS,j}$.
- Aggregate: **unspecified in the protocol** (see U2).

Severity thresholds: **$\tau_{low}=\theta_1=0.05$, $\tau_{high}=\theta_2=0.10$** (`severity_assessment.thresholds`), with a sensitivity variant $\theta_2=0.15$.
- These are policy thresholds on $D_t$. They are not p-value thresholds.
- They are valid only if the normalisation and calibration support them (see U1).

### 3.6 Performance degradation (labels only)
Higher-is-better metrics: $\Delta_t=M_{ref}-M_t$. Lower-is-better: $\Delta_t=L_t-L_{ref}$.
Thresholds: $\tau_{moderate}=0.05$, $\tau_{severe}=0.10$.
`missing_label_behavior: mark_unavailable`, meaning performance degradation is **never inferred from drift**.
Absolute vs relative $\Delta$: see U5.

### 3.7 Confidence $Q_t\in[0,1]$
Intended inputs:
- statistical-test reliability;
- effective sample size;
- cross-metric agreement;
- batch stability;
- label availability and quality.

**There is no frozen formula** (see U3). A $Q_t$ must not be invented, and a p-value must not be treated as a probability of drift.

---

## 4. Decision mathematics

**State:** $z_t=(D_t,S_t,Q_t,P_t,H_t,R_t,C_t,\mathcal M_t)$. Missing components are represented explicitly and are never fabricated.

**Actions:** $\mathcal A=\{REUSE, UPDATE, RETRAIN, SKIP\}$.

**Intended objective (proposed, not yet approved for implementation):**
$U(a|z_t)=\mathbb E[L_{current}-L_a|z_t]-\lambda_c C(a|z_t)-\lambda_r R_{op}(a|z_t)$
$a_t^*=\arg\max_{a\in\mathcal A_{feasible}(z_t)}U(a|z_t)$

**Frozen configured quantities:**

| Quantity | Value | Source |
|---|---|---|
| $\lambda_c$ | 0.50 | `default_amda.yaml` |
| $C$: retrain / update / reuse / skip | 1.00 / 0.30 / 0.10 / 0.00 | `default_amda.yaml` |
| Staleness penalty | 0.20 | `default_amda.yaml` |
| `drift_weight` | 1.0 | `default_amda.yaml` |
| `concept_similarity_weight` | 1.0 | `default_amda.yaml` |
| $\tau_{sim}$ | 0.85 | `default_amda.yaml` |
| `min_validation_gain` | 0.01 | `default_amda.yaml` |
| `min_sample_size` | 50 | `default_amda.yaml` |
| `min_update_samples` | 30 | `default_amda.yaml` |
| `fallback_action` | SKIP | `default_amda.yaml` |
| `require_human_approval` | false | `default_amda.yaml` |
| $\lambda_r$, $R_{op}$, $\mathbb E[L]$ estimators | **not defined** in any frozen config (see U4) | — |

**Required policy properties:**
1. **Feasibility before utility.** Infeasible actions are removed first.
2. **Mandatory safety gates.** Invalid inputs lead to an explicit SKIP/error.
3. **Defined tie-breaking.** See U6.
4. **Defined behaviour** when no action has positive utility. The configured fallback is SKIP.
5. **Defined uncertainty handling** via $Q_t$.

**Ablations and baselines:** A0–A6 and B0–B6, defined in `protocol_v1.yaml` and `ablations.yaml`.

---

## 5. Feasibility

| Action | Feasible only if |
|---|---|
| REUSE | An eligible, compatible (schema + preprocessing), previously **validated** historical version exists, the regime match is reliable ($\ge\tau_{sim}$), and policy permits reuse (not A1) |
| UPDATE | The estimator is in `update_capable_estimators` (SGDClassifier, SGDRegressor, PassiveAggressiveClassifier, MultinomialNB) **and** a real incremental procedure exists, labels are available, and $n\ge 30$ |
| RETRAIN | Usable labelled training data, a supported task, $n\ge 50$, budget allows |
| SKIP | Always |

---

## 6. Action semantics

- **REUSE:** switch to a previously validated historical version that suits the current regime. **Keeping the current champion is not REUSE.**
- **UPDATE:** $\theta_{t+1}=\mathrm{Update}(\theta_t,\mathcal D_{new})$, only through a supported incremental contract. If unsupported, return an explicit unsupported result and keep the champion.
- **RETRAIN:** $M_{cand}=\mathrm{Train}(\mathcal D_{train},\phi)$. This creates a **candidate** and never authorises promotion by itself.
- **SKIP:** $M_{t+1}=M_t$. The reason is recorded and monitoring continues. No fictitious candidate or promotion is created.

---

## 7. Candidate gate (frozen; implementation `candidate_evaluation_policy.py`, `multi_metric_v1`)

| Criterion | Value |
|---|---|
| Macro-F1 gain | $\Delta F_1\ge 0.0100$ |
| Accuracy non-inferiority | $\Delta Acc \ge -0.0100$ |
| Per-class recall | $\Delta R_c\ge -0.0300$ for every $c$ |
| Macro-precision | $\Delta P \ge -0.0300$ |
| Paired bootstrap | B=1000, 95% CI, seed 42; acceptance requires $CI_{lower}(\Delta F_1)>0$ |
| Adequacy | holdout N ≥ 20, every class support ≥ 5, ≥ 2 classes |
| Precedence | guardrail > uncertainty > gain |
| Config fingerprint | SHA-256(config)[:16] = `e1225fee0ebfff7b` |

**Rules:**
- Initial registration is a separate bootstrap workflow.
- Failed validation keeps the champion and records the reasons.
- Success promotes only through the atomic CAS.
- Required approvals are preserved.

---

## 8. History and recurring regimes (intended, unimplemented)

Regime distance: $d_{regime}(t,k)=\sum_j w_j d_j(X_t,X_k)$.

Reuse requires all of:
- a reliable regime match;
- schema/preprocessing compatibility;
- relevant validation evidence;
- an available, approved version;
- policy eligibility.

A matching input distribution does not prove that $P(y|X)$ is unchanged.

---

## 9. Verification scenarios

1. No drift
2. Sudden feature drift
3. Concept drift with labels
4. Recurring A→B→A
5. Low-confidence drift
6. Cost-sensitive decision
7. Missing labels
8. Unsupported UPDATE
9. Candidate validation failure
10. Candidate promotion success
11. Persistence failure
12. Unauthorised cross-project access

Baselines: B0 (no adaptation), B2 (threshold-only retraining), A2 (cost-insensitive). Only measured results may be reported.

---

## 10. Unresolved policy choices requiring operator approval

| ID | Question | Alternatives | Why it matters |
|---|---|---|---|
| **U1** | Severity thresholds | (a) frozen 0.05/0.10; (b) the operational code's 0.25/0.60 (decision rules use 0.30/0.60); (c) recalibrate from null-distribution percentiles per sample size | Measured: identical N(0,1) samples (n=500) already give $s_j\approx0.050$, the noise floor sits at $\theta_1$. A full 1σ shift gives 0.332. Under (a) almost every batch is "high"; under (b) "high" is rarely reachable |
| **U2** | Feature aggregation of $D_t$ | (a) unweighted mean (current); (b) importance-weighted; (c) max | Changes $D_t$ |
| **U3** | Confidence $Q_t$ formula | None exists. Proposal: a product of sample-size reliability, cross-metric agreement ($I_{KS}$ vs PSI vs $D_t$ tier) and label availability | New research component; must be validated |
| **U4** | Expected-benefit and risk estimators | The current `AMDAEngine` proxies benefit with $S/\theta_2$, which the spec forbids ("made up from drift scores"). Alternatives: label-based $\Delta$ only; historical outcome rates per action | Core contribution |
| **U5** | $\Delta_t$ absolute or relative | Spec text: absolute $M_{ref}-M_t$. Code: relative $(M_{ref}-M_t)/M_{ref}$ | Threshold meaning differs |
| **U6** | Tie-breaking order | Proposal: SKIP > REUSE > UPDATE > RETRAIN (cheapest/safest first) | Determinism |
| **U7** | JS: distance vs divergence, quantile vs equal-width bins | The protocol says divergence with quantile bins; code returns $\sqrt{JSD}$ with equal-width bins | Changes every historical severity value |
| **U8** | Reference window | Protocol: `fixed_initial_holdout`. Code: the full training file | Defines $X_{ref}$ |
| **U9** | RETRAIN training set | The current batch only; reference ∪ batch; sliding window | Defines $\mathcal D_{train}$ |
| **U10** | Bootstrap (initial champion) rule | Auto-register the first model (current) vs require a minimum-quality gate | Governance |
| **U11** | Re-approval of a REJECTED execution | Allow (code intent) vs terminal (state machine) | Lifecycle |
| **U12** | Which engine is authoritative | Retire the operational rule tree in favour of an approved utility engine, or keep it as a documented A0 approximation | Single source of truth |
