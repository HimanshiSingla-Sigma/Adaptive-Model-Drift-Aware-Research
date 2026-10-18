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
