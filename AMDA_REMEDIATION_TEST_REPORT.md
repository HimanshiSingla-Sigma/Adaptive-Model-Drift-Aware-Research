# AMDA — Remediation Test Report

**Date:** 2026-10-28. Every result below was executed and observed. Nothing is inferred.

---

## 1. Environment

| Item | Value |
|---|---|
| Interpreter | `/Users/himanshi/Desktop/amda_research/.venv/bin/python` (CPython 3.14; numpy 2.5.4, scikit-learn 1.9.1, FastAPI 0.144.0) |
| Runner | `unittest` (pytest is not installed in the venv; all 28 test modules are `unittest`-based) |
| Isolation | Tests ran in a **scratch copy** of the repository, so they never wrote to the real `artifacts/`, `data/uploads/` or MLflow store. Copy: `/private/tmp/claude-501/-Users-himanshi-Desktop-amda-research/5ddbf11a-aecb-49cb-a750-e6b4d0c34bd6/scratchpad/work_copy`. It contains `src`, `tests`, `configs`, `supabase`, `protocol_v1.yaml`, `data/samples`, `frontend/dist`, the notebook data, and only the ELEC2 benchmark model from `artifacts/models` |
| Persistence | `AMDA_PERSISTENCE_MODE=local_memory`; all Supabase and Groq variables unset (no network, no production data) |
| MLflow | `sqlite:///artifacts/mlflow.db` inside the scratch copy |

**Exact command** (from `scratchpad/run_tests.sh`):
```
env -u SUPABASE_URL -u SUPABASE_KEY -u SUPABASE_SERVICE_ROLE_KEY -u SUPABASE_ANON_KEY \
    -u NEXT_PUBLIC_SUPABASE_URL -u NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY -u GROQ_API_KEY \
  AMDA_PERSISTENCE_MODE=local_memory PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 \
  MLFLOW_TRACKING_URI=sqlite:///artifacts/mlflow.db \
  .venv/bin/python -m unittest discover -s tests -t . -p 'test_*.py'
```

## 2. Results

| Run | Code state | Tests | Pass | Fail | Error | Skip |
|---|---|---|---|---|---|---|
| Baseline #1 | original | 278 | 271 | 6 | 1 | 0 |
| Baseline #2 (fixtures added) | original | 283 | 282 | 1 | 0 | 0 |
| After Phase 1 | security + persistence fixes | 283 | 283 | 0 | 0 | 0 |
| After Phase 2 | + drift/label/provenance fixes | 283 | 283 | 0 | 0 | 0 |
| **Final** | + G18, G41, new regression module | **307** | **307** | **0** | **0** | **0** |

**Notes on the baselines:**
- **Baseline #1** failures were all environmental. The scratch copy lacked `supabase/` (3 migration-file tests), `frontend/dist` (1), and the notebook ELEC2 CSV (`test_models` setUpClass, `test_data` hash).
- **Baseline #2**'s single failure, `test_orchestration_run_endpoint`, needed the ELEC2 champion artifact. It passed once that fixture was copied in.
- **No pre-existing test had to be changed** to accommodate the fixes.

**Frontend:** `node_modules/.bin/tsc -p tsconfig.app.json --noEmit` exited 0. `vite build` was **not run**, to leave `frontend/dist` unchanged.

## 3. New regression tests (`tests/integration/test_remediation_phase1_2.py`, 24 tests, all pass)

| Test | Gap |
|---|---|
| `test_g3_no_publicly_known_dev_secret_without_configuration` | G3 |
| `test_g3_token_forged_with_dev_secret_is_rejected` | G3 |
| `test_g4_ownerless_project_is_not_public` | G4 |
| `test_g1_supabase_failure_raises_instead_of_silent_memory_write` | G1 |
| `test_g1_empty_insert_result_is_a_failure` | G1 |
| `test_g1_legacy_fallback_only_with_explicit_opt_in` | G1 |
| `test_g1_supabase_mode_without_client_raises` | G1 |
| `test_g8_artifact_outside_trusted_roots_is_refused` | G8 |
| `test_g8_tampered_registry_artifact_is_refused` | G8 |
| `test_g14_concurrent_registry_instances_do_not_lose_entries` | G14 |
| `test_g15_promote_sync_finds_entry_by_artifact_path` | G15 |
| `test_g5_ui_upload_enforces_size_limit` | G5 |
| `test_g5_ui_upload_records_real_sha256` | G5 |
| `test_g33_duplicate_header_columns_rejected` | G33 |
| `test_g6_dataset_without_project_is_not_readable` | G6 |
| `test_g7_policy_evaluate_requires_authentication` | G7 |
| `test_g9_ks_flag_uses_significance_level_not_weight` | G9 |
| `test_g11_string_labels_map_through_training_classes` | G11 |
| `test_g11_unmappable_legacy_string_labels_are_not_scored` | G11 |
| `test_g10_g11_g12_project_reference_and_string_label_performance` (end-to-end: upload → train → monitor with string labels; UUID run id; recorded α) | G2, G9, G10, G11, G12 |
| `test_g10_missing_reference_is_explicit_not_a_sample_substitute` | G10 |
| `test_g10_modified_reference_file_is_rejected` | G10 |
| `test_g17_xai_record_uses_features_and_real_llm_flag` | G17 |
| `test_g18_project_status_reports_no_fabricated_metrics` | G18 |

## 4. Additional verification performed

| Check | Method | Result |
|---|---|---|
| App ↔ schema consistency | The full suite run with a recording store logging every `(table, column)` and non-UUID ID the code writes, compared against `supabase/schema.sql` plus all migrations (`scratchpad/schema_check.py`) | Found `monitoring_runs.id` non-UUID, missing `local_users`, and missing columns in `data_profiles`, `model_versions`, `candidate_validations`. Led to G2/G40 fixes and migration `20261028000001` |
| KS null false-positive rate | 200 null draws, n=300 | α=0.40: 46%; α=0.05: 6% |
| Candidate gate | Direct execution of `MultiMetricEvaluationPolicy` | Better candidate PASSED; identical candidate REJECTED_UNCERTAINTY; n=10 INCONCLUSIVE; deterministic; hash `e1225fee0ebfff7b` |

## 5. Not run / limitations

| Item | Reason |
|---|---|
| Supabase/Postgres integration | No isolated test database was available, and production must not be used. Migration `20261028000001` is **not applied and not executed**; only its columns were cross-checked |
| Protocol scenarios 1–7, baselines, multi-seed experiments | There is no experiment runner, and the policy is not approved (U1/U4/U12) |
| Browser end-to-end check of the new Monitoring tab | Not performed; type-check only |
| `pytest`-specific options (coverage etc.) | pytest is not installed in the venv |

---

## 6. Phases 3–7 (policy v1.1) — results

Same isolated environment and command as Section 1.

| Run | Code state | Tests | Pass | Fail | Notes |
|---|---|---|---|---|---|
| phase4a | Unified engine, before test updates | 307 | 285 | 22 | All 22 analysed. Every one encoded the **approved** semantic change (REUSE→SKIP for "keep champion"; unlabelled drift → SKIP; calibrated categories), used old message wording, or had fixtures without the evidence v1.1 requires (labelled-row counts; champion reference plus batch source). **No defect in the new code was found** |
| phase4b | After fixture and assertion updates | 330 | 329 | 1 | `test_17` still asserted "REUSE" in the explanation text; updated |
| lifecycle | `test_policy_v1_1_lifecycle.py` alone | 5 | 5 | 0 | Scenarios 1, 3, 4, 7 and unsupported UPDATE |
| **final_v11** | Everything | **335** | **335** | **0** | 0 errors, 0 skips |

**New tests:** `tests/unit/test_amda_policy_v1_1.py` (23) and `tests/integration/test_policy_v1_1_lifecycle.py` (5). Every changed existing test is listed with its reason in `AMDA_REMEDIATION_CHANGELOG.md` → "Existing tests updated".

**Frontend:** `tsc -p tsconfig.app.json --noEmit` exited 0 after the AutoML Studio, Data Studio and API client changes. `vite build` was not run.

**Calibration evidence** (`scratchpad/null_calibration.py`, production metric code, seed 42). Per-feature $s_j$ with no drift, reference n=500:

| n_cur | median | P95 | P99 |
|---|---|---|---|
| 30 | 0.142 | 0.209 | 0.248 |
| 50 | 0.114 | 0.165 | 0.186 |
| 100 | 0.085 | 0.119 | 0.136 |
| 200 | 0.064 | 0.092 | 0.104 |
| 500 | 0.047 | 0.069 | 0.080 |
| 1000 | 0.041 | 0.060 | 0.072 |

Median $s_j$ by mean shift (n_cur=200): 0.1σ → 0.072; 0.25σ → 0.112; 0.5σ → 0.182; 1σ → 0.332; 2σ → 0.567.

**Not run:**
- Supabase integration.
- Multi-seed benchmark experiments (no runner exists).
- A browser check of the new UI panels.

## 7. U10 — results

| Run | Tests | Pass | Fail/Error | Notes |
|---|---|---|---|---|
| `test_bootstrap_gate_u10.py` alone | 11 | 11 | 0 | Includes 8-thread concurrent bootstrap → exactly 1 champion |
| Full, before legacy hooks | 346 | 295 | 27 / 24 | All 51 traced to "project has no active champion": six pre-U10 suites train their first model on noise labels, which the gate correctly rejects |
| **Full, final** | **346** | **346** | **0** | Six legacy suites run with an explicit, test-only gate bypass (`tests/integration/_legacy_bootstrap_gate.py`) |

Frontend `tsc --noEmit` exited 0.

## 8. U3 — results

| Run | Tests | Pass | Fail | Notes |
|---|---|---|---|---|
| `tests.unit.test_amda_policy_v1_1` | 29 | 29 | 0 | Includes 7 confidence tests |
| Full, before fixture evidence | 352 | 349 | 3 | Exactly the three hand-made runs with stated degradation but no resamplable evidence. They now fail closed as designed |
| **Full, final** | **353** | **353** | **0** | Includes scenario 5 end to end |

Simulation evidence for the 95% level: `scratchpad/confidence_sim.py` (results in `AMDA_POLICY_V1_1_DESIGN.md` §11).

## 9. U5 — results

| Run | Tests | Pass | Fail |
|---|---|---|---|
| **Full, final** | **353** | **353** | **0** |

Simulation evidence: `scratchpad/u5_sim.py` (see `AMDA_POLICY_V1_1_DESIGN.md` §12). Frontend `tsc --noEmit` exited 0.

## 10. U11 — results

| Run | Tests | Pass | Fail |
|---|---|---|---|
| `tests.integration.test_reapproval_u11` | 4 | 4 | 0 |
| **Full, final** | **357** | **357** | **0** |

No existing test needed changing. No test exercised the old re-approval branch, because it was unreachable.

## 11. Browser check — results (2026-10-29)

Run against an isolated in-memory backend (scratchpad copy, no Supabase/Groq credentials) and the Vite dev server, in the desktop app's built-in browser.

| Flow | Result |
|---|---|
| Sign-up, workspace creation | Works |
| Train on curated sample (bootstrap gate) | Works; CHAMPION_BOOTSTRAPPED with gate CI shown |
| Monitor drifted sample (500 rows) | Works; SKIP_LOW_CONFIDENCE (Q 94.8% < 95%), no approval gate offered (after fix) |
| Monitor uploaded concept-shift batch (300 rows) | Works; RETRAIN (Δ 0.36, LB95 0.32) |
| Authorize → run RETRAIN | Works; candidate trained and **rejected** by the gate with reasons shown (see the risk note on concept reversal) |
| Approvals, Overview, Models, Adaptation what-if | Show real data after the fixes |
| Datasets, Drift Monitor | Correct before and after |
| Not exercised | Projects, Research, LangGraph & XAI, Settings, REUSE/UPDATE and promotion via UI, mobile layout |

| Check | Result |
|---|---|
| Backend suite after the fixes | **357 / 357 pass** |
| `npx tsc --noEmit -p tsconfig.app.json` | Exit 0 |

**Correction:** sections 7 and 9 report "frontend `tsc --noEmit` exited 0". That command used the root `tsconfig.json`, which has `"files": []` and checks nothing, so those statements did not verify the app. The real check above passes on the current code.

## 12. U13 (RETRAIN window) — results

| Run | Tests | Pass | Fail | Notes |
|---|---|---|---|---|
| `test_policy_v1_1_lifecycle` | 7 | 7 | 0 | Includes the new concept-reversal test with a 1200-row reference |
| Full, first run | 358 | 357 | 1 | `test_stage4_2…test_07`: its 60-row fixture batch gives a holdout below the gate's 20-row minimum (documented U13 consequence) |
| **Full, final** (fixture batch 200 rows) | **358** | **358** | **0** | |
| `npx tsc --noEmit -p tsconfig.app.json` | | | | Exit 0 |

**Browser** (isolated backend, same 300-row inverted batch as the failing U9 case):
- RETRAIN; the candidate trained on the batch window **passed** the gate (macro-F1 gain +0.733 on held-out batch rows).
- Promotion went through the new inline policy-approval step, and the candidate became champion v3.
- A second inverted batch was monitored against v3: reference 210 rows, F1 0.97, SKIP_STABLE_STREAM.

Simulation evidence: `scratchpad/retrain_options_sim.py` (`AMDA_POLICY_V1_1_DESIGN.md` §14). It is synthetic, not a benchmark.

## 13. Remaining screens — results (2026-10-29)

| Check | Result |
|---|---|
| Full backend suite (includes the new explainer test) | **359 / 359 pass** |
| `npx tsc --noEmit -p tsconfig.app.json` | Exit 0 |
| Browser: Projects | Real champion version, training data and access shown; no fabricated fallback projects |
| Browser: Research | Table labelled unverified with a warning; no "+12.24%" badge or "Verified" claims |
| Browser: LangGraph & XAI | Run completes (was 404); SKIP reports "Candidate Validation: Not run"; Markdown rendered; "7 of 9 nodes ran" |
| Browser: Settings | Shows the v1.1 policy values |
| Browser: REUSE end to end | Regime A recurs → REUSE of archived v1 (distance 0.034 < 0.075, gain LB +0.990) → authorize → run (no training) → gate passed → promoted; v1 champion again |
