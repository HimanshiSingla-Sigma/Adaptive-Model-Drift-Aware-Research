# AMDA Policy v1.1 — Approved Unified Decision Engine (Phase 3 design)

**Approved by the operator on 2026-10-28:**
- **U12:** one new unified engine.
- **U1:** severity thresholds calibrated per batch size.
- **U7:** amend the protocol to match the code's JS definition.
- **U9:** RETRAIN on reference ∪ labelled batch; the result becomes the new reference. *Superseded by U13 (§14).*

**Not modified:** frozen v1.0 (`protocol_v1.yaml`, `configs/policies/default_amda.yaml`).
**New:** v1.1 lives in `protocol_v1_1.yaml` and `configs/policies/amda_policy_v1_1.yaml`.

---

## 1. Engine comparison (why both old engines are retired)

| Aspect | Operational rule tree (`adaptation_decision_service.py`) | `AMDAEngine` (`policy/engine.py`) | **v1.1 unified engine** |
|---|---|---|---|
| Wired to execution | Yes | No (what-if and demo only) | **Yes, the only engine** |
| SKIP means | fail-closed / invalid evidence | keep incumbent | **no adaptation: keep champion, record reason** |
| REUSE means | keep incumbent | load historical concept (input flag only, never computed) | **switch to a validated historical model** |
| Benefit | none (thresholds) | $S/\theta_2$ drift proxy (forbidden by spec) | **measured, label-based only** |
| Cost | unused | $\lambda c_a$ | $\lambda c_a$ (frozen values) |
| Thresholds | 0.25/0.60 and 0.30/0.60 | 0.05/0.10 | **calibrated per batch size** |
| History | none | flag | **archived champions with recorded references** |

## 2. Severity calibration (U1)

$s_j = 0.4\,D_{KS} + 0.3\,\tilde W_1 + 0.3\,JS_{dist}$; $D_t = \mathrm{mean}_j\, s_j$ (unchanged).

**Thresholds for a batch of size $n$** with a reference of size $n_{ref}$:
- $\theta_1(n,n_{ref}) = P_{95}$ of the null distribution of $s_j$;
- $\theta_2(n,n_{ref}) = P_{99}$ of the null distribution of $s_j$.

**How the null is estimated:** deterministic Monte-Carlo with seed 42, 300 draws of $\mathcal N(0,1)$ vs $\mathcal N(0,1)$, using the production metric code.

**Grid:** sizes are snapped to a fixed geometric grid, and results are cached.

**Conservative by construction:** the threshold is calibrated per feature but applied to the mean. The null mean has the same centre and less spread, so this choice produces fewer false alarms.

**Known limitation:** categorical features use the same thresholds.

| Severity | Rule |
|---|---|
| LOW | $D_t < \theta_1$ |
| MODERATE | $\theta_1 \le D_t < \theta_2$ |
| HIGH | $D_t \ge \theta_2$ |

Explicit `theta_1`/`theta_2` request values remain available as overrides and are recorded as `method: "explicit"`.

## 3. JS definition (U7)

The canonical value is **Jensen–Shannon distance** $\sqrt{JSD}$:
- base 2;
- 10 equal-width bins over the pooled range;
- smoothing $10^{-7}$;
- categorical: union support, smoothing $10^{-4}$.

Protocol v1.1 states this explicitly. No scores change.

## 4. Decision state $z_t$

| Component | Source | If unavailable |
|---|---|---|
| $D_t$, severity | Monitoring run (calibrated) | Run must be COMPLETED, otherwise SKIP (fail-closed) |
| $Q_t$ confidence | **not implemented (U3 unapproved)** | recorded as `"UNAVAILABLE"`; does not influence the decision |
| $P_t$ | Champion macro-F1 measured on the labelled batch; baseline = champion's recorded holdout macro-F1 | `labels_available=false`, so no measured benefit |
| $H_t$ / $\mathcal M_t$ | Archived former champions of the project that have a recorded reference state and loadable, schema-compatible artifacts | empty list |
| $R_t$ | **Rule-based evidence label** (not a learned RCA): `DATA_QUALITY` (missingness ≥ 0.40), `PERFORMANCE_DEGRADATION` (measured), `COVARIATE_SHIFT_PERFORMANCE_STABLE` (severity ≥ MODERATE, performance stable), `COVARIATE_SHIFT_UNVERIFIED` (no labels), `STABLE` | — |
| $C$ | Frozen costs: retrain 1.0, update 0.3, reuse 0.1, skip 0.0; $\lambda = 0.5$ | — |
| $R_{op}$ | **not modelled** ($\lambda_r$ undefined in any frozen config) | 0, recorded as not modelled |

## 5. Benefit and utility

All performance quantities use the existing **relative** degradation convention (U5 still open):

$B(a) = \dfrac{\Delta_a}{\tau_{severe}}$, with $\tau_{severe}=0.10$. This is the perf-factor normalisation from the frozen A0 utility, with the forbidden drift proxy removed.

| Action | Measured loss reduction $\Delta_a$ (relative to baseline $b$) |
|---|---|
| SKIP | 0 |
| REUSE($k$) | $(F1_k - F1_{champ}) / b$, both measured on the labelled batch |
| RETRAIN | $(b - F1_{champ}) / b$. This assumes retraining restores baseline performance, an assumption the **candidate gate then verifies** |
| UPDATE | same as RETRAIN (feasible only for incremental estimators) |

$U(a) = B(a) - \lambda\,c_a$. SKIP adds $-\lambda c_{stale}\cdot staleness$, but staleness is not computed (0).

**Consequence:** RETRAIN beats SKIP iff $\Delta/0.10 > 0.5$, i.e. **relative degradation > 0.05 = $\tau_{moderate}$**, which is consistent with the frozen protocol.

## 6. Feasibility and safety gates (applied before utility)

1. **Existing fail-closed checks** lead to SKIP with an ERR code: run validity, lineage, champion and reference present, artifacts present, n ≥ 5.
2. **Missingness surge:** max Δmiss ≥ 0.40 → SKIP (`SKIP_CRITICAL_MISSINGNESS`).
3. **No labels** → no measured benefit → SKIP (`SKIP_UNSUPERVISED_DRIFT_UNVERIFIED` or `SKIP_STABLE_STREAM`). The operator flag `unsupervised_drift_retrain=true` permits RETRAIN when severity is HIGH; this is recorded as an explicit operator-policy override, not a utility decision.
4. **RETRAIN** is feasible iff labelled rows in the batch ≥ `min_retrain_samples` (frozen `min_sample_size` = 50, still overridable per request) and the batch has ≥ 2 classes.
5. **UPDATE** is feasible iff the champion's estimator is in `update_capable_estimators` and labelled rows ≥ 30. Pipeline estimators are never incremental.
6. **REUSE($k$)** is feasible iff all of the following hold:
   - $k$ was a champion with a recorded reference;
   - its artifacts load (safe loader);
   - its feature schema equals the current one;
   - **regime match:** $D(X_t, X_{ref,k}) < \theta_1$;
   - its measured macro-F1 on the batch exceeds the champion's by ≥ `min_validation_gain` = 0.01 (frozen).

## 7. Selection and tie-breaking

$a^* = \arg\max_{a \in \mathcal A_{feasible}} U(a)$. An adaptation is chosen only if $U(a^*) > U(\mathrm{SKIP})$.

Ties are broken in the fixed order **SKIP > REUSE > UPDATE > RETRAIN** (cheapest and safest first). Among REUSE candidates, the highest measured F1 wins, then the most recent version.

## 8. Execution semantics

| Action | Execution |
|---|---|
| SKIP | Not approvable. No candidate or promotion is created |
| UPDATE | Unsupported estimator → explicit FAILED (`UNSUPPORTED_INCREMENTAL_MODEL`); champion unchanged |
| RETRAIN | Train on **reference ∪ labelled batch**. The combined set is saved as a hash-fingerprinted CSV and recorded as the candidate's `training_source`. Candidate gate (`multi_metric_v1`, unchanged). Promotion stays a separate, approved, atomic step. On promotion, a **new reference state** is created from `training_source` (fixes G38) |
| REUSE | After approval: re-verify eligibility, run the **same multi-metric gate** (historical vs champion on the labelled batch), then an atomic swap (`action_type="REUSE"`), and reactivate the historical model's recorded reference. The approved evaluation policy is required, as for promotion |

## 9. Still pending operator approval (not implemented)

| ID | Item |
|---|---|
| U3 | Confidence $Q_t$ |
| U5 | Absolute vs relative Δ |
| U6 | Tie order, used as stated above; confirm |
| U10 | Bootstrap rule |
| U11 | Re-approval — resolved 2026-10-29, see §13 |
| — | Risk term $R_{op}$ |
| — | Staleness |

---

## 10. Bootstrap and training registration (decision U10, approved 2026-10-29)

| Situation | Outcome | Record |
|---|---|---|
| Project has **no champion** and the model **passes** `bootstrap_majority_v1` | Becomes champion through `create_bootstrap_champion_version` (atomic) | `champion_promotions` row (`action_type=PROMOTION`, `metadata.kind=BOOTSTRAP`, no prior champion); lifecycle `MODEL_AVAILABLE` |
| Project has **no champion** and the model **fails** the gate | `status=rejected`; **no champion, no reference state** | Lifecycle `TRAINING_GATE_FAILED`; reasons in the response and in `hyperparameters.bootstrap_gate` |
| Project **has a champion** | **Candidate**, never champion. Evaluated with `multi_metric_v1` against the champion on the candidate's own holdout (raw rows, each model with its own preprocessor) | Operator request recorded as decision (`policy_variant=MANUAL`, `MANUAL_TRAINING_CANDIDATE`) → execution (`SUCCEEDED`) → `candidate_validations`. Promotion only via `/adaptation/models/promote` |
| Candidate with a different feature schema or class encoding | `CANDIDATE_INCOMPATIBLE`, `status=rejected` | Not comparable; use a new project for a different task |

**Bootstrap gate `bootstrap_majority_v1`** (in `candidate_evaluation_policy.py`):
- Majority class $c^*$ is taken from the **training** labels.
- Baseline predictions: $\hat y_i = c^*$ for every holdout row.
- Adequacy: holdout N ≥ 20, every class support ≥ 5, at least 2 classes.
- **Pass iff** the paired-bootstrap 95% CI lower bound of $F1^{macro}_{model} - F1^{macro}_{majority}$ is > 0 (B=1000, seed 42).
- Hash recorded with the result.

**Atomicity:**
- An existing champion is never demoted by training.
- First-champion insertion is check-and-insert under the store lock (local), or guarded by the Postgres partial unique index `uq_one_champion_per_project`.
- A concurrent loser is registered as a candidate instead.

**MLflow:** training runs are logged as "Candidate (Staging)". The database is the authoritative source of champion state.

---

## 11. Evidence confidence $Q_t$ (decision U3, approved 2026-10-29)

**Method: lower-bound utility at 95% one-sided confidence.**

**Evidence (resampled, never invented):**

| Benefit | Bootstrap | Computed by |
|---|---|---|
| RETRAIN / UPDATE | Relative macro-F1 degradation of the champion on the labelled batch: $(b - F1^{(r)}_{champ})/b$ | Monitoring, `performance_metrics.degradation_bootstrap` |
| REUSE($k$) | **Paired** bootstrap of $(F1^{(r)}_k - F1^{(r)}_{champ})/b$ on identical resampled rows | Decision service |

Both use B=1000 and seed 42, and are summarised as 101 quantiles.

**Utility:**
$U(a) = \mathrm{LB}_{0.95}(\Delta_a)/\tau_{severe} - \lambda c_a$, where $\mathrm{LB}_{0.95}$ is the 5th bootstrap percentile.

**Break-even:**
$\beta_a = \lambda (c_a - c_{skip}) \tau_{severe}$, giving RETRAIN 0.05, UPDATE 0.015, REUSE 0.005.
An adaptation beats SKIP iff $\mathrm{LB}_{0.95}(\Delta_a) > \beta_a$, i.e. iff $Q_a = P^*(\Delta_a > \beta_a) \ge 0.95$.

**Reported:**
- `confidence` ($Q$ of the selected adaptation);
- `confidence_by_action`;
- `benefit_lower_bounds`.

**Fail-closed:** labelled evidence without a bootstrap gives `SKIP_LOW_CONFIDENCE` with the reason "confidence unavailable". A REUSE candidate without a gain bootstrap is ineligible.

**What-if endpoint:** accepts `performance_degradation_lower_bound`. If omitted, the hypothetical value is treated as exact and flagged `confidence_assumed_certain`.

**Evidence for the choice** (`scratchpad/confidence_sim.py`, synthetic, 20% label noise, 300 trials):

| Setting | 50-row batch: false RETRAIN with no real change | 50-row batch: detection of a real 0.6σ concept shift |
|---|---|---|
| Without confidence | 35% | — |
| 95% confidence | about 1% | 42% (80% at 200 rows) |
| 90% confidence | 2% | 53% |

**Drift-statistic strength** (null percentile of $D_t$) is **not** used as $Q_t$. A p-value is not the probability that drift occurred, and drift never supplies benefit.

---

## 12. Performance-degradation definition (decision U5, approved 2026-10-29)

**ABSOLUTE**, as written in the operator specification:
- Higher-is-better metrics: $\Delta = M_{ref} - M_t$.
- Lower-is-better: $\Delta = L_t - L_{ref}$.

This applies to:
- `calculate_performance_degradation`;
- the degradation bootstrap;
- the REUSE gain bootstrap;
- `/monitoring/degradation`;
- the LangGraph node.

All performance quantities are now in **one unit, macro-F1 points**, shared by:

| Quantity | Value |
|---|---|
| $\tau_{moderate}$ / $\tau_{severe}$ | 0.05 / 0.10 |
| Break-evens (RETRAIN / UPDATE / REUSE) | 0.05 / 0.015 / 0.005 |
| REUSE `min_validation_gain` | 0.01 |
| Candidate gate margin | +0.01 |

**Simulated effect** (`scratchpad/u5_sim.py`, 95% lower-bound rule, 300 trials):
- False adaptations are ~0–3% under either definition.
- The absolute definition is less reactive for weak champions. At baseline 0.67 with 300 rows, a 0.4σ shift is detected 18% of the time (absolute) vs 34% (relative).
- At baseline 0.90 the two are nearly identical: 96% vs 98%.

Section 5's formulas now read $\Delta_a$ in absolute points. REUSE uses $F1_k - F1_{champ}$, without division by the baseline.

---

## 13. Re-approval and retries (decision U11, approved 2026-10-29)

- **REJECTED is final for a decision.** Approving a rejected decision returns **409 `DECISION_REJECTED`**. The rejection and its reason are never overwritten. To revisit, run monitoring again so the engine issues a fresh decision. The unreachable REJECTED→APPROVED code was removed; the state machine already treated REJECTED as terminal.
- **FAILED or CANCELLED attempts can be retried.** Approving again opens a **new attempt record** for the same decision and evidence. Attempt 1 keeps the key `exec_<decision>_<fingerprint>`; attempt *n* uses `…_attempt<n>`. Earlier attempts keep their terminal status. Each new attempt re-checks the evidence fingerprint and the current champion, and its APPROVED audit event records `attempt` and `previous_execution_id`.
- **Rejecting after a failure** records the rejection as a new attempt, which closes the decision. The failed attempts stay FAILED.
- **Approving an APPROVED, QUEUED, RUNNING or SUCCEEDED attempt** returns that attempt unchanged (idempotent). A PENDING_APPROVAL record moves to APPROVED through the atomic conditional update.
- The execution plan reports `execution_attempt` and the latest attempt's id and status.

No schema change was needed: the attempt is encoded in the existing unique `idempotency_key`.

---

## 14. RETRAIN training window (decision U13, approved 2026-10-29; replaces U9)

**Rule.** RETRAIN trains the candidate on the **labelled rows of the triggering batch only**. The existing split holds out 20% of those rows, so the candidate gate compares candidate and champion **only on new-regime rows**. After promotion, the batch training file becomes the reference. The old regime remains available through REUSE of the archived champion and its recorded reference.

**Why U9 failed.** In the browser check, a 1200-row reference plus a 300-row inverted batch led to RETRAIN, but the candidate was rejected every time. Two causes:
- The union mixed contradictory labels.
- The gate holdout was a random 20% of the union, so it was mostly old-regime rows, some of which the champion had been trained on.

**Simulation** (`scratchpad/retrain_options_sim.py`; RF, 25 trials per cell; "promoted" = gate passed; ΔF1 = F1 on fresh new-regime data after the decision, minus the champion's):

| Scenario | U9 (union) | Holdout fix only | Weighted union | **Window (chosen)** |
|---|---|---|---|---|
| Concept reversal | 0% / +0.000 | 24% / +0.007 | 92% / +0.156 | **100% / +0.717** |
| Partial concept change | 0% / −0.000 | 24% / +0.004 | 76% / +0.060 | **100% / +0.286** |
| Covariate shift | 0% / +0.000 | 36% / +0.019 | 64% / +0.061 | **88% / +0.127** |
| No change | 0% / +0.000 | 4% / +0.001 | 0% / +0.000 | **0% / +0.000** |

These are synthetic results, not benchmark results.

**Consequences.**
- The candidate forgets the old regime. That is intended, because REUSE covers recurrence.
- Small batches give small holdouts. Under 100 labelled rows, the 20% holdout falls below the gate's 20-row minimum, so the gate fails closed.
- The reference shrinks to the batch size. Drift thresholds are calibrated per size (U1), so this stays consistent.
