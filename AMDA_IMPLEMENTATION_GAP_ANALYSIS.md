# AMDA — Implementation Gap Analysis

Compares `AMDA_INTENDED_SYSTEM_SPEC.md` against the source as it stood on 2026-10-28 before any remediation. All files were downloaded locally and read directly. Line references point to the pre-remediation files; backups are kept outside the repo.

**Severity scale:**
- **Critical:** silent data loss, or invalidated research results.
- **High:** a security or correctness defect in the main path.
- **Medium:** a spec deviation with a workaround.
- **Low:** cosmetic or audit-quality.

**Fix class:**
- **Confirmed-fix:** restores the frozen spec or obvious correctness, so it can be fixed now.
- **Approval:** research-changing; see U-items in the spec.
- **Missing:** a feature to be built after approval.

---

## 1. Entry points (actual)

| Stage | Entry point | Implementation |
|---|---|---|
| Auth | `POST /api/v1/auth/signup|login` | `api/routes/auth.py`, `api/security.py` |
| Project | `POST /api/v1/projects` | `api/routes/projects.py` |
| Upload (UI) | `POST /api/v1/automl/upload-dataset` | `api/routes/automl.py:105` |
| Upload (alt) | `POST /api/v1/datasets/upload` | `api/routes/datasets.py:66` |
| Train | `POST /api/v1/automl/run-pipeline` | `agents/automl_pipeline.py` → `agents/automl_tools.py` |
| Monitor | `POST /api/v1/automl/run-drift-pipeline`, `/monitoring/evaluate` | `services/monitoring_service.py` |
| Decide | `POST /api/v1/adaptation/decide` | `services/adaptation_decision_service.py` (rule tree) |
| What-if policy | `POST /api/v1/policy/evaluate` | `policy/engine.py` (`AMDAEngine`) |
| Execute | `/adaptation/decisions/{id}/approve`, `/executions/start` | `services/adaptation_execution_service.py` |
| Promote | `/adaptation/models/promote|rollback`, `/projects/{id}/policies/approve` | `services/champion_lifecycle_service.py` (not in UI) |
| Demo graph | `POST /api/v1/orchestration/run` | `orchestration/workflow.py`, `nodes.py` |

**Runtime persistence (actual):** `.env` contains `SUPABASE_URL` and keys, with no `AMDA_PERSISTENCE_MODE`. So `get_persistence_mode()` returns **`supabase_cloud`** (`persistence/client.py:253-271`). The operator's live app runs against Supabase, **with silent in-memory fallback** on every failed query.

---

## 2. Gap table

| ID | Stage | Intended | Actual | Severity | Fix class |
|---|---|---|---|---|---|
| G1 | 8 Persistence | Durable; failures surface | Any Supabase error is logged and the write goes to a process-local dict (`repository.py:71-114`, `612-614`) | **Critical** | Confirmed-fix |
| G2 | 8 Schema | App ↔ schema consistent | `monitoring_runs.id` is UUID (`migrations/20261025000003:10`) but the app writes `"mon_run_<hex>"` (`monitoring_service.py:140`). `policy_decisions.monitoring_run_id` is a UUID FK. `local_users` is in no schema or migration. The result in the live setup: monitoring runs and decisions **silently stay in memory** | **Critical** | Confirmed-fix (IDs); Approval/ops (local_users vs Supabase Auth) |
| G3 | 1 Auth | No known secret | Hard-coded `DEV_JWT_SECRET` is used whenever `AMDA_ENV`≠production. `.env` has no `AMDA_JWT_SECRET`, so live local tokens are forgeable with the public string (`security.py:25,59-61`) | High | Confirmed-fix |
| G4 | 1 AuthZ | Deny unless owner/member | `verify_project_ownership` allows any user when `owner_id` is empty (`security.py:266-268`) | High | Confirmed-fix |
| G5 | 1 Upload | Server-side size limit, real fingerprint | The UI's endpoint has no size limit, an optional project check, and hash `"upload_hash"` (`automl.py:105-173`) | High | Confirmed-fix |
| G6 | 1 AuthZ | Dataset access checked | `GET /datasets/{id}` and `/profile` skip the check when `project_id` is empty (`datasets.py:238,256`) | Medium | Confirmed-fix |
| G7 | 1 AuthZ | No anonymous writes | `POST /policy/evaluate` persists a decision for anonymous callers (`policy.py:31-72`) | Medium | Confirmed-fix |
| G8 | 8 Artifacts | Integrity-checked deserialisation | `joblib.load` on DB-supplied paths with no containment or hash (`monitoring_service.py:194`, `adaptation_execution_service.py:578,703,716`, `champion_lifecycle_service.py`) | High | Confirmed-fix (containment + hash when recorded) |
| G9 | 4 Drift | $I_{KS}$ at α=0.05 | The weight 0.40 is passed as α (`monitoring_service.py:330`). Measured null flag rate: 46% | High | Confirmed-fix (restores frozen α) |
| G10 | 4 Reference | Project-specific; unavailable means explicit error | The chain is dataset version (normally a fake `.parquet`) → **oldest CSV in the upload dir** → `sample_id` → **`telecom_churn` for any project** (`monitoring_service.py:580-620`) | **Critical** | Confirmed-fix (no sample substitution); U8 for the window |
| G11 | 2/4 Labels | Persisted target mapping | `LabelEncoder` is never persisted. Monitoring compares raw labels against encoded predictions (`monitoring_service.py:716-766`), which is wrong for string labels | High | Confirmed-fix |
| G12 | 3 Baseline | Real dataset fingerprint | The training-time dataset version is synthetic: `sha256="auto_generated_hash"`, `row_count=test_samples*5`, a non-existent `.parquet` (`automl_tools.py:765-773`) | High | Confirmed-fix |
| G13 | 3 Baseline | Explicit bootstrap registration, atomic | All champions are demoted, then the new one inserted, as separate non-atomic writes (`automl_tools.py:815-830`) | Medium | Approval (U10) + Confirmed-fix (atomicity) |
| G14 | 3 Registry | Consistent registry | Each service instance holds its own manifest copy and rewrites the whole file, so concurrent instances lose each other's entries. The write is non-atomic, and a corrupt manifest silently becomes empty (`registry.py:43-57`) | High | Confirmed-fix |
| G15 | 7 Registry sync | Manifest reflects champion | The promotion sync builds `{pid}_{models.name}_v{n}`, but candidates are registered as `candidate_{name}`, so the result is `KeyError` and the sync is skipped (`champion_lifecycle_service.py:589-592`) | Medium | Confirmed-fix |
| G16 | 3/6 MLflow | Candidates labelled as candidates | Every training run, retrain candidates included, is logged `is_champion=True` / "Champion (Production)" (`automl_tools.py:563-575`) | Medium | Confirmed-fix |
| G17 | 9 XAI record | Truthful | `xai_explanations.shap_summary.top_features` contains metric names; `is_llm_generated=True` is hard-coded (`automl_tools.py:899-909`) | Low | Confirmed-fix |
| G18 | 9 UI | Real values | `/automl/project-status` substitutes `macro_f1=0.8 / accuracy=0.85` (`automl.py:443-444`) | Medium | Confirmed-fix |
| G19 | 9 UI | Real charts | `MonitoringTab.tsx:20-48` posts `Math.random()` arrays; Data Studio lists hard-coded files | High | Confirmed-fix (Phase 7) |
| G20 | 4 Severity | θ = 0.05/0.10 (frozen) | Monitoring uses 0.25/0.60; decision rules use 0.30/0.60; `AMDAEngine` 0.05/0.10 | **Critical (research)** | **Approval U1** |
| G21 | 4 JS | Divergence, quantile bins | $\sqrt{JSD}$ with equal-width bins (`drift_metrics.py:97-130`) | High (research) | **Approval U7** |
| G22 | 4 Confidence | $Q_t$ | Absent everywhere | High | **Missing (U3)** |
| G23 | 5 Engine | One authoritative policy over $z_t$ | Two engines. The operational one is a rule tree over $(S, \Delta_{miss}, labels, \Delta)$ with no $Q,H,R,C$. `AMDAEngine` has costs but proxies benefit from $S$ and is unwired. **REUSE/SKIP semantics are inverted** between them | **Critical (research)** | **Approval U4, U12** |
| G24 | 5 History | $H_t$, regimes | No regime store, no similarity computation; `has_compatible_historical_concept` is always input or `False` | High | **Missing** |
| G25 | 5 RCA | $R_t$ | Absent | Medium | **Missing** |
| G26 | 6 REUSE | Switch to a validated historical model | No-op that keeps the incumbent (`adaptation_execution_service.py:488-522`) | High | Missing (after G24) |
| G27 | 6 UPDATE | Incremental update or explicit unsupported result | Unsupported is marked FAILED (acceptable); a supported model raises `NotImplementedError`, which is caught as FAILED (`:553-608`). The pipeline never produces incremental models | Medium | Confirmed-fix (explicit `UNSUPPORTED` status) + Missing (SGD path) |
| G28 | 6 RETRAIN data | Appropriate training data | The dead branch reads `summary_snapshot.current_dataset_path`, never written. The fallback is the first project dataset whose file exists (`:916-950`) | High | Approval U9 + Confirmed-fix (record batch path) |
| G29 | 6 Lifecycle | Re-approval semantics | The REJECTED→APPROVED branch is unreachable because REJECTED is terminal (`:84`, `:260-291`) | Low | **Resolved (U11, 2026-10-29):** REJECTED terminal; retries after FAILED/CANCELLED open new attempts |
| G30 | 7 Gate | Frozen multi-metric | **Matches the spec** (all values verified). Project settings can override thresholds, and promotion then fails closed on the hash mismatch | — | None |
| G31 | 7 Promotion | Atomic, approvals preserved | **Matches** (CAS + RPC). Not in UI; no separation of duties (`require_human_approval: false` in frozen config, consistent) | Low | UI work |
| G32 | 2 Task type | Explicit; regression only if complete | Classification only; `task_type` is hard-coded `binary_classification` even for multiclass | Medium | Confirmed-fix (truthful label); regression = Missing |
| G33 | 2 Validation | Duplicate columns, class support | No duplicate-column check; class support is checked only at the split (≥2 per class for stratify) | Low | Confirmed-fix |
| G34 | 3 AutoML | Selected estimator | 4 fixed estimators, no tuning or selection, validation split unused (documented; not claimed) | Low | Document |
| G35 | 9 LLM | Explain only | **Matches**: no LLM authority anywhere | — | None |
| G36 | 4 Perf Δ | Spec absolute $M_{ref}-M_t$ | Relative $(b-c)/(|b|+\epsilon)$ (`performance_metrics.py:53`) | Medium (research) | **Approval U5** |

---

## 3. Dependencies

- **G1 → G2:** strict persistence would make every ID or column mismatch fail loudly. G2 must be fixed at the same time, otherwise monitoring breaks in the live (Supabase) setup.
- **G10 depends on G12:** the reference must be pinned to the real training file, so the baseline dataset version needs real path and hash.
- **G23** depends on U1, U3, U4, U12. **G26** depends on G24.
- **G20 and G21** change every reported severity, so historical results need reassessment (see `AMDA_RESEARCH_VALIDITY_REASSESSMENT.md`).

## 4. Order of remediation

1. **Phase 1 (security/persistence):** G1, G2-IDs, G3, G4, G5, G6, G7, G8, G14.
2. **Phase 2 (drift/metric correctness):** G9, G10, G11, G12, G15, G16, G17, G18.
3. **Phases 3–4:** blocked on approvals U1, U3, U4, U5, U7, U12.
4. **Phase 5:** G27, G28, G29 (partly blocked on U9, U11).
5. **Phase 7:** G19.

---

## 5. Additional gaps confirmed during remediation

| ID | Stage | Intended | Actual | Severity | Fix class |
|---|---|---|---|---|---|
| G37 | 9 Demo graph | Operates on project data | `POST /orchestration/run` always uses the bundled ELEC2 file and the static ELEC2 champion, whatever `project_id` is (`orchestration.py:55-58`). It is a benchmark demo, not project orchestration | Medium | Document / Approval |
| G38 | 7→4 Lifecycle | Monitoring continues after promotion | Promotion creates no `reference_state` for the new champion. Every later decision is `SKIP (ERR_NO_REFERENCE_STATE)`, so the loop stops after the first promotion | **High** | Approval U8/U9 (which data defines the new reference) |
| G39 | 1 AuthZ | Members can be invited | No API ever creates `project_members`. Only owners can use a project; roles exist only in tests | Medium | Missing |
| G40 | 8 Schema | Valid inserts | RETRAIN candidates reused the registry's version number (v1) under the champion's `model_id`, which violates `UNIQUE(model_id, version_number)` in Postgres. `data_profiles` inserts omitted the NOT NULL `row_count`/`column_count` | High | Confirmed-fix |
| G41 | Research | Reported results are measured | `/research/benchmark-matrix` and the README/RESEARCH_GUIDE tables (including "+12.24% Macro-F1 vs B0") are **hard-coded literals**. No experiment script in the repo produces them, and A0's 0.8069 equals the static ELEC2 champion's training macro-F1 | **Critical (research)** | Labelled as unverified; experiments required |
| G42 | 7 Promotion | Rollback gated | Rollback needs no passing validation, only a non-rejected target | Low | Approval |
| G43 | 1 Signup | — | In Supabase mode, if Supabase Auth sign-up fails, the local user id is not in `auth.users`, so the `profiles` FK insert fails. Previously this was silently kept in memory; it now returns 503 | Medium | Ops decision (Supabase Auth only vs local auth) |

Remediation status for every ID is in `AMDA_REMEDIATION_CHANGELOG.md`.
