# AMDA — Research Validity Reassessment

**Date:** 2026-10-28.

**Basis:**
- `AMDA_IMPLEMENTATION_GAP_ANALYSIS.md`;
- direct reading of the source;
- metric checks I executed myself.

No experiment was rerun for this document. Every figure quoted below comes from either the repository or my own measurements, and each one is labelled with its source.

---

## 1. Headline: reported comparative results have no generating experiment

The following all present the same table:
- `README.md:104-109`;
- `docs/RESEARCH_GUIDE.md:66-73`;
- `docs/AMDA_COMPLETE_APPLICATION_TECHNICAL_AND_MATHEMATICAL_SPECIFICATION.md:~560`;
- `GET /api/v1/research/benchmark-matrix`.

The table reports A0, A1, A2, B0 and B2 on ELEC2. It includes the claim "**A0 achieves +12.24% Macro-F1 over B0 (0.8069 vs 0.6845)**".

| Check | Finding |
|---|---|
| Source of the values | **Literals** in `src/amda/api/routes/research.py:44-95` |
| Generating code | No script, notebook export, result file or test produces them. A repository-wide search found the numbers only in these documents (plus coincidental digit matches inside raw data CSVs) |
| A0 = 0.8069 | Identical to the **static ELEC2 champion's training macro-F1** in `artifacts/models/registry_manifest.json`. That is a single trained model, not an adaptive policy run |
| Seeds | The protocol requires 5 seeds; no multi-seed run artefact exists |

**Verdict: unverified.** The comparative claims, the "+12.24%" improvement, the adaptation rates and the compute-cost indices must not be cited until the experiments are actually run. The endpoint now labels every row `UNVERIFIED_STATIC`. I did not edit the README or research guide, so that your reports stay as they are; please correct or footnote them yourself.

## 2. Claims affected by confirmed defects

| Claim / quantity | Defect | Effect | Status after remediation |
|---|---|---|---|
| Per-feature "drift detected" flags (`feature_drift_scores.is_drift_detected`, `is_ks_drift`) | G9: KS α = 0.40 | Measured 46% flags on identical distributions (vs about 5%) | **Fixed.** All historical flag counts are inflated and must be recomputed |
| Aggregate severity $S$ / $D_t$ | G9 does not affect $S$ | Unaffected by G9 | Values are unchanged, but see G20 and G21 |
| Severity categories and decisions | **G20**: the operational code uses 0.25/0.60 (decision rules 0.30/0.60); the frozen protocol says 0.05/0.10 | No historical operational decision followed the frozen protocol | **Open (U1).** Every decision record conflicts with protocol v1.0.0 |
| JS component of $D_t$ | **G21**: $\sqrt{JSD}$ (distance) with equal-width bins, against protocol divergence with quantile bins | Every $D_t$ ever produced differs from the protocol definition | **Open (U7).** Either amend the protocol text or recompute |
| Drift for any project whose reference resolved to `telecom_churn` or to an upload that was not the training data | G10 | Drift measured against the wrong reference; non-telecom schemas gave HTTP 500 | **Fixed going forward.** Past monitoring runs cannot be trusted unless their reference is verified |
| Labelled performance degradation with string labels | G11 | Accuracy/F1 near 0, creating false RETRAIN triggers | **Fixed going forward.** Past runs with non-integer labels are invalid. Bundled samples use 0/1 labels and were not affected |
| Monitoring and decision persistence in the live setup (Supabase mode) | G1/G2 | `mon_run_…` ids were rejected by the UUID PK, so runs and decisions lived only in memory | **Fixed** (raises; UUID ids). Historical runs and decisions from the live app are lost; they existed only in process memory |
| Candidate lineage in MLflow | G16 | Candidates were labelled "Champion (Production)" | **Fixed going forward.** MLflow stage tags before this date are unreliable |
| Dataset fingerprints for trained models | G12 | `auto_generated_hash`, fabricated row counts | **Fixed going forward.** Past model→data lineage is unverifiable |

## 3. Results that remain valid

| Component | Why it remains valid |
|---|---|
| Candidate evaluation gate (`multi_metric_v1`) | Verified by direct execution: margins, guardrails, adequacy checks, paired bootstrap (B=1000, 95%, seed 42), precedence, determinism. Config hash `e1225fee0ebfff7b` matches the frozen values. **Valid as an implementation** |
| Atomic promotion (local CAS / Postgres RPC) | Covered by the existing suite (283 tests pass) |
| Leakage-safe preprocessing | Code-level: split happens before fit, and transforms are fitted on train only |
| Individual metric implementations (KS statistic, normalised W1, PSI) | Match the protocol. JS differs (G21) |
| LLM non-authority | Verified: no code path lets the LLM select or alter an action |

## 4. Experiments requiring (re)runs

| Experiment | Required for | Blocked by |
|---|---|---|
| A0 vs B0/B2/A1/A2 on ELEC2, 5 seeds | Any comparative claim | U1, U4, U12 (a policy must exist that matches the protocol), and an experiment runner (none exists) |
| Null calibration of $D_t$ per sample size | Justifying θ = 0.05/0.10 (my measurement: noise floor ≈ 0.05 at n = 500) | U1 |
| Scenarios 1–7 in `protocol_v1.yaml` | Policy behaviour claims | U3, U4, G24 (no history/regime store) |
| Recurring A→B→A | REUSE claims | G24, G26: **not implemented**, so it cannot be run |

## 5. Research limitations (current code)

- **No confidence $Q_t$, root-cause evidence $R_t$, history $H_t$ or regime store.** The "five-factor" contribution is **not implemented** in the operational path.
- **The operational decision is a threshold rule tree.** It is not utility-based, and costs are unused.
- **REUSE does not reuse a historical model**, and UPDATE is never executed.
- **Classification only.** Fixed hyperparameters, no model selection.
- **One test environment.** Tests run in `local_memory` mode only, so Supabase/RLS behaviour is not covered by automated tests.

---

## 6. Update after policy v1.1

- **Now testable with code:** scenarios 1 (no drift), 3 (concept drift → RETRAIN → promotion), 4 (A→B→A → REUSE), 6 (cost-sensitive A0 vs A2), 7 (missing labels) and 8 (unsupported UPDATE). They are covered by `tests/integration/test_policy_v1_1_lifecycle.py` and `tests/unit/test_amda_policy_v1_1.py` on **synthetic** data. These are **functional tests, not experiments**: no multi-seed comparison and no measured adaptation cost or recovery time.
- **Still not run:** a comparative benchmark of A0 vs B0/B2/A1/A2 on ELEC2 under protocol v1.1. `evaluate_variant` now gives every variant the same engine and evidence, which is the prerequisite. An experiment runner is still needed.
- **Historical v1.0 decisions are not comparable to v1.1 decisions:**
  - the meaning of REUSE and SKIP changed;
  - the thresholds changed;
  - benefit now comes from measured performance.

  Any prior result reported "per action" must be relabelled or rerun.

## 7. Update after U3 and U5 (2026-10-29)

- **Degradation is now absolute** ($M_{ref}-M_t$). Every stored `degradation` value from before this date is relative (Δ_rel = Δ_abs / baseline) and must be converted before being compared or aggregated.
- **Decisions made before U3 had no confidence requirement.** The simulation shows 14–35% false RETRAIN on 50-row noisy batches under that rule, so any "adaptation rate" from earlier runs overstates warranted adaptations.
- **Only synthetic simulations exist so far** for the confidence and degradation choices (`scratchpad/confidence_sim.py`, `scratchpad/u5_sim.py`). They justify the design but are not experimental results on real datasets.
