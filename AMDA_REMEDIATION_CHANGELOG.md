# AMDA — Remediation Changelog

**Date:** 2026-10-28. Covers Phases 1, 2 and part of 7.

**Scope rule:** only confirmed defects that restore the frozen spec or plain correctness were changed. Every research-changing choice (U1–U12 in `AMDA_INTENDED_SYSTEM_SPEC.md`) is **untouched** and waiting for operator approval.

**Reversibility:**
- Before any edit, every pre-existing file was copied to `/private/tmp/claude-501/-Users-himanshi-Desktop-amda-research/5ddbf11a-aecb-49cb-a750-e6b4d0c34bd6/scratchpad/backup_originals/` (`src/`, `tests/`, `supabase/`, `configs/`, `frontend/src/`).
- That backup is needed because much of the code was already uncommitted or untracked, so `git` cannot restore it.
- Nothing was committed or pushed.
- No frozen config, artifact, model, upload, MLflow store or research report was modified.

---

## Modified files

| File | Gap | Root cause | Fix | Compatibility |
|---|---|---|---|---|
| `src/amda/api/security.py` | G3 | Unconfigured secret fell back to the public `DEV_JWT_SECRET`; tokens were forgeable | Unconfigured: an **ephemeral per-process** random secret plus a warning. Known dev keys still accepted outside production, with a warning | **Sessions end on restart** until `AMDA_JWT_SECRET` (≥32 chars) is set in `.env`. Multi-worker deployments must set it |
| `src/amda/api/security.py` | G4 | `if owner_id and …` skipped the check for ownerless projects | Ownerless projects are accessible to explicit members only | Records without an owner become private |
| `src/amda/persistence/repository.py` | G1 | Every Supabase error or empty insert silently wrote to a process-local dict | New `PersistenceError`. In `supabase_cloud` mode, failures raise, including a missing client and the swap paths. Legacy behaviour only with `AMDA_ALLOW_LOCAL_FALLBACK=true`. `update` with no matching row returns `None` (not-found, not failure) | **Behaviour change for the live app.** Writes that used to vanish into memory now return 503. Apply migration `20261028000001` first |
| `src/amda/api/app.py` | G1 | — | `PersistenceError` → HTTP 503 `PersistenceUnavailable` with a sanitised message | New error shape |
| `supabase/migrations/20261028000001_schema_alignment.sql` (**new**) | G2, G40 | The app writes a `local_users` table and columns the schema lacked | Additive only: `local_users` (RLS on, no policies); `data_profiles.dataset_id, summary_stats`; `model_versions.algorithm, hyperparameters, dataset_version_id, preprocessor_path, model_artifact_path, preprocessor_artifact_hash`; `candidate_validations.adaptation_execution_id, candidate_score, incumbent_score` | Not applied by me (no production access). The operator must run it |
| `src/amda/services/monitoring_service.py` | G2 | `id="mon_run_<hex>"` was rejected by the UUID PK | `run_id = str(uuid4())` | Old in-memory run ids no longer occur |
| `src/amda/services/monitoring_service.py` | G9 | The KS **weight** 0.40 was passed as the KS **significance level** (46% null flag rate) | New `ks_significance` (default 0.05, protocol value), stored in `calculation_config` | $D_t$ unchanged; only `is_ks_drift` / `is_drift_detected` flags change |
| `src/amda/api/routes/monitoring.py` | G9 | — | `EvaluateMonitoringRequest.ks_significance` (0<α<1) | Optional field |
| `src/amda/services/monitoring_service.py` | G10 | The reference chain fell back to the oldest upload CSV, then **`telecom_churn` for any project** | The reference is the **recorded training source**: an upload path with a **SHA-256 check**, or a sample id. Legacy states accept only a real, hash-verified dataset-version file of the same project. Anything else returns **409 `REFERENCE_UNAVAILABLE`** and a FAILED run. Missing reference features also return 409 (previously a 500 `KeyError`) | Legacy projects trained before this change return 409 until retrained |
| `src/amda/services/monitoring_service.py` | G11 | Raw labels were compared with label-encoded predictions | `_encode_labels`: maps through the stored `target_classes` (canonical 1/1.0/"1"); unknown labels are excluded. Legacy (no classes): accepted only if labels are already encoded ints of `model.classes_`, otherwise `LABELS_UNMAPPABLE` (not scored) | Legacy string-label projects report "not evaluated" instead of wrong metrics |
| `src/amda/agents/automl_tools.py` | G12 | The training-time dataset version was synthetic (`auto_generated_hash`, `rows=test*5`, a fake `.parquet`) | Links to the real uploaded version via `storage_path`, or records the real path/hash/row count, or `sample://<id>` | — |
| `src/amda/agents/automl_tools.py` | G11, G32 | Target mapping not persisted; `task_type` always binary | `reference_states.metadata.target_classes` and `reference_source`; `task_type` binary/multiclass from the class count | — |
| `src/amda/agents/automl_tools.py` | G16 | Candidates logged as "Champion (Production)" in MLflow | `register_as_champion` flag; RETRAIN passes `False` → "Candidate (Staging)" | — |
| `src/amda/agents/automl_tools.py` | G17 | `top_features` held metric names; `is_llm_generated=True` hard-coded | Uses real model-native importances (labelled as such) and the real LLM flag | — |
| `src/amda/agents/automl_pipeline.py`, `src/amda/api/routes/automl.py` (`run_pipeline`) | G10, G12 | Training provenance was discarded | `reference_source` (`upload` + path + sha256, or `sample`) is threaded to persistence | New optional kwargs |
| `src/amda/api/routes/automl.py` (`upload-dataset`) | G5, G33 | No size limit; hash literal `"upload_hash"`; duplicate headers silently renamed | Streamed 50 MB limit (HTTP 413), real SHA-256, duplicate header columns → 400, empty file → 400 | Uses the same limit as `/datasets/upload` |
| `src/amda/api/routes/automl.py` (`project-status`) | G18 | Fabricated `macro_f1=0.8 / accuracy=0.85` defaults | `null` when not recorded | UI must handle `null` |
| `src/amda/api/routes/datasets.py` | G6, G40 | Project-less datasets readable by anyone; `data_profiles` missing NOT NULL columns | 403 for project-less datasets; inserts `row_count`, `column_count`, `null_count_total` | — |
| `src/amda/api/routes/policy.py` | G7 | Anonymous callers persisted `policy_decisions` rows | Authentication required | The Policy tab already sends the token |
| `src/amda/models/artifacts.py` (**new**) | G8 | `joblib.load` on DB-supplied paths | `safe_load_artifact`: only under trusted roots (`AMDA_ARTIFACTS_ROOT`, default `artifacts/`, plus every `ModelRegistry` base dir); verifies the SHA-256 recorded in sibling `metadata.json` when present | Containment always applies. Hash checks apply to artifacts registered after this change (older ones carry no hash) |
| `src/amda/models/registry.py` | G8, G14 | Per-instance manifest copies overwrote each other; non-atomic writes; a corrupt manifest silently became empty | Process-wide lock; reload before every mutation; atomic temp-file + `os.replace`; a corrupt manifest raises; records `artifact_hashes`; registers its base dir as trusted; new `set_status`, `find_by_artifact_path`; `promote_to_active` archives every other active entry of the project | A corrupt manifest now stops registry construction (fails loudly) |
| `src/amda/services/adaptation_execution_service.py` | G8, G40, G11, G16 | Unsafe loads; candidate version collided with champion v1; no class-encoding check; manifest mutated via a private method | Safe loads; DB version = max(version)+1 per `model_id`; candidate `preprocessor_path` and real hash recorded; **fails closed on incumbent/candidate class mismatch**; `registry.set_status` | — |
| `src/amda/services/champion_lifecycle_service.py` | G8, G15 | Unsafe loads; registry sync built a non-existent id, so `KeyError` was swallowed | Safe loads; sync resolves the entry by artifact path | — |
| `src/amda/api/routes/research.py` | G41 | Hard-coded benchmark presented as "verified" | Each row carries `provenance: UNVERIFIED_STATIC…`; values unchanged | New field |
| `frontend/src/components/MonitoringTab.tsx` | G19 | `Math.random()` input plus hard-coded stats, table and histogram | Shows persisted project runs (`GET /monitoring/projects/{id}/runs`): severity, $D_t$ with thresholds/weights/α, per-feature metrics and flags, performance evidence, explicit loading/empty/error/failed states. The unbacked histogram was removed | Requires a signed-in project |
| `frontend/src/App.tsx` | G19 | — | Passes `projectId` to `MonitoringTab` | — |
| `tests/integration/test_remediation_phase1_2.py` (**new**) | all above | — | 24 regression tests | — |

## Deliberately not changed (awaiting approval or out of confirmed scope)

| Gaps | Reason |
|---|---|
| G20 / U1, G21 / U7, G36 / U5 | Severity thresholds, JS definition and degradation definition are research-changing |
| G22–G26 | Confidence, history, RCA, utility engine and historical REUSE are new research components needing approved designs |
| G13 / U10 | Cold-start bootstrap rule |
| G28 / U9, G38 | Which data RETRAIN uses, and the new champion's reference |
| G29 / U11 | Re-approval semantics |
| G37, G39, G42, G43 | Product or ops decisions |
| `README.md`, `docs/RESEARCH_GUIDE.md` | Research reports are preserved. Their unverified numbers are flagged in `AMDA_RESEARCH_VALIDITY_REASSESSMENT.md` |

---

# Phases 3–7 (policy v1.1, approved by the operator on 2026-10-28: U1, U7, U9, U12)

**Design:** `AMDA_POLICY_V1_1_DESIGN.md`. The frozen v1.0 files (`protocol_v1.yaml`, `configs/policies/default_amda.yaml`) are **not modified**.

## New files

| File | Purpose |
|---|---|
| `protocol_v1_1.yaml` | Protocol amendment: JS definition (U7), calibrated thresholds (U1), RETRAIN data (U9), unified engine (U12) |
| `configs/policies/amda_policy_v1_1.yaml` | Engine configuration (numeric values carried over from frozen v1.0) |
| `src/amda/policy/amda_policy.py` | **The single authoritative policy**: $z_t$, safety gates → feasibility → measured-benefit utility $U(a)=\Delta_a/\tau_{severe}-\lambda c_a$ → tie-break SKIP>REUSE>UPDATE>RETRAIN; rule-based $R_t$; $Q_t$ explicitly UNAVAILABLE; variants A0/A1/A2/B0/B2 |
| `src/amda/monitoring/calibration.py` | Null-calibrated θ₁/θ₂ (P95/P99, seed 42, 300 draws, size grid, cached) |
| `tests/unit/test_amda_policy_v1_1.py` | 23 engine and calibration tests |
| `tests/integration/test_policy_v1_1_lifecycle.py` | End-to-end scenarios 1, 3, 4, 7 and unsupported UPDATE |

## Modified files

| File | Change |
|---|---|
| `src/amda/services/monitoring_service.py` | θ default = calibrated (explicit values honoured, method recorded). Records `batch_source` (path + SHA-256 or sample id). `reference_window_id` now uses the champion's reference **window** (it was the reference-state id, a live FK violation). Removed the cross-version reference-state fallback. New `load_batch_dataframe`, `compute_distribution_distance` |
| `src/amda/api/routes/monitoring.py` | `theta_1`/`theta_2` default to `None` (calibrated) |
| `src/amda/services/adaptation_decision_service.py` | Rule tree replaced by `amda_policy.decide`. Builds $z_t$ from persisted evidence: labelled row/class counts from the recorded batch, and historical candidates (archived champions with recorded references; compatibility, regime distance vs calibrated θ₁, measured F1 on the batch). Fingerprint covers every policy input. The snapshot stores utilities, rejected reasons, $R_t$, not-modelled components and the REUSE target. Defaults: `policy_version=amda_policy_v1.1`, `min_retrain_samples=None` (→ frozen 50) |
| `src/amda/api/routes/adaptation.py` | Request defaults as above |
| `src/amda/services/adaptation_execution_service.py` | **RETRAIN (U9):** trains on reference ∪ labelled batch. The combined set is written to `data/uploads/<pid>/retrain_<exec>.csv`, fingerprinted, registered as a dataset version, and recorded in the candidate's `hyperparameters.training_source`. The candidate gets **its own reference state and reference window** (fixes G38). **REUSE:** re-verifies the historical target, runs the frozen `multi_metric_v1` gate on the labelled batch, and stores the validation; switching goes through the existing approved, atomic promotion. Legacy REUSE decisions (old "keep champion" meaning) now fail explicitly |
| `src/amda/api/routes/policy.py` | `/policy/evaluate` runs the unified engine on what-if evidence (variants A0/A1/A2/B0/B2) and labels the result `what_if` |
| `src/amda/orchestration/nodes.py` | The LangGraph policy node uses the unified engine with calibrated thresholds |
| `src/amda/policy/engine.py` | Docstring marks `AMDAEngine` as legacy and non-authoritative (code unchanged, so v1.0 stays reproducible) |
| `frontend/src/components/AutoMLStudioTab.tsx` | Added the missing execution panel. The Run, Cancel, Reject form, error display and execution/validation result were never rendered before. Added **explicit promotion** (with policy-approval confirmation) |
| `frontend/src/components/DataStudioTab.tsx` | Replaced 3 hard-coded files and a non-existent profile id with the project's real datasets (rows, columns, SHA-256) and real column profiles. The old UI read `profile.features`, which the API never returns |
| `frontend/src/api/client.ts`, `frontend/src/App.tsx` | `listDatasets`, `getDataset`, `getApprovedEvaluationPolicies`, `approveEvaluationPolicy`, `promoteCandidate`; pass `projectId` |

## Existing tests updated, and why

| Test | Change | Reason |
|---|---|---|
| `test_stage4_1_decision_engine` 01, 02, 05, 12, 17 | Expect `SKIP` (`SKIP_STABLE_STREAM` / `SKIP_VIRTUAL_DRIFT_CONFIRMED` / `SKIP_UNSUPERVISED_DRIFT_UNVERIFIED`) instead of `REUSE` | U12: keeping the champion is SKIP |
| `test_stage4_1_decision_engine` 03, 15 | Fixtures state the labelled-row count (`evaluated_samples`); 15 passes `min_retrain_samples: 20`; code `RETRAIN_MEASURED_DEGRADATION` | v1.1 requires labelled-row evidence (frozen min 50) |
| `test_stage4_1_2_remediation` def03, def04, def05 | Same (labelled count; SKIP semantics; reason text `macro-F1 degradation=… < 0.0500`) | U12 |
| `test_stage4_0_3_remediation` test_04 | Strong categorical shift is now `high`, asserted against the recorded calibrated θ₂ | U1 |
| `test_stage4_2_adaptation_execution` (fixture + test_09) | The fixture records the champion's reference (file + SHA-256 + classes) and a labelled monitoring batch, and links every decision. test_09: a legacy REUSE decision now fails with `LEGACY_DECISION_SEMANTICS` and the champion is unchanged | U9, U12 |
| `test_langgraph_workflow` (unlabelled drift) | Expects SKIP instead of a deferred RETRAIN | `missing_label_behavior: mark_unavailable` |

---

# U10 — Gated bootstrap registration (approved 2026-10-29)

| File | Change |
|---|---|
| `src/amda/services/candidate_evaluation_policy.py` | New `BootstrapGateConfig` / `evaluate_bootstrap_gate` (`bootstrap_majority_v1`): beat the training-majority baseline with a paired-bootstrap 95% CI lower bound > 0, under multi_metric_v1 adequacy rules |
| `src/amda/persistence/repository.py` | New `create_bootstrap_champion_version`: atomic first-champion insert. Store lock locally; `uq_one_champion_per_project` in Postgres → `ChampionSwapClientError` on conflict |
| `src/amda/services/training_registration.py` (**new**) | Candidate path for trainings in a project with a champion: compatibility check, head-to-head `multi_metric_v1` on the candidate's holdout, and a linked decision → execution → validation so the existing promotion endpoint applies |
| `src/amda/agents/automl_tools.py` | Removed the non-atomic "demote every champion, insert new champion" (G13). Outcomes: `CHAMPION_BOOTSTRAPPED` / `BOOTSTRAP_REJECTED` / `CANDIDATE_VALIDATED` / `CANDIDATE_REJECTED` / `CANDIDATE_INCOMPATIBLE`. Rejected models get no reference state. The model version records its dataset version, preprocessor path and hash. Bootstrap is recorded in `champion_promotions` as `PROMOTION` with `metadata.kind=BOOTSTRAP` (fits the existing CHECK constraint; no migration needed) |
| `src/amda/agents/automl_pipeline.py` | Computes the gate after training. Logs MLflow runs as candidates. Returns `champion_status`, `bootstrap_gate`, `candidate_evaluation` |
| `src/amda/api/routes/automl.py` | No longer overwrites the lifecycle with `MODEL_AVAILABLE` after a rejected bootstrap |
| `src/amda/api/routes/policy.py` | `window_id=None` for what-if records. Previously `"api_request_window"`, which violates the UUID FK and would return 503 under strict persistence |
| `frontend/src/components/AutoMLStudioTab.tsx`, `frontend/src/types/index.ts` | Registration-outcome panel with real gate numbers and a Promote button for a validated candidate |
| `tests/integration/test_bootstrap_gate_u10.py` (**new**, 11 tests) | Gate unit tests; atomicity (8 concurrent bootstraps → exactly 1 champion); API: pass, reject, candidate validated and promoted, candidate rejected, incompatible |
| `tests/integration/_legacy_bootstrap_gate.py` (**new**) + module hooks in 6 suites | The six suites written before U10 train on **pure-noise labels** to exercise monitoring and decision logic. For them only, the gate still computes its real statistics but is forced to pass (`bypassed_for_test`). **Production has no bypass**; the gate itself is tested without one |
| `tests/integration/test_policy_v1_1_lifecycle.py` | Scenario 4: regime-B training is now a validated candidate and is promoted explicitly |

---

# U3 — Evidence confidence $Q_t$ (approved 2026-10-29: lower-bound utility, 95%)

| File | Change |
|---|---|
| `src/amda/services/candidate_evaluation_policy.py` | `bootstrap_relative_degradation`, `bootstrap_relative_gain` (paired), vectorised macro-F1 replicates, 101-quantile summaries (B=1000, seed 42) |
| `src/amda/services/monitoring_service.py` | Labelled runs persist `performance_metrics.degradation_bootstrap` |
| `src/amda/services/adaptation_decision_service.py` | Passes degradation quantiles to the engine. Computes the champion's predictions on the batch and a paired gain bootstrap for every historical candidate. The fingerprint includes the evidence lower tails. The snapshot stores `confidence`, `confidence_by_action`, `benefit_lower_bounds`, `confidence_level` |
| `src/amda/policy/amda_policy.py` | `confidence_level` (config). `lower_bound`, `prob_exceeds`, `break_even`. Utilities use the 95% lower bound. Missing evidence fails closed. New code `SKIP_LOW_CONFIDENCE`. REUSE ranked by lower-bound gain. $Q_t$ removed from `not_modelled` |
| `configs/policies/amda_policy_v1_1.yaml`, `protocol_v1_1.yaml` | `confidence` section; U3 and U10 amendments |
| `src/amda/api/routes/policy.py` | Optional `performance_degradation_lower_bound`; otherwise the what-if value is treated as exact and flagged `confidence_assumed_certain` |
| `src/amda/orchestration/nodes.py` | The LangGraph policy node bootstraps the window's labels against incumbent predictions |
| `tests/unit/test_amda_policy_v1_1.py` | Helpers supply explicit evidence distributions; 7 new confidence tests (29 total) |
| `tests/integration/test_policy_v1_1_lifecycle.py` | Scenario 5: noisy 60-row batches with no real change → SKIP, with bootstrap evidence recorded |
| `test_stage4_1_decision_engine` (03, 15), `test_stage4_1_2_remediation` (def03) | Hand-made runs now include explicit synthetic `degradation_bootstrap` evidence. Without it they correctly fail closed |

---

# U5 — Absolute performance degradation (approved 2026-10-29)

| File | Change |
|---|---|
| `src/amda/monitoring/performance_metrics.py` | `calculate_performance_degradation` → $M_{ref}-M_t$ / $L_t-L_{ref}$ (no division by the baseline; `epsilon` kept for signature compatibility) |
| `src/amda/services/candidate_evaluation_policy.py` | `bootstrap_relative_degradation` → `bootstrap_degradation`; `bootstrap_relative_gain` → `bootstrap_gain` (absolute; gain no longer needs the baseline) |
| `src/amda/policy/amda_policy.py` | `HistoricalCandidate.relative_gain` removed; `relative_gain_quantiles` → `gain_quantiles` (absolute). Units documented |
| `src/amda/services/adaptation_decision_service.py`, `monitoring_service.py`, `orchestration/nodes.py` | Use the absolute helpers |
| `src/amda/api/routes/policy.py` | What-if REUSE gain gets certain quantiles (it was ineligible since U3: a regression from the previous change, now fixed); the snapshot states the definition |
| `frontend/src/components/MonitoringTab.tsx` | Δ label says "absolute drop … (metric points)" |
| Tests | `test_performance_metrics` (0.125→0.10, 0.10→0.08, −0.10→−0.08, MAE 0.20→0.10); `test_api_endpoints` degradation endpoint 0.125→0.10; engine unit-test helper field names |

# U11 — Re-approval and retries (approved 2026-10-29)

| File | Change |
|---|---|
| `src/amda/services/adaptation_execution_service.py` | `_attempt_key` / `_latest_attempt` helpers. `approve_recommendation`: REJECTED → 409 `DECISION_REJECTED` (dead re-approval branch removed); FAILED/CANCELLED → new attempt record (previously it silently returned the old FAILED/CANCELLED record, and on Supabase the duplicate key would have been refused); QUEUED treated as active; PENDING_APPROVAL → APPROVED atomically. `reject_recommendation` follows the latest attempt and is idempotent on an already rejected decision. `get_execution_plan` reports the latest attempt and `execution_attempt` |
| `tests/integration/test_reapproval_u11.py` | New: 4 tests (rejection final, idempotent approval, retry after cancel, retry and rejection after failure) |
| `AMDA_POLICY_V1_1_DESIGN.md` §13, `protocol_v1_1.yaml` | Rule recorded |

# Browser check fixes (2026-10-29)

Found by walking sign-up → train → monitor → decide → approve → run in the browser against an isolated in-memory backend (no Supabase/Groq credentials). Launch config: `.claude/launch.json` (new); the backend script lives in the session scratchpad.

| File | Change | Why |
|---|---|---|
| `src/amda/data/samples.py` | ELEC2 sample entries are listed only when `data/raw/elec2.csv` exists; loading without it raises (HTTP 404). Drifted row count corrected to 1000 | Without the file, random features with random UP/DOWN labels were served as "Australian Electricity Market" |
| `src/amda/api/routes/automl.py` | `project-status` returns the champion's `reference_source` (type, sample_id, path) from its reference state | The UI needs it to offer only matching batches and to block monitoring the training data |
| `frontend/src/components/AutoMLStudioTab.tsx` | Curated cards built from the backend catalogue (were 6 hard-coded cards; 3 silently loaded other datasets, sizes were invented). Training form: one algorithm per run (radio), SVM/XGBoost removed (backend rejects them), CV folds / class weight / early stopping removed (never sent), read-only task type, truthful training log. Drift tab: batch picker (paired drifted sample + "Upload batch CSV"), never reuses the training data, guard + warning if the batch is the champion's training data. No approval gate for SKIP; gate hidden once an execution exists (shown again after FAILED/CANCELLED, U11). Upload no longer overwritten by the baseline auto-load. Executive synthesis rendered as Markdown (React elements, no HTML injection). "TreeSHAP" label → "Feature Importances". Upload limit text 100MB → 50 MB | "Run Drift Evaluation" scored the training file against itself (F1 0.86, Δ −0.23); "Authorize" was offered on SKIP |
| `frontend/src/components/PolicyTab.tsx` | Renamed "Adaptation Policy What-If"; removed local-only Approve/Reject (showed "Approved ✓" with no backend call); confidence badge from the engine (was hard-coded 0.87); invented rule cards (R1/R3/R5, "4 features PSI > 0.25") replaced by the engine's reason codes, R_t and utilities; degradation slider marks τ 0.05/0.10 (were 0.25/0.50); raw LaTeX removed | Misleading |
| `frontend/src/components/ApprovalsTab.tsx` (new), `App.tsx` | Approvals screen lists the project's real decisions and latest execution attempt (was a second copy of the what-if simulator) | No real approval queue existed |
| `frontend/src/components/OverviewTab.tsx` | Rewritten on real data: counts, monitoring history chart from completed runs, recent decisions, signed-in user's name | Every number, the chart and the activity feed were hard-coded; greeting defaulted to "Himanshi" |
| `frontend/src/components/ModelsTab.tsx`, `api/client.ts` | Lineage from `/models/versions` (status per version); MLflow column relabelled "Stage at logging"; "serving live inference" / LaTeX claims removed | Lineage (v1.0 Oct 19 → v2.0 Dec 14) was invented; AMDA has no inference endpoint |
| `frontend/src/App.tsx` | Champion re-read when Overview or Models opens | Models showed "No Active Champion" after training |
| `frontend/src/components/MonitoringTab.tsx` | Thresholds shown with 3 decimals | Calibrated 0.047 / 0.051 displayed as "0.05 / 0.05" |
| `frontend/src/types/index.ts` | Catalogue pairing fields; policy outcome fields | Typing |

# U13 — RETRAIN training window (approved 2026-10-29, replaces U9)

| File | Change |
|---|---|
| `src/amda/services/adaptation_execution_service.py` | `_build_retrain_dataset` trains on the labelled batch only; the gate's holdout is therefore new-regime rows only. Composition records `training_rule`, `previous_reference`, `reference_rows: 0` |
| `src/amda/policy/amda_policy.py` | RETRAIN rationale text says "trained on the labelled batch (window)" |
| `tests/integration/test_policy_v1_1_lifecycle.py` | Scenario 3 composition now (0, 200). New `test_concept_reversal_with_large_reference_is_recoverable` (1200-row reference, inverted 300-row batch → candidate passes → promoted → next batch SKIP) |
| `protocol_v1_1.yaml`, `AMDA_POLICY_V1_1_DESIGN.md` §14 | U13 recorded; U9 marked superseded, not deleted |
| `tests/integration/test_stage4_2_adaptation_execution.py` | Fixture batch 60 → 200 labelled rows. Under the window, a 60-row batch gives a ~12-row holdout, below the gate's 20-row minimum, so the gate fails closed (documented U13 consequence); the test's intent is a sound RETRAIN passing the gate |
| `frontend/src/components/AutoMLStudioTab.tsx` | Approving the evaluation policy `multi_metric_v1` is now an explicit inline button shown when promotion needs it, instead of a native `confirm()` inside the promote action (the preview pane auto-dismisses dialogs, so the click silently did nothing there) |

# Remaining screens (2026-10-29)

| File | Change | Why |
|---|---|---|
| `src/amda/api/routes/projects.py` | `GET /projects` adds `champion_version` and `champion_training_data` (from the champion's reference state) | Cards showed "None" and a hard-coded "elec2.csv" |
| `frontend/src/components/ProjectsTab.tsx` | Removed the three invented fallback projects shown when the list fails (an error is shown instead); real champion version and training data; "Isolation: Tenant RLS" → your access (Owner/Member); subtitle no longer claims row-level security | Fabricated content |
| `frontend/src/components/ResearchTab.tsx` | Table renamed "Policy Comparison Table (ELEC2) — unverified", amber warning that the numbers are hard-coded and not produced by any experiment or under v1.1; removed the "+12.24% Macro-F1 Gain" badge, "Verified", "N = 5 runs", "Optimal Pareto / Over-adapted" verdicts; notes that the runtime uses the v1.1 amendments | Unverified numbers were presented as verified results (the provenance label existed only in the export) |
| `frontend/src/components/OrchestrationTab.tsx`, `App.tsx` | Sends the real project id (was `'amda_dashboard_run'` → 404); errors shown on screen (were console-only, so the button appeared to do nothing); neutral window labels (row ranges); explanation rendered as Markdown; trace header shows how many of the 9 nodes ran | Broken run, silent failure |
| `src/amda/agents/groq_client.py` | When no candidate was trained (e.g. SKIP), the deterministic synthesis says "Not run" instead of "FAILED / REJECTED"; LaTeX `$S$` → D_t | Wrong claim |
| `tests/unit/test_groq_explainer.py` | New test: no candidate → not reported as rejected | |
| `frontend/src/components/SettingsModal.tsx` | Shows the actual v1.1 policy values (calibrated θ, τ 0.05/0.10 absolute, λ and costs, 95% lower bound) instead of invented ones (0.15 PSI, −0.05, 0.80 confidence); "AMDA v4.4" removed; Supabase text no longer claims RLS (the API uses the service-role key) | Invented configuration |
| `frontend/src/components/SimpleMarkdown.tsx` (new) | Shared minimal Markdown renderer (React elements only) used by AutoML Studio and LangGraph | |

# U16, U17 — Action-specific benefit and new promotion gate (approved 2026-12-24)

Policy version `amda_policy_v1.3`, gate version `macro_f1_v2`. Evidence: `experiments/results/benefit_gate_v1`. No database migration.

| File | Change |
|---|---|
| `src/amda/policy/action_benefit.py`, `src/amda/policy/amda_policy.py`, `configs/policies/amda_policy_v1_1.yaml` | The benefit an action may claim is its 95% lower bound times rho, the share of the predicted benefit that earlier runs of that action achieved. No history gives rho = 1 (the v1.2 rule) |
| `src/amda/services/action_outcomes.py` (new) | Scores every executed candidate, promoted or not, against the old champion on the next different labelled batch and stores the result once in `execution_metrics.next_batch_outcome` |
| `src/amda/services/candidate_evaluation_policy.py` | New gate `macro_f1_v2`: macro-F1 gain >= 0.01 with a 95% lower bound above zero. Accuracy, precision and recall changes are still reported but no longer block |
| `src/amda/services/champion_lifecycle_service.py`, `adaptation_execution_service.py`, `training_registration.py` | New candidates use `macro_f1_v2`; candidates validated under `multi_metric_v1` stay promotable. **Each project must approve `macro_f1_v2` before its next promotion** |
| `frontend/src/components/DecisionCenter.tsx`, `AutoMLStudioTab.tsx` | Approve the version the candidate was evaluated with; the decision page shows "Past recovery" per action |
| `frontend/src/types/index.ts` | `hyperparameter_tuning` was missing from the type, so `tsc` failed |

**Trade-off:** on the held-out runs false rejections fell from 52% to 33%, but false promotions rose from 26% to 44%.

**Not covered:** the LangGraph and what-if paths pass no history (rho = 1). UPDATE is still not executable in the platform.

# U18 — Real streams and external baselines (approved 2026-12-24)

`experiments/real_streams_study.py`, rules in `protocol_v1_1.yaml`. River 0.27.0 is listed in `experiments/requirements.txt` only; the platform does not use it.

Result: AMDA v1.3 meets the pre-registered claim rule against ADWIN, Page-Hinkley, DDM, v1.2 and the static model for both learners, but not against loss-triggered retraining without a gate (B4), drift-triggered (B2) or periodic (B1) retraining. Adaptive Random Forest has the higher macro-F1 on 5 of 6 (RF) and 6 of 6 (SGD) real streams. See `U18_result` in the protocol.
