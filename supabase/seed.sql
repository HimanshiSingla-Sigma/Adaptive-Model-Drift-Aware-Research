-- ==============================================================================
-- AMDA REPRODUCIBLE DATABASE SEED DATA
-- ==============================================================================

-- 1. Default Profile for Local / Development Admin
INSERT INTO public.profiles (id, display_name, email, created_at, updated_at)
VALUES (
    '00000000-0000-0000-0000-000000000001'::uuid,
    'AMDA Lead Researcher',
    'researcher@amda-platform.local',
    now(),
    now()
) ON CONFLICT (id) DO NOTHING;

-- 2. Default Workspace Project
INSERT INTO public.projects (id, owner_id, name, description, settings, created_at, updated_at)
VALUES (
    '10000000-0000-0000-0000-000000000001'::uuid,
    '00000000-0000-0000-0000-000000000001'::uuid,
    'AMDA Benchmark Research',
    'Autonomous MLOps drift-aware adaptation benchmark project',
    '{"default_dataset": "elec2", "authoritative_engine": "deterministic"}'::jsonb,
    now(),
    now()
) ON CONFLICT (id) DO NOTHING;

-- 3. Default ELEC2 Dataset Entry
INSERT INTO public.datasets (id, project_id, name, description, source_type, created_by, created_at)
VALUES (
    '20000000-0000-0000-0000-000000000001'::uuid,
    '10000000-0000-0000-0000-000000000001'::uuid,
    'ELEC2 Electricity Market',
    'Australian New South Wales electricity market benchmark dataset',
    'csv',
    '00000000-0000-0000-0000-000000000001'::uuid,
    now()
) ON CONFLICT (id) DO NOTHING;

-- 4. Initial Dataset Version for ELEC2
INSERT INTO public.dataset_versions (
    id, dataset_id, version_number, storage_path, schema_json,
    target_column, task_type, row_count, column_count, content_hash,
    validation_status, created_by, created_at
) VALUES (
    '21000000-0000-0000-0000-000000000001'::uuid,
    '20000000-0000-0000-0000-000000000001'::uuid,
    1,
    'amda_notebook.ipynb/electricity-normalized.csv',
    '{"target": "class", "raw_features": ["date", "day", "period", "nswprice", "nswdemand", "vicprice", "vicdemand", "transfer"]}'::jsonb,
    'class',
    'binary_classification',
    45312,
    9,
    'hash_elec2_initial_v1',
    'valid',
    '00000000-0000-0000-0000-000000000001'::uuid,
    now()
) ON CONFLICT (id) DO NOTHING;

-- 5. Seed Frozen Policy Version A0 (Full AMDA)
INSERT INTO public.policy_versions (
    id, project_id, name, variant, version, configuration,
    configuration_hash, is_active, created_by, created_at
) VALUES (
    '30000000-0000-0000-0000-000000000001'::uuid,
    '10000000-0000-0000-0000-000000000001'::uuid,
    'AMDA_FULL',
    'A0',
    '1.0.0',
    '{
        "weights": {"alpha_ks": 0.4, "beta_w": 0.3, "gamma_js": 0.3},
        "thresholds": {"theta_1": 0.05, "theta_2": 0.10, "tau_perf_moderate": 0.05, "tau_perf_severe": 0.10},
        "costs": {"c_retrain": 1.0, "c_update": 0.3, "c_reuse": 0.1, "c_skip": 0.0, "lambda": 0.5}
    }'::jsonb,
    'hash_policy_a0_v1',
    true,
    '00000000-0000-0000-0000-000000000001'::uuid,
    now()
) ON CONFLICT (id) DO NOTHING;

-- 6. Initial Benchmark Active Model Version (ELEC2 Champion Random Forest)
INSERT INTO public.model_versions (
    id, project_id, dataset_version_id, model_name, version_number,
    model_type, task_type, artifact_uri, preprocessing_uri, metrics,
    feature_schema, status, created_at
) VALUES (
    '40000000-0000-0000-0000-000000000001'::uuid,
    '10000000-0000-0000-0000-000000000001'::uuid,
    '21000000-0000-0000-0000-000000000001'::uuid,
    'RandomForest_ELEC2_Champion',
    1,
    'RandomForestClassifier',
    'binary_classification',
    'amda_notebook.ipynb/elec2_artifacts/elec2_final_pipeline.joblib',
    'amda_notebook.ipynb/elec2_artifacts/elec2_final_pipeline.joblib',
    '{"accuracy": 0.8154, "precision": 0.7932, "recall": 0.7646, "f1": 0.7786, "roc_auc": 0.8973}'::jsonb,
    '{"pca_components": 9, "selected_features_count": 14}'::jsonb,
    'active',
    now()
) ON CONFLICT (id) DO NOTHING;
