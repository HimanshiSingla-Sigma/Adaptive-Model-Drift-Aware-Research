# AMDA — Remaining Risks, Unsupported Features and Pending Decisions

**Date:** 2026-10-28. Companion to `AMDA_REMEDIATION_CHANGELOG.md`.

---

## 1. Decisions requiring operator approval (blocking Phases 3–4)

| ID | Decision | Options | My recommendation (not implemented) |
|---|---|---|---|
| U1 | Severity thresholds | (a) frozen 0.05/0.10; (b) operational 0.25/0.60; (c) calibrate from null percentiles per $n$ | **(c), then amend the protocol.** At n=500 the null noise floor is about 0.05, so (a) labels nearly every batch moderate/high. Under (b) a full 1σ shift scores only 0.33 |
| U2 | Aggregation of $D_t$ | mean / importance-weighted / max | Keep the mean (current) and state it in the protocol |
| U3 | Confidence $Q_t$ | none exists | Define and validate separately before using it in any decision |
| U4 | Expected-benefit estimator | drift-proxy (current `AMDAEngine`) vs label-based Δ vs historical outcome rates | Label-based Δ plus historical outcomes. The drift proxy contradicts the spec |
| U5 | Δ performance: absolute or relative | spec text says absolute; code is relative | Choose one and align protocol and code |
| U6 | Tie-breaking | — | SKIP > REUSE > UPDATE > RETRAIN |
| U7 | JS definition | distance + equal-width (code) vs divergence + quantile (protocol) | Choose; every historical $D_t$ changes with either fix |
| U8 | Reference window | full training file (current) vs `fixed_initial_holdout` (protocol) | Needed for G38 as well |
| U9 | RETRAIN training set | batch / reference ∪ batch / window | Required to fix G28 |
| U10 | Initial champion bootstrap | auto (current, non-atomic) vs gated | Add an atomic initialise-champion path either way |
| U11 | Re-approval of REJECTED executions | allow vs terminal | **Resolved:** terminal; retries after FAILED/CANCELLED open new attempts |
| U12 | Authoritative engine | rule tree vs approved utility engine | One engine only. Retire or relabel the other, and unify REUSE/SKIP semantics |

## 2. Operational actions for the live (Supabase) app

1. **Apply `supabase/migrations/20261028000001_schema_alignment.sql`** before running this code against Supabase. Otherwise writes to `local_users`, `data_profiles` and the new `model_versions` columns return 503, which is now loud instead of silently lost.
2. **Set `AMDA_JWT_SECRET`** (≥32 random chars) in `.env`. Until then, every restart signs everyone out.
3. **Expect newly visible errors.** Write paths that previously failed silently will now return 503. These are real defects that used to lose data, and each needs a schema or code fix. `AMDA_ALLOW_LOCAL_FALLBACK=true` restores the old behaviour, but **it reintroduces split-brain data loss**.
4. **Signup in Supabase mode (G43):** if Supabase Auth sign-up fails, the local fallback user cannot satisfy the `profiles → auth.users` FK, so signup now returns 503. Decide whether local auth is supported in cloud mode.
5. **Legacy projects** trained before this change have no recorded reference source. Monitoring them returns `409 REFERENCE_UNAVAILABLE` until they are retrained.

## 3. Unresolved defects and risks

| Risk | Severity | Note |
|---|---|---|
| G38: no reference state after promotion, so adaptation stops after the first promotion | High | Needs U8/U9 |
| G28: RETRAIN uses an arbitrary project file (the batch path is never recorded) | High | Needs U9 |
| G13: cold-start champion demote/insert is non-atomic | Medium | Two concurrent trainings can leave 0 or 2 champions |
| Joblib deserialization is still pickle | Medium | Containment and hash checks reduce the risk but are not a sandbox. Artifacts from before this change have no recorded hash |
| Training and retraining run synchronously in the request; no real cancellation | Medium | Long jobs block a worker |
| `/monitoring/drift` and `/monitoring/degradation` are unauthenticated compute endpoints | Low | No persistence, but a cheap DoS surface |
| The global exception handler returns `str(exc)` for unexpected errors | Low | Error/path leakage |
| No membership/invite API (G39) | Medium | Role-based access exists only in tests |
| No separation of duties for promotion | Low | Consistent with the frozen `require_human_approval: false` |
| Token in `localStorage` | Low | XSS-readable |
| Supabase path not covered by automated tests | Medium | All suites run `local_memory`; schema alignment was checked by recording the columns the suite writes against the migrations, not against a live database |

## 4. Unsupported features (must not be claimed)

- Regression (any task other than classification).
- Hyperparameter tuning, cross-validation, automatic model selection.
- UPDATE execution (incremental learning).
- Historical-model REUSE, regime matching, recurring-drift detection.
- Confidence $Q_t$, root-cause analysis $R_t$, decision history $H_t$.
- Utility/cost-aware selection in the operational loop.
- Scheduled or automatic monitoring.
- Promotion, rollback and policy approval in the UI (API only).
- Project orchestration in LangGraph (`/orchestration/run` is an ELEC2 demo; G37).
- Measured benchmark results (G41).

## 5. Unverified

- Behaviour against a real Supabase/Postgres instance (no isolated test database was available, and production must not be used).
- A frontend production build (`tsc --noEmit` passes; `vite build` was not run, to leave `dist/` untouched).
- An end-to-end browser check of the new Monitoring tab.

---

# Update after Phases 3–7 (policy v1.1)

## Decision status

| ID | Status |
|---|---|
| U1 thresholds | **Resolved.** Null-calibrated per batch size (P95/P99) |
| U7 JS | **Resolved.** Protocol amended to the code's JS distance + equal-width bins (no score changes) |
| U9 RETRAIN data | **Resolved.** Reference ∪ labelled batch; it becomes the candidate's reference |
| U12 engine | **Resolved.** `src/amda/policy/amda_policy.py` is the only engine (operational loop, `/policy/evaluate`, LangGraph) |
| U4 benefit | **Resolved by U12's approved design.** Measured, label-based only |
| U6 tie-break | **Implemented as proposed** (SKIP > REUSE > UPDATE > RETRAIN). Please confirm |
| U8 reference window | Partly resolved. After promotion the reference is the candidate's training set (U9). The **initial** reference is still the full training file, not the protocol's `fixed_initial_holdout`. Please confirm |
| U3 confidence $Q_t$ | **Resolved (2026-10-29).** Lower-bound utility at 95% (bootstrap B=1000, seed 42) |
| U5 absolute vs relative Δ | **Resolved (2026-10-29).** Absolute, as in the specification |
| U10 bootstrap rule | **Resolved (2026-10-29).** Gated bootstrap `bootstrap_majority_v1`; later trainings are candidates; atomic first-champion insert |
| U11 re-approval | **Resolved (2026-10-29).** REJECTED is final; FAILED/CANCELLED attempts can be retried as new attempt records |

## Gaps closed in Phases 3–7

| Gap | Fix |
|---|---|
| G20 | Calibrated thresholds |
| G23 | Single engine |
| G24, G26 | History: archived champions with recorded references; REUSE executes with a gate |
| G25 | Rule-based $R_t$ label. **Not a learned RCA**; must not be claimed as one |
| G28 | RETRAIN data defined and recorded |
| G38 | Candidate reference state; monitoring continues after promotion |
| G19 | Data Studio and Monitoring show real data |
| G31 | Promotion available in the UI |
| G44 (new) | Execution panel. Run, Cancel, Reject and the execution result were never rendered before |
| — | A live FK bug: `reference_window_id` held a reference-state id |

## New limitations introduced by the v1.1 design (document before publishing)

1. **The reference grows on every promoted RETRAIN.** It is reference ∪ batch, so repeated cycles accumulate all past batches; nothing windows or caps it. A retention rule is needed if the system runs for long.
2. **REUSE and RETRAIN both need labels.** Unlabelled drift always results in SKIP (by design, per `missing_label_behavior`).
3. **Calibration** uses a univariate Gaussian null for every feature, including categorical ones, and applies a per-feature threshold to the mean. This is conservative but not exact for categorical or skewed features.
4. **RETRAIN benefit assumes** retraining restores baseline performance. The candidate gate verifies the outcome, but the decision-time utility is an estimate.
5. **Decision-time cost:** evaluating REUSE candidates loads every archived champion's model and reference. This scales linearly with history.
6. ~~The cold-start path auto-promotes~~. Resolved by U10.
7. **`unsupervised_drift_retrain`** is still accepted for API compatibility but has no effect (RETRAIN needs labelled batch rows).

## Added with U10

- **Bootstrap gate scope:** it only proves the model beats the majority-class predictor. It is a minimum-sanity floor, not a fitness-for-purpose check.
- **Six legacy suites use a test-only gate bypass**, because their fixtures train on noise labels. Rewriting those fixtures with learnable labels would remove the bypass; that is recommended follow-up work.
- **`promoted_by`** in `champion_promotions` and `approved_by` in executions reference `auth.users` in Supabase. Users created only through the local credential store will fail those FKs (503). This is the same open item as G43.

## Added with U3

- **Lower sensitivity on small batches (accepted trade-off).** At 50 labelled rows, only about 42% of real 0.6σ concept shifts trigger adaptation, against about 1% false adaptations (synthetic). Larger batches recover power (80% at 200 rows).
- **The bootstrap treats batch rows as i.i.d.** Temporally correlated streams would make it over-confident; a block bootstrap would be needed for those.
- **The RETRAIN benefit still assumes retraining restores baseline performance.** Confidence covers the measured degradation, not the success of the retrain; the candidate gate verifies the outcome.
- U11 (re-approval) was resolved later the same day; see `AMDA_POLICY_V1_1_DESIGN.md` §13.

## Added with U5

- **Stored degradation values changed units.** `performance_metrics.degradation` in monitoring runs recorded before 2026-10-29 is relative; from now on it is absolute. The two must not be mixed in any analysis. Old runs' Δ can be converted with Δ_abs = Δ_rel × baseline.
- **Less reactive for weak champions** (accepted). At baseline macro-F1 0.67, about half as many mild real shifts trigger RETRAIN as under the relative definition.

## Added with U11

- **Two simultaneous retries of the same failed decision** both aim at the same next attempt key. On Supabase the unique `idempotency_key` index lets only one insert succeed; the other gets HTTP 503 instead of a clean 409. No double execution is possible, but the error message is not friendly.
- **Finding the latest attempt takes one lookup per attempt.** That is fine for a handful of retries, but there is no cap on the number of retries.

## Found in the browser check (2026-10-29)

- **[Resolved by U13 on 2026-10-29: RETRAIN now trains and gate-tests on the batch window]** RETRAIN could not recover from a strong concept reversal when the reference was much larger than the batch. Observed end to end: telecom champion (reference 840 training rows) + 300-row batch with the churn rule inverted → RETRAIN (Δ 0.36, LB95 0.32) → candidate trained on reference ∪ batch (U9) → **rejected** by `multi_metric_v1` (macro-F1 −0.13 vs champion on the combined holdout). The union mixes contradictory labels and the holdout is dominated by the old regime, where the old champion still scores well. The system stays safe (no bad promotion) but cannot adapt. Options include weighting or windowing the reference, or evaluating the gate on the new regime's holdout. Each changes U9 or the gate, so it was not changed.
- **The MLflow `stage` tag is written at training time, before the U10 bootstrap gate**, so a bootstrapped champion is tagged "Candidate (Staging)" in MLflow. The UI now labels the column "Stage at logging" and shows the real status in the lineage; the tag itself is unchanged.
- **The landing page is illustrative.** Its numbers (W₁ 0.084, gate 0.824 → 0.867, the audit log) and its description of the rules (e.g. RETRAIN when D ≥ θ₂ and Δ ≥ 0.05, an accuracy-based gate, JS "divergence") predate policy v1.1 and are not results. Not changed.
- **Not checked in the browser:** Projects, Research, LangGraph & XAI, Settings, the Policy-variant ablations, REUSE / UPDATE through the UI, the promotion button after a passing candidate, and dark/light or mobile layouts.
- **Earlier "frontend `tsc --noEmit` exited 0" claims did not check the app.** The root `frontend/tsconfig.json` has `"files": []`, so that command type-checks nothing. The correct check is `npx tsc --noEmit -p tsconfig.app.json`. It passes on the current code.

## Added with U13

- **Batches under ~100 labelled rows cannot pass the gate.** Their 20% holdout is below the 20-row minimum, so the gate fails closed (safe, but no adaptation).
- **A promoted window model knows only the latest regime.** Recovering the old regime depends on REUSE finding the archived champion within the regime-distance threshold.
- **Noisy or unrepresentative batches.** A single unusual batch becomes the whole training set. The gate (CI lower bound > 0 on held-out batch rows) and the explicit promotion step are the only protection.

## Found while checking the remaining screens (2026-10-29)

- **The real ELEC2 data exists at `amda_notebook.ipynb/electricity-normalized.csv`**, which the LangGraph route uses, but the sample catalogue looks for `data/raw/elec2.csv`. Pointing the catalogue at the existing file would restore the ELEC2 sample; I did not change it.
- **Supabase is accessed with the service-role key, so row-level security is bypassed.** All isolation depends on the API's ownership checks. RLS claims were removed from the UI.
- **The Research table is still the hard-coded matrix** (now labelled unverified). Only a benchmark runner can replace it with real results (G41).
- **Browser dialogs:** cancelling an execution still uses `confirm()`. Normal browsers show it, but the desktop preview pane dismisses it.
