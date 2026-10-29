# AMDA — Actual Implemented Workflow Audit

**Scope:** independent, read-only source audit of `/Users/himanshi/Desktop/amda_research`
**Date:** 2026-10-28
**Method:** source reading, bytecode disassembly (where source was unavailable), direct execution of two pure-math modules from a scratch script, read-only inspection of local artifacts and the MLflow SQLite store. No project file other than this report was created or changed.

---

## 0. Read this first: evidence limitations

This audit had a significant obstacle, and you should know how it affects confidence.

1. **Many files are iCloud-evicted ("dataless").** The project lives in `~/Desktop`, which is synced by iCloud Drive. About 80 tracked files (including `.env`, `.env.example`, `README.md`, every package `__init__.py`, `src/amda/models/registry.py`, `src/amda/integrations/mlflow.py`, `src/amda/api/routes/models.py`, `src/amda/api/routes/orchestration.py`, `src/amda/policy/actions.py`, `src/amda/policy/candidate_validation.py`, `src/amda/monitoring/severity.py`, `frontend/src/api/client.ts`, 6 of 12 Supabase migrations, and most unit tests) return `Operation timed out` on read. I asked iCloud to download them (`brctl download`, which only fetches your own files) but its sync queue was stuck on other projects' `node_modules`, so they never arrived during the audit.
2. **How I worked around it:**
   - **Bytecode:** for 20 evicted modules, a cached `__pycache__/*.cpython-314.pyc` was local and its header mtime/size **matched the current source**, so I disassembled it. Those modules are cited as *"bytecode L<n>"*. Line numbers there are real source line numbers. Modules recovered this way: `api/routes/projects.py`, `api/routes/automl.py`, `api/routes/health.py`, `api/routes/research.py`, `agents/groq_client.py`, `agents/explainer.py`, `models/training.py`, `monitoring/performance_metrics.py`, `monitoring/monitor.py`, `monitoring/windows.py`, `policy/utility.py`, `policy/conditions.py`, plus several schema modules.
   - **Compiled frontend bundle:** `frontend/dist/assets/index-DG7cqStU.js` was readable, so the real endpoint strings, token storage and base URL come from the shipped bundle.
   - **Inference from callers and artifacts:** `ModelRegistry` and the MLflow wrapper could not be read at all. Their behaviour is inferred from call sites, from `artifacts/models/**/metadata.json`, `artifacts/models/registry_manifest.json` and `artifacts/mlflow.db`. These conclusions are labelled **Unknown/Inferred**.
3. **No test suite was run.** It could not be: every package `__init__.py` is evicted (so `import amda` times out), and the venv's `numpy` is partly evicted too. Running the integration tests would also write into `artifacts/` and `data/uploads/`, which this audit was not allowed to do. **No test is reported as passing.**
4. `.git/HEAD` is evicted, so `git log` fails ("not a git repository"). Git history was not used.
5. **The `.env` file could not be read.** So I can describe the default persistence mode from the code, but **I cannot confirm which mode your machine actually runs in.**

---

## 1. Executive summary

AMDA today is a **FastAPI + React application with a real, mostly connected loop from upload to candidate validation.** Several stages are much thinner than the research framing suggests.

**What genuinely works in the code path:**
- Local JWT/PBKDF2 authentication, with project ownership checked on the backend for most routes.
- CSV upload, then a fixed sklearn classification pipeline: cleaning, train-only preprocessing, a stratified 70/10/20 split, one of 4 estimators with fixed hyperparameters, test-set metrics, and joblib artifacts.
- The first trained model is **automatically made champion. No validation and no approval are involved.**
- **Manual** monitoring: you send a batch, and the code computes KS, Wasserstein-1, Jensen–Shannon, PSI, missingness and unseen categories. If labels are present it also computes performance degradation.
- **A deterministic rule-based decision service** (`AdaptationDecisionService`) maps that evidence to REUSE/UPDATE/RETRAIN/SKIP. It uses **no utility function, no cost, no history and no root-cause analysis.**
- RETRAIN execution, after a fingerprint-checked approval, trains a candidate from scratch. It then evaluates the candidate against the champion on the same holdout using a **genuine multi-metric policy with a paired bootstrap CI**, and stores the result.
- A promotion endpoint that is **strictly gated**: passing validation, an approved policy hash, an admin/owner role, and an atomic compare-and-swap.

**What is not what it appears to be:**
- **Two different decision engines exist, and REUSE/SKIP mean opposite things in them.**
  - `policy/engine.py` (`AMDAEngine`, the "Algorithm 1" with utilities, concept recurrence and cost) is only reachable through a stateless "what-if" endpoint and a demo LangGraph run.
  - The operational loop uses `services/adaptation_decision_service.py`, which is a hand-written rule tree.
- **UPDATE is never executed.** It always fails or raises `NotImplementedError`. **REUSE is a no-op** that keeps the incumbent; it does not reuse a historical model.
- **The LLM (Groq) only writes prose.** It never selects or overrides an action. The "explain decision" endpoint in the operational loop does not call an LLM at all; it fills in a string template.
- **Persistence is in-memory by default.** Every database record is lost on restart, while model files, uploads and MLflow runs remain on disk. In Supabase mode, any failed write **silently falls back to the in-memory store**. Several of the app's table and column shapes (non-UUID IDs, a `local_users` table) do not appear to match the migrations, so a split-brain state is likely.
- **Promotion is backend-only.** The shipped frontend has no promote, rollback or policy-approval calls.
- **Monitoring has three correctness defects that affect results:**
  1. The KS *weight* 0.40 is passed as the KS *significance level*. I measured a 46% false-positive drift flag rate on identical distributions.
  2. The reference dataset can silently fall back to the bundled `telecom_churn` sample.
  3. With string class labels, performance monitoring compares raw labels against label-encoded predictions.

---

## 2. Verified project architecture

| Layer | Technology | Entry point | Evidence |
|---|---|---|---|
| Frontend | React + Vite + TypeScript (Tailwind classes) | `frontend/src/main.tsx` (evicted), `frontend/src/App.tsx` | bundle `frontend/dist/assets/index-DG7cqStU.js` |
| API client | `fetch` to `/api/v1`, Bearer from `localStorage["amda_auth_session"]` | `frontend/src/api/client.ts` (evicted) | bundle: `y="/api/v1"`, `localStorage.getItem("amda_auth_session")` |
| Backend | FastAPI, 11 routers under `/api/v1` | `src/amda/api/app.py:84-158` | read |
| Auth | PyJWT HS256 + PBKDF2-SHA256; optional Supabase Auth | `src/amda/api/security.py` | read |
| Persistence | `AMDARepository`, which routes to Supabase (PostgREST) **or** `LocalMemoryStore` (a Python dict) | `src/amda/persistence/repository.py`, `client.py` | read |
| Training | scikit-learn: RF, GBM, LR, DT classifiers | `src/amda/agents/automl_tools.py` | read |
| Artifact store | `joblib` files under `artifacts/models/<project>/<name>/v<n>/` plus a global `registry_manifest.json` | `models/registry.py` (evicted) | inferred from artifacts |
| Experiment tracking | MLflow, local SQLite `sqlite:///artifacts/mlflow.db` plus JSON copies in `artifacts/mlflow_local/` | `integrations/mlflow.py` (evicted) | `artifacts/mlflow.db` (814 runs, 4 registered models, 800 versions) |
| Drift metrics | SciPy/NumPy | `src/amda/monitoring/drift_metrics.py` | read + executed |
| Operational decision | rule tree | `src/amda/services/adaptation_decision_service.py` | read |
| Research decision | utility-based "Algorithm 1" | `src/amda/policy/engine.py`, `utility.py` (bytecode) | read |
| Execution / validation / promotion | services | `adaptation_execution_service.py`, `candidate_evaluation_policy.py`, `champion_lifecycle_service.py` | read |
| Orchestration (demo) | LangGraph `StateGraph` | `src/amda/orchestration/workflow.py:43-98`, `nodes.py` | read; route evicted |
| LLM | `langchain_groq.ChatGroq`, model `GROQ_MODEL` (default `openai/gpt-oss-120b`), `temperature`, `max_retries=2`, `timeout=15s` | `agents/groq_client.py` bytecode L15-36 | bytecode |
| Background jobs / scheduler | **none found** | — | no scheduler, worker, cron, BackgroundTasks or thread pool in readable code |

**Dead or unwired code:**
- `src/amda/agents/drift_adaptation_pipeline.py` (`run_amda_drift_adaptation_pipeline`) is not called by any readable route or by the AutoML route bytecode. The only match is the string `'amda_drift_adaptation'`, used as a "recommended_mode" label.
- That file also hard-codes `sample_count=500` and a synthetic `performance_degradation=0.08` (lines ~151-160). If it is ever wired up, it would fabricate evidence.

---

## 3. Complete end-to-end workflow (as implemented)

### Stage A — Startup
- **Backend:** `uvicorn amda.api.app:app` (module-level `app = create_app()`, `app.py:158`).
  - `load_dotenv()` runs at import (`app.py:13`, `client.py:13`).
  - CORS defaults to localhost dev origins; production requires `AMDA_ALLOWED_ORIGINS` (`app.py:30-81`).
  - If `frontend/dist` exists, the built UI is mounted at `/dashboard` and `/assets` (`app.py:117-123`).
- **What is initialised at import:**
  - The JWT secret (`security.py:66`). It falls back to a **hard-coded dev secret** unless `AMDA_ENV=production` (`security.py:25, 59-61`).
  - The global `_LOCAL_STORE` dict (`client.py:224`).
  - The `repo` singleton (from the evicted `persistence/__init__.py`, imported in `security.py:18`).
  - `monitoring_service`, `adaptation_decision_service`, `adaptation_execution_service` and `champion_lifecycle_service` singletons.
  - `data/uploads/` and `artifacts/` directories are created (`datasets.py:20-21`).
- **Persistence selection** (`client.py:253-271`):
  1. `AMDA_PERSISTENCE_MODE` (`local_memory` or `supabase_cloud`) wins.
  2. Otherwise `supabase_cloud` is used if `SUPABASE_URL` and a key are both set.
  3. Otherwise `local_memory`.
- **External services:** none are required. Supabase, Groq and MLflow are all optional, with fallbacks.
- **Frontend:** Vite dev server. The API base is the relative path `/api/v1`, so it needs the Vite proxy or the `/dashboard` mount (`vite.config.ts` is evicted).

### Stage B — Authentication
- **`POST /auth/signup`** (`auth.py:43-106`):
  - Optionally calls `client.auth.sign_up` on Supabase. Failures are only logged (`:69-70`).
  - **Always** writes `{id, email, display_name, password_hash}` to the `local_users` table and a `profiles` row (`:73-88`).
  - Issues an AMDA JWT (24 h, issuer `amda-auth`, `security.py:109-127`) unless Supabase returned a session.
  - Auto-creates the project "`<name>'s MLOps Workspace`" (`:95-99`).
  - **No email-format or password-strength validation** (the `SignUpRequest` fields are plain `str`).
- **`POST /auth/login`** (`auth.py:109-173`): tries Supabase, then `local_users` with constant-time PBKDF2 verification (`security.py:89-102`). It returns the first owned project or creates one.
- **Token verification** (`security.py:130-217`):
  - Reads unverified claims to learn the issuer.
  - If the issuer is `amda-auth`, verifies with the HS256 secret.
  - Otherwise defers to `supabase.auth.get_user(token)`.
- **Route protection:** routers depend on `get_current_user` (`security.py:224-234`). Ownership is enforced **server-side** by `verify_project_ownership` (`security.py:253-285`). That function allows the owner directly, and for others looks up `project_members` and compares roles in the hierarchy viewer < editor < admin < owner.
- **Unauthenticated endpoints:**
  - `POST /monitoring/drift` and `POST /monitoring/degradation` (`monitoring.py:36-104`) are stateless calculators.
  - `POST /policy/evaluate` (`policy.py:31-72`) uses `get_optional_user` and **writes a `policy_decisions` row even when anonymous**.
  - `/health`, `/automl/sample-datasets` and `/research/*` also need no login.

### Stage C — Project creation
- In the UI, `ProjectsTab.tsx:96` and `AutoMLStudioTab.tsx:403` call `api.createProject`, which sends `POST /projects`.
- The backend (`api/routes/projects.py` bytecode L44-47) calls `repo.create_project(name, description, owner_id=user.id)`.
  - Validation: `name` has `min_length=2, max_length=100` (bytecode L15).
  - The record gets a `slug`, `lifecycle_status="CREATED"`, `is_active=True` and `owner_id` (`repository.py:121-140`).
  - No `project_members` row is created.
  - **There is no failure handling beyond the generic Supabase→local fallback.**
- **Projects are also created implicitly**:
  - at signup and login;
  - in `/automl/run-pipeline` when no `project_id` is sent (bytecode L297-315);
  - in `/automl/run-drift-pipeline` (bytecode L471-478);
  - inside `persist_to_supabase_tool` if the given id is not found (`automl_tools.py:723-747`).
- **Lifecycle field:** `CREATED → DATASET_REGISTERED → TRAINING_IN_PROGRESS → MODEL_AVAILABLE | TRAINING_FAILED`.
- **Delete:** `DELETE /projects/{id}` requires `owner` (bytecode L143-150). It deletes only the `projects` row. Datasets, models, uploads and artifacts are **not** cascaded in local mode.

### Stage D — Dataset ingestion
There are **two upload endpoints**, and **the UI uses the weaker one**.

| | `POST /datasets/upload` (`datasets.py:66-226`) | `POST /automl/upload-dataset` (bytecode L105-173) — **used by the UI** |
|---|---|---|
| Format | `.csv` only | `.csv` only |
| Size limit | 50 MB, streamed (`:19, :98-111`) | **none** (`shutil.copyfileobj`, L125-126) |
| Project check | required, `editor` | **optional**; only if `project_id` is sent (L115-116) |
| Storage | `data/uploads/<project_id>/<uuid12>_<stem>.csv` | `data/uploads/<project_id or user_id>/<uuid10>_<filename>` |
| Hash | real SHA-256 (`:155-159`) | literal string **`"upload_hash"`** (L163) |
| Profile | `profile_dataset` → `data_profiles` (`:183-191`) | none |
| Version | always `version_number=1` (`:172`) | always 1 (L160) |

- **Target column:** the code uses the `target_column` you supply, or else the first name match among `target/label/class/churn/outcome/status/y`, or else the last column (`datasets.py:142-152`, bytecode L144-149).
- **Task type:** `task_type` defaults to `"binary_classification"` and is never inferred.
- **Not implemented:**
  - Regression.
  - Dataset replacement or real versioning. Every upload creates a new `datasets` row with v1.
  - Duplicate-file detection.
- Missing values, categorical handling and duplicates are dealt with later, at training time (Stage E).

### Stage E — Automated ML pipeline
**Path:** UI `api.runAutoMLPipeline` → `POST /automl/run-pipeline` (bytecode L202-343) → `run_automl_multi_agent_pipeline` (`automl_pipeline.py:22-156`). The "agents" are **plain sequential Python function calls**. There is no LLM planning and no LangGraph in this path.

1. **Input validation:**
   - Exactly one of `dataset_id` (resolved by `resolve_secure_dataset_path`) or `sample_id` is required.
   - The target must exist, with ≥10 rows and ≥10 non-null labels.
   - The target needs ≥2 classes (L231-292).
   - `model_type` must be one of `{random_forest, rf, gradient_boosting, gbm, logistic_regression, lr, decision_tree, dt}` (L244-259).
   - **All of these are classifiers. A regression target either fails the ≥2-class check or gets label-encoded into hundreds of "classes".**
2. **Cleaning** (`clean_dataset_tool`, `automl_tools.py:166-241`):
   - Drops exact duplicate rows.
   - Drops rows with a null target.
   - Only *counts* feature nulls; imputation happens later, after the split.
3. **Feature/target preparation** (`preprocess_features_tool`, `:248-313`):
   - The target is `LabelEncoder`-encoded (`:260-261`). **The encoder is not persisted anywhere.**
   - Constant columns are dropped, as are string columns with more than 90% unique values (treated as IDs, `:273-281`).
   - Columns are split into numeric and categorical by dtype.
4. **Split** (`transform_and_split_tool`, `:320-454`):
   - Default shuffled, stratified 80/20, then 1/8 of train goes to validation, giving 70/10/20 (`:358-367`).
   - Stratification is used only if every class has ≥2 rows.
5. **Preprocessing** (`TabularPreprocessor`, `:80-159`), fitted **on train only**:
   - Numeric: `SimpleImputer(missing_strategy)` → Standard, Robust, MinMax or no scaler.
   - Categorical: most-frequent imputation → `OrdinalEncoder(unknown=-1)` → `MinMaxScaler`.
   - A copy is also dumped to `artifacts/preprocessors/<project_id>_preprocessor.joblib` (`:399-410`). It is **overwritten on every training run**, and no reader of this path was found.
6. **Estimators:** fixed hyperparameters (`:481-495`).

   | Estimator | Hyperparameters |
   |---|---|
   | RandomForest | `n_estimators=100, min_samples_leaf=2` |
   | GradientBoosting | `n_estimators=100, max_depth=4` |
   | LogisticRegression | `max_iter=1000` |
   | DecisionTree | `max_depth=8` |

   - **No hyperparameter search, no cross-validation, and no automatic model selection.** The validation split is computed but **never used**.
   - XGBoost is a declared dependency (`pyproject.toml`) but is never imported in this path.
7. **Metrics** on the test split (`:506-551`): accuracy, macro-F1, weighted-F1, macro precision, macro recall, ROC-AUC (binary or OvR), confusion matrix, train time and test-sample count. Feature importances come from `feature_importances_` or normalised `|coef_|`.
8. **MLflow** (`:553-577`):
   - Calls `mlflow_tracker.log_and_register_model(..., is_champion=True)` with tag `stage="Champion (Production)"`.
   - Failures are only logged.
   - This also runs for retrain **candidates** (Stage J), so MLflow labels every candidate as a production champion.
9. **LLM summary:** see Stage I.
10. **Persistence** (`persist_to_supabase_tool`, `:700-934`):
    - Finds or creates the dataset **by name**.
    - Creates a **synthetic** dataset_version (`:765-773`): `row_count = test_samples*5`, `sha256_hash="auto_generated_hash"`, `storage_path="datasets/<name>_v<n>.parquet"`. That parquet file does not exist.
    - `ModelRegistry.register_model(...)` writes the joblib artifacts and `metadata.json`, then calls `promote_to_active` (`:777-800`).
    - **Every existing champion in the project is demoted with separate, non-atomic updates** (`:815-819`).
    - The new `model_versions` row is created with `is_champion=True, status="active"` (`:823-830`).
    - Writes `reference_states` (summary stats taken from the **scaled** train matrix, `:413-424, 836-856`), a reference `monitoring_windows` row, a `workflow_runs` row with step logs, and `xai_explanations`.
    - Two bugs in the `xai_explanations` row: `shap_summary.top_features` holds **metric names**, not features, and `is_llm_generated=True` is hard-coded (`:899-909`).
11. **Errors:** any exception sets the lifecycle to `TRAINING_FAILED` and returns HTTP 500 with the exception text (bytecode L340-343). There is no cleanup of artifacts that were already written.

### Stage F — Model registry and champion lifecycle
- **Two registries exist:**
  1. Repository tables `models` and `model_versions` (`is_champion`, `status ∈ {active, candidate, archived, rejected}`).
  2. The file-based `ModelRegistry`: `artifacts/models/<pid>/<name>/v<n>/{model.joblib, preprocessor.joblib, metadata.json}` plus a **single global** `artifacts/models/registry_manifest.json`, which currently holds 729 entries across all projects.
- **Source of truth:** the code treats the repository `is_champion` flag as authoritative (`repository.get_champion_model_version`, `:435-443`; `champion_lifecycle_service.py:594-599` calls the manifest a "derived cache").
- **How champion selection actually happens:**
  - **Cold start:** automatic, with no gate (Stage E step 10).
  - **Afterwards:** only through `POST /adaptation/models/promote` (Stage K).
- **Restart:** in `local_memory` mode the `model_versions` and champion flags are lost, while the joblib files and the manifest remain on disk. **Nothing re-hydrates the DB tables from the manifest.**
- **MLflow:** registered-model names are per algorithm (`random_forest_classifier`, `decision_tree_classifier`, …), so **versions from every project and every user share one registered model**.

### Stage G — Drift detection and monitoring
**Trigger:** manual only. In the UI, the AutoML Studio "drift" action calls `api.runDriftPipeline` → `POST /automl/run-drift-pipeline` (bytecode L452-524) → `monitoring_service.evaluate_project_monitoring`. The same service is behind `POST /monitoring/evaluate` (`monitoring.py:115-132`, not called by the UI). There is no schedule and no event trigger.

**Flow** (`monitoring_service.py:124-574`):
1. Requires `editor`, an active champion, a `reference_state` for the project, and model/preprocessor files on disk (fail closed, `:143-199`).
2. **Current batch:** a sample id, a registered dataset id (project-checked), or a path in the project uploads dir. It must have ≥5 rows and contain every reference feature (`:202-256`).
3. **Reference data** (`_resolve_reference_dataframe`, `:580-620`) is tried in this order:
   1. the reference dataset's version file. For pipeline-trained models this is normally the synthetic `.parquet` path, so this step fails;
   2. the **oldest CSV** in `data/uploads/<project_id>/`. If a monitoring batch was uploaded before the training file, the batch becomes the reference;
   3. `metadata.sample_id`, which is never written by the training path;
   4. **`load_sample_dataset("telecom_churn")` for any project** (`:616-620`).
   - Step 4 means a heart-disease or custom project can be compared against telecom data. That produces a `KeyError` (HTTP 500) or silently meaningless drift.
   - The reference is the **full raw file**, including the rows that were the test split. It is **not** the `summary_stats` stored in `reference_states`, which are unused for drift.
4. **Per-feature metrics** (`:272-382`):
   - Numeric: `calculate_feature_drift` gives KS, normalised W1, JS (as a distance) and PSI.
   - Categorical: category-frequency JS and PSI, plus a list of unseen categories (`:622-669`).
   - Missingness: Δ = current% − reference%, with a flag at Δ ≥ 0.15.
   - Features with <5 non-null values are skipped (status `INSUFFICIENT_SAMPLES`).
5. **Aggregate:** the plain mean of per-feature severities (`:385-388`). Categories use θ₁=0.25 and θ₂=0.60. Missingness tiers are 0.15 and 0.40. The overall category is the more severe of the two (`:390-432`).
6. **Performance** (`_evaluate_performance`, `:671-800`): only when the target column exists and has ≥5 labels. **It compares the raw `y_true` with predictions in label-encoded space** (`:716-766`). That is correct only when the classes are already `0..k-1` integers, as they are in the bundled samples.
7. **Persistence:**
   - `monitoring_windows` ("current"), `drift_reports`, one `feature_drift_scores` row per feature, `performance_reports` (if labels exist), and `monitoring_runs` with `id = "mon_run_<hex12>"` (`repository.py:407`).
   - Failures before step 6 are logged as `FAILED` runs (`:802-819`).
8. **Response:** the drift endpoint returns `policy_decision: {action: "MONITORED", adaptation_triggered: False}` as a hard-coded constant (bytecode L514-518). The UI then calls `/adaptation/decide` separately (`AutoMLStudioTab.tsx:540-575`).

| Metric | Implemented | Called in real workflow | Persisted / API | Shown in UI |
|---|---|---|---|---|
| KS statistic + p | `drift_metrics.py:35-59` | yes (numeric) | yes, `feature_drift_scores`, `monitoring_runs.feature_metrics` | AutoML Studio drift result (from response) |
| Wasserstein-1 (range-normalised) | `:62-94` | yes (numeric) | yes | yes |
| Jensen–Shannon | `:97-130` (**returns the distance**, not the divergence) | yes | yes | yes |
| PSI | `:133-167`; categorical `monitoring_service.py:644-649` | yes; **not in severity** | yes; `is_psi_drift` sets `is_drift_detected` | yes |
| Missingness Δ | `monitoring_service.py:276-285` | yes | yes | in response |
| Unseen categories | `:636` | yes | only inside the `feature_metrics` JSON | response only |
| Performance degradation | `performance_metrics.py` bytecode L31-60 | yes, if labels | `performance_reports`, `monitoring_runs` | response |
| Staleness, concept similarity | `monitoring/staleness.py` (evicted), `policy/compatibility.py` | **not called** in the operational path | no | no |
| Monitoring tab charts | — | **no**: `MonitoringTab.tsx:20-48` makes **`Math.random()` arrays** and posts them to stateless `/monitoring/drift` | no | **synthetic** |

### Stage H — Deterministic adaptation decision (authoritative operational layer)
- **Endpoint:** `POST /adaptation/decide` (`adaptation.py:24-41`).
- **Function:** `AdaptationDecisionService.evaluate_decision` (`adaptation_decision_service.py:119-554`).
- **Called by the UI** automatically after every drift run, with the defaults `unsupervised_drift_retrain=False` and `min_retrain_samples=20`.

**Fail-closed SKIP gates** (`:135-313`):
- the monitoring run is missing, belongs to another project, or is not `COMPLETED`;
- there is no champion;
- the run's model version ≠ the current champion (lineage);
- the model or preprocessor file is missing, or under another project's folder (`_validate_artifact_path`, `:65-117`);
- the reference state is missing or mismatched;
- `sample_count < 5`.

Each one stores a SKIP decision whose fingerprint covers the sorted reason codes (`:573-670`).

**Evidence used** (`:315-327`). All of it comes from the stored `monitoring_runs` row:
- `S = drift_summary.distribution_severity`
- `Δmiss = drift_summary.max_missingness_delta` and its category
- `labels_available`
- `D = max(deg.macro_f1, deg.accuracy)` if labels exist, otherwise 0
- `n = sample_count`
- `model_type` of the champion

**Not used:** confidence, history, recurrence, root-cause analysis, cost, staleness, budget, utilities (`utility_scores={}` at `:514`), and PSI.

**Feasibility** (`:344-372`):
- UPDATE is feasible only if `model_type.lower()` is in `{sgdclassifier, passiveaggressiveclassifier, perceptron, incremental}`. The pipeline never produces such models.
- RETRAIN is feasible iff `n ≥ min_retrain_samples`.
- REUSE and SKIP are always feasible.

**Rule tree** (`:379-481`). Evaluated top to bottom; the first match wins:
```
if Δmiss ≥ 0.40 or miss_cat == high:            SKIP    (SKIP_CRITICAL_MISSINGNESS)
elif labels_available:
    if D ≥ 0.10:   RETRAIN if feasible else SKIP (RETRAIN_PERFORMANCE_DEGRADATION / SKIP_INSUFFICIENT_RETRAIN_SAMPLES)
    elif D ≥ 0.05: UPDATE if feasible
                   elif RETRAIN feasible and S ≥ 0.60: RETRAIN
                   else REUSE                         (REUSE_MONITORING_WATCHLIST)
    else:          REUSE  (VIRTUAL_DRIFT if S ≥ 0.30 else STABLE_STREAM)
else:
    if S ≥ 0.60:   RETRAIN if unsupervised_drift_retrain and feasible else REUSE
    else:          REUSE
```

**Properties:**
- **Deterministic** for identical stored evidence.
- **Idempotent:** a SHA-256 fingerprint over (project, run, model version, reference, S, Δmiss, labels, D, flags, min samples, policy version) returns an existing decision (`:330-341`).
- The decision is stored in `policy_decisions` with an `evidence_snapshot` and `execution_status="NOT_EXECUTED"`.
- `rejected_reasons` are **not** stored in the snapshot, so a replayed decision returns `{}`.

**Authority:** this service is the only decision source that feeds execution. `AMDAEngine` (Section 8.4) is not connected to execution.

### Stage I — LLM integration
| Call site | Context sent | Role | Can override a decision? | If unavailable |
|---|---|---|---|---|
| `explain_with_groq_tool` (`automl_tools.py:608-693`), at training | dataset name, target, model name, metrics, top importances, cleaning/preprocessing summaries | writes an executive Markdown summary | n/a (no decision) | deterministic template (`:665-680`) |
| `explain_adaptation_evidence` (`agents/explainer.py` bytecode L44-96), only in the LangGraph `groq_explanation_node` (`nodes.py:297-324`) | JSON of the decision, severity, top features, labels, degradation, validation, XAI | narrative explanation | **No.** It runs after `evaluate_policy`, and the result goes only to `explanation` | `synthesize_deterministic_evidence` template |
| `drift_adaptation_pipeline.py:343` | — | dead code | — | — |
| `POST /adaptation/decisions/{id}/explain` (`adaptation.py:62-~100`) | — | **no LLM**: f-string template | — | — |

- **Provider config:** `GROQ_API_KEY` (if absent, the app runs in "A5_AMDA_NO_LLM" offline mode) and `GROQ_MODEL` (default `openai/gpt-oss-120b`).
- `ChatGroq(max_retries=2, timeout=15.0)` (`groq_client.py` bytecode L17-36).
- Errors are only logged.
- Prompts and responses are not persisted, apart from the summary text inside `xai_explanations`.
- **LLM use is optional, and it never decides anything.**

### Stage J — Adaptation execution
**Flow:**
1. `POST /adaptation/decisions/{id}/approve` with `expected_fingerprint` (`adaptation_execution_service.py:204-317`):
   - requires `editor`;
   - SKIP decisions are refused;
   - the fingerprint must equal the stored one;
   - the champion must not have changed;
   - creates an `adaptation_executions` row with status `APPROVED` and idempotency key `exec_<decision>_<fp>`.
2. `POST /adaptation/executions/start` runs **synchronously inside the HTTP request** (`:402-482`). It moves `APPROVED → RUNNING` with a compare-and-swap.

The UI sends the fingerprint it received from the decision response (`AutoMLStudioTab.tsx:205-221`). **The "approval" is a click by the same user. There is no second-person review.**

| Action | What actually happens | Status |
|---|---|---|
| **REUSE** | Writes `SUCCEEDED` with `{candidate_trained: false, champion_retained: true}` (`:488-522`). There is **no historical-model lookup**. | Implemented as a no-op |
| **UPDATE** | Loads the champion. If it lacks `partial_fit` (all 4 pipeline estimators do), it is marked `FAILED` with `UNSUPPORTED_INCREMENTAL_MODEL`. Otherwise it **raises `NotImplementedError`** (`:553-608`). | **Not implemented** |
| **RETRAIN** | See below (`:610-914`) | Implemented, with caveats |
| **SKIP** | Cannot be approved (`:227-231`). If it is reached anyway, it is marked `FAILED` (`:524-551`). | Implemented (recording only) |

**RETRAIN detail:**
- **Dataset** (`_resolve_retrain_dataset`, `:916-950`):
  - The first branch reads `monitoring_run.summary_snapshot.current_dataset_path`, which the monitoring service **never writes**, so the branch is dead.
  - The code therefore takes the **first `datasets` row in the project whose latest version file exists**. That may be the original training file or a monitoring batch.
  - **There is no union of the reference data with new data, and no windowing.**
- **Training:** the same cleaning/preprocessing/split as Stage E, with seed 42 and the champion's algorithm, trained **from scratch**.
- **Champion comparison:** the champion is evaluated on the **identical raw holdout** using its own preprocessor (`:695-752`).
- **Registration:** the candidate is registered with `status="candidate"` and `is_champion=False` (`:761-786`).
- **Gate:** the multi-metric evaluation runs (Stage K), the result is stored in `candidate_validations`, and the candidate is marked `rejected` if it fails.
- **Execution result:** the execution is marked `SUCCEEDED` **even when the candidate is rejected**; the validation result is recorded separately.
- **Side effect:** MLflow logs the candidate as a champion (Stage E step 8).
- **Retraining on the original training file:** the candidate comes out the same as the champion, gain = 0, so it is rejected (`REJECTED_UNCERTAINTY`, Section 16).

**Re-approval bug:** the re-approval branch for `REJECTED` executions (`:260-291`) is unreachable. `REJECTED` is terminal in `VALID_TRANSITIONS` (`:84`), so `_validate_transition` raises 400.

### Stage K — Candidate evaluation and promotion
- **Evaluation policy** (`candidate_evaluation_policy.py:186-455`, config `:41-57`) — the authoritative evaluation implementation:
  - Data adequacy: N ≥ 20, ≥2 classes, every class support ≥ 5 → otherwise `INCONCLUSIVE_INSUFFICIENT_DATA`.
  - Point metrics and a paired bootstrap CI for ΔmacroF1 (B=1000, seed 42).
  - Guardrails are checked first, then uncertainty, then gain (`:379-395`).
  - **The result truly gates promotion**: `rejected` candidates cannot be promoted, and promotion requires a `passed=True` validation (`champion_lifecycle_service.py:302-319`).
  - Project `settings.evaluation_policy_config` may override thresholds (`adaptation_execution_service.py:796-811`). The policy hash then changes, so promotion fails closed (`champion_lifecycle_service.py:434-443`).
- **Promotion:** `POST /adaptation/models/promote` (`champion_lifecycle_service.py:262-606`). It requires:
  1. `admin` (owners pass automatically);
  2. a non-empty reason;
  3. a candidate in the project that is not champion and not rejected;
  4. a passing validation bound to an execution in the same project;
  5. the validation's baseline = the expected current champion;
  6. execution fingerprint = the supplied fingerprint;
  7. `policy_version == "multi_metric_v1"` with the canonical 16-hex hash (`e1225fee0ebfff7b`, verified in Section 16);
  8. an **approved row in `policy_approvals`** for (project, version, hash), created via `POST /adaptation/projects/{id}/policies/approve` (admin);
  9. the expected champion is still current;
  10. the candidate artifacts load and have `predict`/`transform`;
  11. then `repo.atomic_swap_champion`. Locally that is RLock-serialised CAS and idempotency (`client.py:107-214`); in Supabase it is the `atomic_swap_champion_rpc` `SECURITY DEFINER` function using `FOR UPDATE` (`migrations/20261026000004_atomic_champion_swap_rpc.sql:19-260`), with no local fallback (`repository.py:722-806`).
- **Rollback:** `POST /adaptation/models/rollback` (`:608-753`) requires admin and a non-rejected target with readable artifacts. **It does not require a passing validation.**
- **UI:** **none of promote, rollback or policy-approve appear in the shipped bundle.** These steps are API/Swagger only.
- **Separation of duties:** one owner can approve the policy, approve the execution, run it and promote. There is **no independent approver**.

### Stage L — Persistence and restart behaviour
| Store | What lives there | Survives restart? |
|---|---|---|
| `LocalMemoryStore` (default when no Supabase env) | **all** tables: users, projects, datasets, models, model_versions/champion flags, monitoring runs, decisions, executions, validations, approvals, promotions, audit events | **No.** A Python dict (`client.py:18-224`) |
| Supabase/Postgres (if configured) | whatever inserts succeed | Yes. But **any exception falls back to the local dict with only a warning** (`repository.py:71-114`). The schema uses UUID PKs and FKs (`projects.owner_id → profiles.id → auth.users`, `migrations/20261018000001_core_schema.sql:10-21`), while the app writes `id="mon_run_…"`, a `local_users` table and locally generated user UUIDs. Those writes would likely fail and silently stay in memory. **Not verified end-to-end** (migrations 0002/0003/0005 of 2026-10-25/26 are evicted). |
| Filesystem | `data/uploads/<pid>/*.csv` (1,034 dirs), `artifacts/models/**` (1,595 dirs), `artifacts/preprocessors/*`, `registry_manifest.json` | Yes, but orphaned after restart in local mode |
| MLflow | `artifacts/mlflow.db` (SQLite) + `artifacts/mlflow_local/*.json` | Yes |
| Logs | Python `logging` only; no file handler found | process lifetime |

All integration tests force `AMDA_PERSISTENCE_MODE=local_memory` (e.g. `test_stage4_4_end_to_end_acceptance.py:36`, `test_stage4_3_4_atomic_swap.py:50`). **The Supabase path has no test coverage in readable tests.**

---

## 4. Frontend-to-backend mapping

| UI screen/action | Component | API endpoint | Backend function | Persistence effect | Status |
|---|---|---|---|---|---|
| Sign up / log in | `AuthModal.tsx:48,54` | `POST /auth/signup`, `/auth/login` | `auth.sign_up/login` | local_users, profiles, projects; token saved to `localStorage` | Fully connected |
| App bootstrap | `App.tsx:57,66,83-84` | `/models/champion`, `/projects`, `/health`, `/` | `routes/models.py` (evicted), projects | read | Connected (models route unverifiable) |
| Projects list/create | `ProjectsTab.tsx:41,96` | `GET/POST /projects` | projects route | projects | Fully connected |
| AutoML: project status | `AutoMLStudioTab.tsx:369` | `GET /automl/project-status` | bytecode L355-447 | read. **Falls back to fake `macro_f1=0.8, accuracy=0.85`** if metrics are missing (L443-444) | Connected, with defaults that display fake numbers |
| AutoML: samples | `:370,439` | `/automl/sample-datasets`, `/automl/load-sample` | `data/samples.py` | may **write** generated sample CSVs | Connected |
| AutoML: upload | `:466`; `DataStudioTab.tsx:77` | `POST /automl/upload-dataset` | bytecode L105-173 | file + datasets (no size limit, fake hash) | Connected (weaker endpoint) |
| AutoML: train | `:501` | `POST /automl/run-pipeline` | Stage E | files, MLflow, DB, auto-champion | Fully connected |
| AutoML: drift | `:550` | `POST /automl/run-drift-pipeline` | `monitoring_service` | monitoring tables | Connected (correctness issues, Stage G) |
| AutoML: decision | `:320,305,341` | `/adaptation/decide`, `/adaptation/projects/{id}/decisions`, `/decisions/{id}/explain` | decision service; template explain | policy_decisions | Fully connected |
| AutoML: plan/approve/reject/start/cancel/status | `:192-289` | `/adaptation/decisions/{id}/plan|approve|reject`, `/executions/start|{id}|{id}/cancel` | execution service | executions, validations, candidates, audit | Fully connected (synchronous) |
| AutoML: model history | `:354`; `ModelsTab.tsx:34` | `GET /models/history` | `routes/models.py` (evicted) | read | Unable to verify backend |
| **Promote / rollback / approve policy** | — | `/adaptation/models/promote|rollback`, `/projects/{id}/policies/approve` | lifecycle service | swap, promotions, approvals | **Backend exists, not wired to UI** |
| Data Studio file list | `DataStudioTab.tsx:21-50` | — | — | — | **UI-only mock** ("3 days ago", …) |
| Data Studio profile | `DataStudioTab.tsx:58` | `GET /datasets/{id}/profile` | `datasets.py:246-285` | read | Connected |
| Monitoring tab | `MonitoringTab.tsx:20-48` | `POST /monitoring/drift` (no auth) | stateless calculator | none | **Synthetic**: random browser data, hard-coded fallback severities (`:54-55`) |
| Policy tab | `PolicyTab.tsx:34` | `POST /policy/evaluate` | `AMDAEngine` on **user-typed evidence** | writes `policy_decisions` (even anonymously) | Connected, but a what-if sandbox, not the project |
| Orchestration tab | `OrchestrationTab.tsx:16` | `POST /orchestration/run` | LangGraph `create_amda_graph` (route evicted) | `workflow_runs` (per tests) | Connected; route body unverifiable |
| Research tab | `ResearchTab.tsx:32-50` | `/research/benchmark-matrix|protocol|export` | `routes/research.py` | read | Connected (static/benchmark content) |
| Overview / Models lineage visuals | `OverviewTab.tsx`, `ModelsTab.tsx:135` | partly | — | — | Contains mock text, e.g. bundle string "Model promoted to champion · 2h ago" |

---

## 5–7. Ingestion, AutoML, registry, monitoring
Covered in Stages D–G above. Key point: **"AutoML" here means a fixed, user-selected estimator with fixed hyperparameters.** There is no search and no selection.

---

## 8. Mathematical audit (actual formulas)

### 8.1 Drift metrics (`drift_metrics.py`), active
- **KS** (`:35-59`): $D=\sup_x|F_{ref}(x)-F_{cur}(x)|$ via `scipy.stats.ks_2samp`, with NaNs removed. Two constant arrays give D = 0 or 1.
- **Normalised W1** (`:62-94`): $\tilde W = \min\left(1, \frac{W_1(ref,cur)}{\max(pooled)-\min(pooled)+\epsilon}\right)$, ε = 1e-7.
- **"JS divergence"** (`:97-130`): 10 equal-width bins over the pooled range, additive smoothing 1e-7, then `scipy.spatial.distance.jensenshannon(base=2)`. **This returns $\sqrt{JSD}$**, the JS *distance*. Verified: shift = 1σ gives 0.4189, while the true JSD is 0.1755.
- **PSI** (`:133-167`): 10 reference-quantile bins with edges ±∞, smoothing 1e-4, $PSI=\sum (c_i-r_i)\ln(c_i/r_i)$, clipped at ≥ 0.
- **Categorical** (`monitoring_service.py:622-669`): the same JS distance and PSI over the union of observed categories, smoothing 1e-4.

### 8.2 Severity (`monitoring_service.py:330-396`), active
- Numeric feature: $s_j = 0.40\,D_j + 0.30\,\tilde W_j + 0.30\,JS_j$ (weights `alpha_ks, beta_w1, gamma_js`, `:132-134`).
- Categorical feature: $s_j = JS_j$.
- Aggregate: $S = \frac{1}{|F|}\sum_j s_j$ over features with ≥5 values. Unweighted; PSI is excluded.
- Category: low if S < 0.25, moderate if S < 0.60, otherwise high. Missingness tier: moderate if max Δmiss ≥ 0.15, high if ≥ 0.40. The overall category is the more severe of the two.
- **Defect:** `calculate_feature_drift(..., alpha_ks=alpha_ks)` (`:330`) passes the *weight* 0.40 as the KS **p-value threshold**, so `is_ks_drift = p < 0.40`. Measured over 200 null draws: **46% flagged** at 0.40, versus 6% at 0.05. This inflates `feature_drift_scores.is_drift_detected` but does not change $S$.
- **Calibration note (heuristic):** a full 1σ mean shift on one N(0,1) feature gives $s_j = 0.332$, which is only "moderate". $S \ge 0.60$ ("high") is hard to reach because W1 is range-normalised. So the unsupervised RETRAIN branch is effectively unreachable.
- `monitoring/severity.py::calculate_drift_severity` is imported but **not used** by the service. It is used only by the LangGraph node.

### 8.3 Performance degradation (`performance_metrics.py` bytecode L31-60), active
$\Delta_m = \frac{b_m - c_m}{|b_m| + \epsilon}$ for higher-is-better metrics, and $\frac{c_m - b_m}{|b_m|+\epsilon}$ for `{mae, mse, rmse, loss, log_loss}`.
- This is a **relative** degradation. The baseline $b$ is the champion's stored *test-split* metrics.
- The decision uses $D=\max(\Delta_{macroF1},\Delta_{acc})$ (`adaptation_decision_service.py:325-327`).

### 8.4 Decision formulas
- **Operational (active):** the threshold rule tree in Stage H. There is no utility, no tie-breaking (rules are ordered), and the fallback is SKIP on any invalid evidence. Thresholds are hard-coded literals (0.40, 0.10, 0.05, 0.60, 0.30, 10, 20). `configs/policies/default_amda.yaml` is evicted and **is not read by this service**.
- **Research `AMDAEngine` (`engine.py`, `utility.py`; used only by `/policy/evaluate` and LangGraph):** defaults θ₁=0.05, θ₂=0.10, τ=0.10, λ=0.5, c=(1.0, 0.3, 0.1, 0, stale 0.2), w_drift = w_sim = 1.

  $U_{RETRAIN} = w_d\max\left(\frac{S}{\theta_2}, \frac{\Delta}{\tau}\cdot\mathbb 1_{labels}\right) - \lambda c_{retrain}$

  $U_{UPDATE} = w_d\min(S/\theta_1, 2) - \lambda c_{update}$ if incremental and $n \ge 30$, else −999

  $U_{REUSE} = w_s\,\frac{sim}{0.85} - \lambda c_{reuse}$ if a compatible concept exists, else −999

  $U_{SKIP} = -\lambda c_{stale}\cdot staleness$

  Gates run in order: quality/sample (n ≥ 50) → stable → REUSE → UPDATE → RETRAIN → SKIP (`engine.py:104-190`).
  - In the LangGraph node, `has_compatible_historical_concept=False` is hard-coded (`nodes.py:150`), so REUSE is never chosen there.
  - In `/policy/evaluate`, every input is user-typed.
  - **Semantic conflict:** in `AMDAEngine`, SKIP = keep the incumbent and REUSE = load a historical concept. In the operational service, REUSE = keep the incumbent and SKIP = fail closed.

### 8.5 Training metrics, active
sklearn `accuracy_score`, `f1_score(macro|weighted)`, `precision/recall(macro)`, `roc_auc_score` (binary or OvR) on the test split (`automl_tools.py:506-520`).

### 8.6 Candidate acceptance (`candidate_evaluation_policy.py`), active and gating
- $\Delta F1 = F1^{macro}_c - F1^{macro}_i \ge 0.01$. Per-class F1 values are rounded to 4 dp before averaging.
- **Paired bootstrap:** B = 1000 index resamples, shared between both models. $\Delta^{(b)}=\frac1K\sum_k (F1_{c,k}^{(b)}-F1_{i,k}^{(b)})$. Percentile CI at 95%. Requires $CI_{lower} > 0$ (`:128-183, 361`).
- **Guardrails:** $\Delta Acc \ge -0.01$, $\Delta R_k \ge -0.03$ for every class $k$, $\Delta P^{macro} \ge -0.03$.
- **Adequacy:** N ≥ 20, K ≥ 2, $\min_k n_k \ge 5$.
- **Precedence:** guardrail > uncertainty > gain.
- **Config hash:** SHA-256(JSON(config))[:16].
- Verified deterministic (Section 16). The bootstrap is a plain percentile bootstrap; it is not stratified, despite the module docstring.

### 8.7 Cost-aware selection
Only in `AMDAEngine` (via λ·c). **Not active in the operational loop.**

---

## 9. LLM responsibilities and decision authority
See Stage I. **The LLM has zero decision authority.** All actions come from deterministic Python. LLM output is decorative text, generated only during training (always) and in the LangGraph demo.

## 10. Adaptation action implementation
See Stage J. **End-to-end:** RETRAIN (to candidate + validation), REUSE (no-op), SKIP (recorded). **Not implemented:** UPDATE, and REUSE-of-historical-model.

## 11. Candidate evaluation and promotion
See Stage K. This is the **most rigorous part of the codebase**. The two gaps are that it is unreachable from the UI and lacks separation of duties.

## 12. Persistence and restart
See Stage L.

---

## 13. Security and reliability findings (source review, not a certification)

| # | Severity | Finding | Evidence |
|---|---|---|---|
| S1 | High | **Silent Supabase→memory fallback** on any insert/select/update/delete error. This causes split-brain state, lost audit records, and a later `select` reading Postgres may not see data that was written to memory. | `repository.py:71-114`, `:612-614` |
| S2 | High | **Hard-coded development JWT secret** is used whenever `AMDA_ENV` is not production. A deployment that forgets `AMDA_ENV` accepts tokens forged with the public secret. | `security.py:25, 59-61` |
| S3 | High | **Unsafe deserialization:** `joblib.load` on paths taken from DB records. Anyone who can write `model_versions.storage_path` or drop a file in `artifacts/` gets code execution. No artifact hash/signature check (the registry `preprocessor_artifact_hash` is the literal `"cand_hash"` fallback). | `monitoring_service.py:194-196`, `adaptation_execution_service.py:578,703,716,785` |
| S4 | Medium | **Ownerless projects are open to every authenticated user:** `if owner_id and owner_id != user.id` skips the check when `owner_id` is falsy. | `security.py:266-268` |
| S5 | Medium | `/automl/upload-dataset` (the one the UI uses) has **no size limit** and an optional project check (uploads land in the user dir). | automl bytecode L105-126 |
| S6 | Medium | `GET /datasets/{id}` and `/profile` skip authorization when the dataset has no `project_id`. | `datasets.py:238, 256` |
| S7 | Medium | **Anonymous writes:** `POST /policy/evaluate` stores a `policy_decisions` row without auth. `/monitoring/drift` and `/degradation` accept arbitrary arrays without auth (a cheap DoS surface). | `policy.py:31-72`, `monitoring.py:36-104` |
| S8 | Medium | **Error leakage:** the global handler returns `str(exc)`; many routes embed raw exception text and absolute file paths in `detail`. | `app.py:105-115`, `datasets.py:117,130`, automl L343 |
| S9 | Medium | **Non-atomic cold-start champion switch:** demote-all then insert, in separate writes. A crash leaves zero champions, and concurrent trainings can leave two. This bypasses the atomic RPC used for promotion. | `automl_tools.py:815-830` |
| S10 | Medium | **Global shared files without visible locking:** `registry_manifest.json` (all projects), `artifacts/preprocessors/<pid>_preprocessor.joblib` (overwritten each run), and MLflow registered models shared across tenants. | artifacts; `automl_tools.py:399-407` |
| S11 | Low | No email/password validation at signup. A local signup with an email that already exists in Supabase still creates a separate local identity. | `auth.py:24-27, 52-80` |
| S12 | Low | `/adaptation/decide` needs only `viewer` but creates records. | `adaptation_decision_service.py:130` |
| S13 | Low | Token stored in `localStorage` (XSS-readable). | bundle |
| S14 | Low | `resolve_secure_dataset_path` accepts absolute paths. Containment is enforced afterwards via `is_relative_to`, which is adequate, but it also calls `mkdir` on the user dir for every resolve. | `security.py:317-371` |
| R1 | Reliability | Training, monitoring and retraining run **synchronously** in the request thread. Long jobs block the worker, and cancel cannot interrupt `RUNNING`. | `adaptation_execution_service.py:402-482` |
| R2 | Reliability | The audit trail lives in `adaptation_audit_events` in the same store, so it is **lost on restart in local mode**. There is no append-only guarantee beyond convention. | `repository.py:675-697` |

---

## 14. Diagrams

### Diagram 1 — Verified application architecture
```mermaid
flowchart LR
  subgraph Browser
    UI[React/Vite UI<br/>token in localStorage]
  end
  subgraph FastAPI["FastAPI /api/v1 (app.py)"]
    AUTH[auth routes]
    PROJ[projects / datasets]
    AML[automl routes]
    MON[monitoring routes]
    ADP[adaptation routes]
    POL["/policy/evaluate (what-if)"]
    ORC["/orchestration/run (LangGraph demo)"]
  end
  subgraph Services
    PIPE[AutoML pipeline<br/>automl_tools]
    MS[DriftMonitoringService]
    DS[AdaptationDecisionService<br/>rule tree]
    ES[AdaptationExecutionService]
    EP[MultiMetricEvaluationPolicy]
    CL[ChampionLifecycleService]
    ENG[AMDAEngine<br/>utility Algorithm 1]
  end
  REPO[AMDARepository]
  MEM[(LocalMemoryStore<br/>default, volatile)]
  SB[(Supabase Postgres<br/>optional, silent fallback)]
  FS[(data/uploads, artifacts/models<br/>joblib + registry_manifest.json)]
  MLF[(MLflow SQLite<br/>artifacts/mlflow.db)]
  GROQ{{Groq LLM<br/>optional, text only}}

  UI --> AUTH & PROJ & AML & MON & ADP & POL & ORC
  AML --> PIPE --> FS & MLF & REPO
  PIPE -.summary.-> GROQ
  AML --> MS
  MON --> MS --> FS & REPO
  ADP --> DS --> REPO
  ADP --> ES --> PIPE & EP & FS & REPO
  ADP --> CL --> REPO & FS
  POL --> ENG
  ORC --> ENG
  ORC -.explanation.-> GROQ
  REPO --> MEM
  REPO -. if configured .-> SB
```

### Diagram 2 — Actual end-to-end user journey
```mermaid
flowchart TD
  A[Sign up / log in] --> B[Auto-created workspace project]
  B --> C[Upload CSV or load sample]
  C --> D["Run AutoML (choose 1 of 4 classifiers)"]
  D --> E[Model trained, metrics on 20% test split]
  E --> F["AUTOMATIC champion<br/>(no validation, no approval)"]
  F --> G[User uploads or picks a monitoring batch]
  G --> H["Run drift (manual)<br/>KS/W1/JS/PSI/missingness (+perf if labels)"]
  H --> I["/adaptation/decide (auto-called by UI)<br/>rule tree"]
  I -->|SKIP| Z1[Recorded; cannot be approved]
  I -->|REUSE / UPDATE / RETRAIN| J[User approves with fingerprint]
  J --> K[Start execution - synchronous]
  K -->|REUSE| Z2[SUCCEEDED no-op]
  K -->|UPDATE| Z3[FAILED: no partial_fit / NotImplemented]
  K -->|RETRAIN| L[Train candidate from scratch on 1 project dataset]
  L --> M[Head-to-head holdout + multi-metric bootstrap gate]
  M -->|fail| Z4[Candidate rejected; execution SUCCEEDED]
  M -->|pass| N["Candidate awaits promotion"]
  N -.API only, not in UI.-> O["Admin approves policy multi_metric_v1"]
  O -.API only.-> P["POST /adaptation/models/promote<br/>atomic CAS swap"]
  P --> F2[New champion]
```

### Diagram 3 — Operational deterministic decision flow
```mermaid
flowchart TD
  S0[monitoring_run id] --> G1{run exists, same project,<br/>COMPLETED?}
  G1 -- no --> SK[SKIP fail-closed]
  G1 -- yes --> G2{champion exists, lineage matches,<br/>artifacts on disk, reference state,<br/>n >= 5?}
  G2 -- no --> SK
  G2 -- yes --> FP{same evidence fingerprint<br/>already decided?}
  FP -- yes --> RET[return stored decision]
  FP -- no --> M{max missingness delta >= 0.40?}
  M -- yes --> SK2[SKIP critical missingness]
  M -- no --> L{labels available?}
  L -- yes --> D1{D >= 0.10?}
  D1 -- yes --> R1{n >= 20?}
  R1 -- yes --> RT[RETRAIN]
  R1 -- no --> SK3[SKIP insufficient samples]
  D1 -- no --> D2{D >= 0.05?}
  D2 -- yes --> U{incremental model?<br/>never true for pipeline models}
  U -- yes --> UP[UPDATE]
  U -- no --> H{S >= 0.60 and n >= 20?}
  H -- yes --> RT
  H -- no --> RU[REUSE watchlist]
  D2 -- no --> RU2[REUSE stable/virtual drift]
  L -- no --> H2{S >= 0.60 and<br/>unsupervised_drift_retrain=true<br/>default false}
  H2 -- yes --> RT
  H2 -- no --> RU3[REUSE]
```

---

## 15. Evidence-backed implementation status

| Capability | Actual status | Evidence | Limitation |
|---|---|---|---|
| Authentication | **Implemented, not verified end-to-end** | `security.py:82-234`, `auth.py:43-188` | Default dev JWT secret; local users volatile; no input validation |
| Project creation | **Implemented, not verified end-to-end** | projects bytecode L44-47, `repository.py:121-140` | Implicit creation in 4 places; delete does not cascade |
| Dataset ingestion | **Partially implemented** | `datasets.py:66-226`; automl bytecode L105-173 | UI endpoint has no size cap and a fake hash; no versioning/replacement; classification-only task type |
| Automated preprocessing | **Implemented, not verified end-to-end** | `automl_tools.py:80-313` | Fixed recipe; label encoder not persisted |
| Classification training | **Implemented, not verified end-to-end** | `automl_tools.py:461-601` | 4 estimators, fixed hyperparameters, no tuning/CV/selection; validation split unused |
| Regression training | **Not found** | allowed-model set bytecode L244-265 | — |
| Model evaluation | **Implemented** (test split only) | `automl_tools.py:506-551` | Single split, no CI at training time |
| Model registry | **Partially implemented / Unknown** | callers; `artifacts/models/**/metadata.json`; `registry.py` evicted | Two registries; global manifest; DB side volatile by default |
| MLflow integration | **Implemented (local SQLite), inferred** | `automl_tools.py:553-577`; `artifacts/mlflow.db` 814 runs | Every run tagged "Champion (Production)", candidates included; registered models shared across tenants; wrapper source evicted |
| Drift monitoring | **Implemented, partially correct; manual only** | `monitoring_service.py:124-574`; math executed (Section 16) | KS α/weight mix-up; telecom fallback reference; label-space mismatch; no scheduling |
| Deterministic decision engine | **Implemented (rule tree)** | `adaptation_decision_service.py:119-554` | No utility/cost/history/RCA; hard-coded thresholds; a second, unconnected `AMDAEngine` with conflicting semantics |
| LLM explanation | **Implemented, optional, non-authoritative** | `automl_tools.py:608-693`; `explainer.py` bytecode | Not used for operational decisions; `/explain` is a template |
| REUSE action | **Partially implemented (no-op)** | `adaptation_execution_service.py:488-522` | No historical-model reuse |
| UPDATE action | **Not implemented** | `:553-608` (`NotImplementedError`) | Pipeline never produces incremental models |
| RETRAIN action | **Implemented, not verified end-to-end** | `:610-914` | Dataset choice arbitrary; dead "current batch" branch; synchronous |
| SKIP action | **Implemented (recording)** | `adaptation_decision_service.py:573-670`; execution `:524-551` | — |
| Candidate validation | **Verified implemented** (math directly executed) | `candidate_evaluation_policy.py`; Section 16 | Percentile (not stratified) bootstrap |
| Approval and promotion | **Implemented, backend-only** | `champion_lifecycle_service.py:89-606`; RPC migration | Not in UI; no separation of duties; cold start bypasses it |
| Audit trail | **Partially implemented** | `adaptation_audit_events`, `champion_promotions`, `policy_decisions` | Volatile in default mode; not append-only enforced; no training-time audit beyond `workflow_step_logs` |
| Persistence across restarts | **Partially implemented** | `client.py:18-271`, `repository.py:71-114` | DB state lost in default mode; Supabase mode has silent fallback and likely schema mismatch |

---

## 16. Tests and verification actually performed

**Run (read-only, from a scratchpad script that loads modules by file path; no project files were written):**

| Check | Result |
|---|---|
| `calculate_feature_drift`, N(0,1) vs N(0,1), n=500 | KS=0.056, p=0.4135, W1=0.0115, JS=0.0805, PSI=0.0271, $s_j$=0.050 |
| Same, vs N(1,1) | KS=0.412, p≈0, W1=0.1386, JS=0.4189, PSI=1.039, $s_j$=**0.332** ("moderate") |
| KS false-positive rate on 200 null pairs (n=300) | **α=0.40 → 46%**; α=0.05 → 6% |
| JS function returns a distance | 0.4189; squared = 0.1755 |
| `MultiMetricPolicyConfig().content_hash()` | `e1225fee0ebfff7b` |
| Candidate 90% vs incumbent 70% accuracy (n=100) | PASSED, ΔF1=0.20, CI [0.122, 0.280] |
| Identical candidate | REJECTED_UNCERTAINTY (CI [0, 0]) |
| n=10 holdout | INCONCLUSIVE_INSUFFICIENT_DATA |
| Repeat evaluation | identical CI (deterministic) |

**Read-only artifact inspection:** `artifacts/mlflow.db` (via `sqlite3 -readonly`; one earlier SELECT-only query ran without the flag), `registry_manifest.json`, one `metadata.json`, one `mlflow_local/*.json`, sample CSV headers.

**Not run:** the repository test suites (`tests/unit/*`, 18 integration modules). They cannot import because package `__init__.py` files are evicted, and they would write artifacts and uploads. Their names suggest coverage of security isolation, atomic swap, single-source approval and end-to-end acceptance, **all in `local_memory` mode only**.

---

## 17. Discrepancies: docs / UI / tests vs. active code

1. **Docs** (`docs/ARCHITECTURE.md:26-33,110`; `docs/research/ADAPTATION_POLICY.md`; the complete spec at `:269-295`) describe `AMDAEngine` with utilities, concept recurrence, staleness and cost as the authoritative engine. **The operational loop uses a different rule tree** without any of these.
2. **REUSE/SKIP semantics are inverted** between `AMDAEngine` (SKIP = keep incumbent) and the operational service (REUSE = keep incumbent, SKIP = fail closed).
3. **Threshold scales disagree:** `AMDAEngine` uses θ = 0.05/0.10, the monitoring service 0.25/0.60, and the `MonitoringTab` UI fallback 0.05/0.15.
4. The spec (`:186`) mentions "Cross-Validation". **None exists.** The audit doc (`docs/audit/REPOSITORY_AUDIT.md:192`) describes notebook XGBoost/GridSearch training; **the app has neither.**
5. The UI shows a "Monitoring" tab with drift charts, but they are **random browser-generated data**. Data Studio's file list and some Overview/Models items are mock text.
6. MLflow tags every model, candidates included, as "Champion (Production)". The DB says candidates are not champions.
7. `xai_explanations.is_llm_generated=True` is hard-coded even when the deterministic fallback wrote the text, and `shap_summary.top_features` holds metric names.
8. The AutoML project-status endpoint displays `macro_f1=0.8 / accuracy=0.85` when metrics are missing (bytecode L443-444).
9. The drift endpoint always returns `action: "MONITORED"` with the text "Model adaptation is inactive", while the UI then runs adaptation separately.
10. Execution docstring: "Full retraining for RETRAIN; incremental partial_fit check for UPDATE". In code, UPDATE never runs.
11. The module docstring says the bootstrap is "Paired stratified/empirical". It is plain empirical.
12. All integration tests use `local_memory`, so the documented Supabase/RLS architecture is untested in readable tests.

---

## 18. Known limitations and missing workflow links

- No scheduler or worker: monitoring and adaptation never run on their own.
- No regression, tuning, CV or model selection.
- The reference dataset is not pinned to the training data (fallback chain, telecom default).
- The retrain dataset is not the drifted batch plus history; it is an arbitrary single project file.
- The label encoder is not persisted, so monitoring metrics are wrong for string labels.
- UPDATE, historical REUSE, staleness, concept recurrence and RCA are not connected.
- Promotion and policy approval are missing from the UI.
- Cold-start champion promotion is ungated and non-atomic.
- Default persistence is volatile; Supabase mode can silently diverge.
- `drift_adaptation_pipeline.py` is dead code that fabricates evidence.

---

## 19. Recommended next steps (ranked)

1. **Persistence integrity (High).** Remove the silent Supabase→memory fallback: fail loudly, or make the mode explicit. Align the app's IDs and tables (`monitoring_runs.id`, `local_users`, user↔`auth.users`) with the migrations, and add one integration test that runs against a local Supabase.
2. **Monitoring correctness (High).**
   - Separate the KS significance level from the KS weight (`monitoring_service.py:330`).
   - Pin the reference to the exact training file and train split (store its path/hash in `reference_states`) and remove the `telecom_churn` fallback.
   - Persist the target `LabelEncoder` with the preprocessor and apply it to `y_true`.
3. **Security baseline (High).**
   - Fail startup when `AMDA_JWT_SECRET` is missing outside tests.
   - Hash and verify joblib artifacts before loading.
   - Fix the ownerless-project bypass.
   - Add auth to `/policy/evaluate`, and give `/automl/upload-dataset` the same size limit and SHA-256 as `/datasets/upload`.
4. **Single decision authority (High, research validity).** Either wire `AMDAEngine` into `/adaptation/decide` or retire it from docs and UI. Unify REUSE/SKIP semantics and thresholds, and load thresholds from `configs/policies/*.yaml`.
5. **Cold-start champion (Medium).** Route the first champion through `atomic_swap_champion` (or an atomic "initialise champion" RPC) and audit it.
6. **RETRAIN data policy (Medium).** Store the current batch path on the monitoring run, and define the training set (for example, reference ∪ recent labelled window).
7. **MLflow hygiene (Medium).** Tag candidates as candidates, and name registered models per project.
8. **UI honesty (Medium).** Replace the Monitoring tab's random data with `/monitoring/projects/{id}/runs`, remove mock lists and default metrics, and add promote / approve-policy screens, or document that they are API-only.
9. **Async execution (Low–Medium).** Move training and retraining to a background job with real cancellation.
10. **Restore the iCloud-evicted files and run the test suite.** Then re-audit the evicted modules (`registry.py`, `mlflow.py`, `routes/models.py`, `routes/orchestration.py`, the 2026-10-25/26 migrations).

---

## 20. Viva-ready explanation (concise)

> AMDA is a FastAPI/React platform for tabular classification. A user uploads a CSV and picks one of four scikit-learn classifiers. AMDA trains it with leakage-safe preprocessing, logs it to MLflow, and makes it the project's first champion. Monitoring is user-triggered. A new batch is compared with the reference data using KS, normalised Wasserstein, Jensen–Shannon distance and PSI. These are combined into a weighted severity score, alongside missingness shift and, when labels exist, relative performance degradation. A deterministic, fingerprinted rule engine turns that evidence into REUSE, UPDATE, RETRAIN or SKIP. It retrains only on supervised degradation of at least 10%, and fails closed on corrupt or inconsistent evidence. A retrain produces a candidate. Promotion requires the candidate to beat the incumbent on the same holdout under a multi-metric gate (macro-F1 margin, paired-bootstrap CI above zero, and accuracy/recall/precision guardrails), plus an approved policy version and an atomic compare-and-swap. The LLM only narrates. In the current build UPDATE and historical REUSE are not executed, and the utility-based Algorithm 1 is a separate research component that is not wired into the operational loop.

---

## Plain-English walkthrough for you

**What exactly happens when I use AMDA?**
1. You sign up, and the server makes you a workspace.
2. You upload a CSV (or pick a bundled sample) and choose a classifier.
3. The server cleans the data, splits it 70/10/20, fits scalers and encoders on the training part only, trains that one model, and scores it on the 20% test part.
4. It saves `model.joblib` and `preprocessor.joblib`, logs to MLflow, asks Groq for a summary if a key is set, and **immediately makes that model the champion**.
5. Later you give it another CSV and press "drift". It compares that batch with a reference file and stores a monitoring run.
6. The UI then asks the decision service what to do. Usually the answer is REUSE.
7. If the answer is RETRAIN and you approve it, the server trains a new candidate from scratch and runs a fair head-to-head statistical test against the champion.
8. If the candidate passes, it waits. Making it champion requires API calls the UI does not have.

**Which parts are genuinely automated?**
Inside one button press: the training pipeline, the drift calculations, the decision once monitoring has run, and candidate validation once RETRAIN starts. Nothing is scheduled. Every stage begins with a click or an API call, and approval is a click by you.

**What does the deterministic engine actually decide?**
A short if/else ladder over four numbers: missingness surge, whether labels exist, relative F1/accuracy drop, and average drift severity. Its practical behaviour:
- SKIP if the data looks corrupt;
- RETRAIN if labelled performance dropped by at least 10%;
- otherwise REUSE, meaning keep the current model.

It never weighs costs, history or root causes. The utility-based "Algorithm 1" you designed lives in `policy/engine.py`, but only the Policy "what-if" tab and the LangGraph demo use it.

**What role does the LLM play?**
It writes the paragraph you see after training, and the narrative in the orchestration demo. It cannot change any action. If Groq is unavailable, a template writes the text instead.

**How is a model trained, evaluated, stored and promoted?**
Training and evaluation are a single fixed sklearn fit, scored on a test split. Storage is joblib files on disk plus MLflow plus repository rows. Promotion happens in two different ways:
- **The first model** is made champion automatically.
- **Later models** can only become champion through `/adaptation/models/promote`, after a passing validation, an approved `multi_metric_v1` policy, and an atomic swap.

**What survives a restart?**
In the default mode (no Supabase variables), only files survive: uploaded CSVs, model and preprocessor artifacts, the registry manifest and MLflow's SQLite. Users, projects, champion flags, monitoring runs, decisions, approvals and audit events are lost. With Supabase configured, writes that succeed persist, but failed writes silently stay in memory and vanish.

**Biggest gaps between the intended research architecture and today's code:**
1. The operational policy is not the utility/cost/recurrence Algorithm 1.
2. UPDATE and historical REUSE do not execute.
3. Monitoring is manual, its KS flags use the wrong α, and its reference data can be wrong.
4. "AutoML" has no search or selection.
5. The first champion bypasses every gate.
6. Default persistence is volatile.
7. The promotion governance, the strongest part of the code, has no UI.
