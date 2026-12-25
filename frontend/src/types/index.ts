export interface HealthStatus {
  status: string;
  timestamp: string;
  platform: string;
  version: string;
  persistence: {
    mode: string;
    supabase_connected: boolean;
  };
  integrations: {
    groq_configured: boolean;
    llm_mode: string;
    mlflow: string;
    dvc: string;
  };
}

export interface PlatformInfo {
  platform: string;
  version: string;
  protocol: {
    name: string;
    version: string;
    seeds: number[];
    frozen: boolean;
  };
  drift_weights: {
    alpha_ks: number;
    beta_w: number;
    gamma_js: number;
  };
  thresholds: {
    theta_1: number;
    theta_2: number;
  };
}

export interface ChampionModel {
  model_id: string;
  model_name: string;
  version_number: number;
  model_type: string;
  task_type: string;
  metrics: {
    primary_metric: string;
    primary_metric_value: number;
    metrics: {
      accuracy: number;
      precision: number;
      recall: number;
      f1: number;
      macro_f1: number;
      weighted_f1: number;
      roc_auc: number;
      log_loss: number;
    };
    confusion_matrix: number[][];
  };
  feature_schema: {
    input_features: string[];
    selected_features: string[];
    pca_components: number;
  };
  status: string;
}

export interface DriftReport {
  aggregate_severity: number;
  severity_category: string;
  top_drifting_features: Array<{ feature: string; severity: number }>;
  feature_metrics: Record<string, {
    feature_name: string;
    ks_statistic: number;
    ks_p_value: number;
    wasserstein_distance: number;
    jensen_shannon_divergence: number;
    population_stability_index: number;
    is_ks_drift: boolean;
    is_psi_drift: boolean;
  }>;
}

export interface PolicyDecisionResult {
  selected_action: string;
  policy_variant: string;
  decision_reason: string;
  utility_scores: Record<string, number>;
  feasible_actions: string[];
  rejected_reasons: Record<string, string>;
  evidence_snapshot: Record<string, any>;
  reason_codes?: string[];
  evidence_label?: string;
  confidence?: number | null;
  benefit_lower_bounds?: Record<string, number>;
  not_modelled?: string[];
}

export interface WorkflowRunResult {
  run_id: string;
  completed: boolean;
  data_quality_valid: boolean;
  aggregate_severity: number;
  severity_category: string;
  labels_available: boolean;
  performance_degradation: number;
  selected_action: string;
  decision_reason: string;
  candidate_accepted: boolean;
  candidate_validation?: {
    passed: boolean;
    gain: number;
    candidate_score: number;
    baseline_score: number;
    required_margin: number;
  };
  xai_summary?: {
    shap?: {
      explainer_type: string;
      mean_abs_shap: Record<string, number>;
      top_features_by_shap: Array<{ feature: string; mean_abs_shap: number; rank: number }>;
    };
    permutation_importance?: {
      top_features: Array<{ feature: string; importance_mean: number; importance_std: number; rank: number }>;
    };
    error_analysis?: {
      total_samples: number;
      total_errors: number;
      error_rate: number;
      confusion_breakdown: Record<string, number>;
      top_error_slices: Array<{ feature: string; slice_range: number[]; slice_error_rate: number; error_ratio_to_global: number }>;
    };
  };
  explanation?: {
    summary_markdown: string;
    model_name: string;
    is_llm_generated: boolean;
  };
  audit_trace: Array<{ step: string; status?: string; action?: string; detail?: any }>;
}

export interface BenchmarkRow {
  dataset: string;
  policy_variant: string;
  mean_macro_f1: number;
  std_macro_f1: number;
  mean_accuracy: number;
  adaptation_rate: number;
  compute_cost_index: number;
}

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
}

export interface AuthSession {
  user: AuthUser;
  access_token: string;
  project: {
    id: string;
    name: string;
  };
  persistence_mode: string;
}

export interface ColumnSummary {
  name: string;
  dtype: string;
  missing_count: number;
  unique_count: number;
  sample_values: any[];
}

export interface DatasetPreview {
  dataset_id: string;
  dataset_name: string;
  row_count: number;
  column_count: number;
  columns: ColumnSummary[];
  preview_rows: Record<string, any>[];
  recommended_target: string;
  source_type: 'upload' | 'sample';
}

export interface SampleDatasetCatalogItem {
  id: string;
  name: string;
  description: string;
  target_column: string;
  task_type: string;
  recommended_model: string;
  row_count: number;
  feature_count: number;
  tags: string[];
  batch_type?: 'baseline' | 'drifted';
  drifted_pair_id?: string;
  baseline_pair_id?: string;
}

export interface ToolExecutionLog {
  step_index: number;
  agent_name: string;
  tool_name: string;
  status: string;
  duration_ms: number;
  summary: string;
  details: Record<string, any>;
}

export interface AutoMLPipelineResult {
  status: string;
  /** Registration outcome (decision U10): CHAMPION_BOOTSTRAPPED | BOOTSTRAP_REJECTED | CANDIDATE_* */
  champion_status?: string;
  bootstrap_gate?: any;
  candidate_evaluation?: any;
  /** Cross-validated grid search on the training split; `tuned: false` carries the reason it was skipped */
  hyperparameter_tuning?: {
    tuned: boolean;
    reason?: string;
    cv_folds?: number;
    candidates_evaluated?: number;
    best_params?: Record<string, unknown>;
    best_cv_macro_f1_mean?: number;
    best_cv_macro_f1_std?: number;
    default_cv_macro_f1_mean?: number | null;
  };
  dataset_name: string;
  target_column: string;
  model_type: string;
  metrics: {
    accuracy: number;
    macro_f1: number;
    weighted_f1: number;
    precision: number;
    recall: number;
    roc_auc: number;
    train_time_sec: number;
    test_samples: number;
  };
  feature_importances: Record<string, number>;
  confusion_matrix: {
    labels: string[];
    matrix: number[][];
  };
  executive_summary_markdown: string;
  is_llm_generated: boolean;
  groq_model: string;
  persisted_ids: Record<string, string>;
  tool_execution_logs: ToolExecutionLog[];
}

export interface MLflowModelVersion {
  run_id: string;
  model_name: string;
  version?: number;
  stage: string;
  is_champion: boolean;
  metrics: {
    macro_f1?: number;
    accuracy?: number;
    precision?: number;
    recall?: number;
    weighted_f1?: number;
    roc_auc?: number;
    log_loss?: number;
    [key: string]: number | undefined;
  };
  params?: Record<string, any>;
  created_at: string;
  artifact_uri?: string;
  status?: string;
  tags?: Record<string, any>;
}
