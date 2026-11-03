import {
  HealthStatus,
  PlatformInfo,
  ChampionModel,
  DriftReport,
  PolicyDecisionResult,
  WorkflowRunResult,
  BenchmarkRow,
  MLflowModelVersion,
} from '../types';

// Same-origin '/api/v1' in development (Vite proxies it to the backend). A separately hosted frontend (Vercel) sets
// VITE_API_BASE_URL at build time to the backend's public address, e.g. https://amda-api.onrender.com/api/v1
const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, '');
// Sign-in requests give up after this long instead of leaving the form spinning
const AUTH_TIMEOUT_MS = 45_000;

function getAuthHeader(): Record<string, string> {
  try {
    const saved = localStorage.getItem('amda_auth_session');
    if (saved) {
      const parsed = JSON.parse(saved);
      if (parsed && parsed.access_token) {
        return { Authorization: `Bearer ${parsed.access_token}` };
      }
    }
  } catch {
    // Ignore parse errors
  }
  return {};
}

async function fetchJson<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const authHeaders = getAuthHeader();
  const res = await fetch(`${BASE_URL}${endpoint}`, {
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders,
      ...options?.headers,
    },
    ...options,
  });

  if (!res.ok) {
    const errorText = await res.text();
    throw new Error(`API Error [${res.status}]: ${errorText}`);
  }

  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => fetchJson<HealthStatus>('/health'),
  getInfo: () => fetchJson<PlatformInfo>('/info'),
  getChampionModel: (projectId?: string, projectName?: string) => {
    const params = new URLSearchParams();
    if (projectId) params.append('project_id', projectId);
    if (projectName) params.append('project_name', projectName);
    const q = params.toString() ? `?${params.toString()}` : '';
    return fetchJson<ChampionModel>(`/models/champion${q}`);
  },
  getDatasetProfile: (id: string) => fetchJson<any>(`/datasets/${id}/profile`),
  listDatasets: (projectId: string) => fetchJson<any[]>(`/datasets?project_id=${encodeURIComponent(projectId)}`),
  getDataset: (id: string) => fetchJson<any>(`/datasets/${id}`),
  listProjects: () => fetchJson<any[]>('/projects'),
  createProject: (data: { name: string; description?: string }) =>
    fetchJson<any>('/projects', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  getProject: (projectId: string) => fetchJson<any>(`/projects/${projectId}`),
  getProjectReferenceState: (projectId: string) => fetchJson<any>(`/projects/${projectId}/reference-state`),

  calculateDrift: (data: {
    reference_data: number[][];
    current_data: number[][];
    feature_names?: string[];
  }) => fetchJson<DriftReport>('/monitoring/drift', {
    method: 'POST',
    body: JSON.stringify(data),
  }),

  evaluatePolicy: (evidence: {
    policy_variant: string;
    drift_severity: number;
    labels_available: boolean;
    performance_degradation: number;
    model_type: string;
  }) => fetchJson<PolicyDecisionResult>('/policy/evaluate', {
    method: 'POST',
    body: JSON.stringify(evidence),
  }),

  triggerWorkflowRun: (req: {
    project_id?: string;
    policy_variant?: string;
    window_start?: number;
    window_size?: number;
    delayed_labels?: boolean;
  }) => fetchJson<WorkflowRunResult>('/orchestration/run', {
    method: 'POST',
    body: JSON.stringify(req),
  }),

  getBenchmarkMatrix: () => fetchJson<BenchmarkRow[]>('/research/benchmark-matrix'),
  getResearchProtocol: () => fetchJson<any>('/research/protocol'),

  exportResearchTable: async (format: 'markdown' | 'latex' | 'csv' | 'json'): Promise<string> => {
    const res = await fetch(`${BASE_URL}/research/export?format=${format}`);
    return res.text();
  },

  // Auth APIs
  signUp: (data: { email: string; password: string; display_name?: string }) =>
    fetchJson<any>('/auth/signup', {
      method: 'POST',
      signal: AbortSignal.timeout(AUTH_TIMEOUT_MS),
      body: JSON.stringify(data),
    }),

  login: (data: { email: string; password: string }) =>
    fetchJson<any>('/auth/login', {
      method: 'POST',
      signal: AbortSignal.timeout(AUTH_TIMEOUT_MS),
      body: JSON.stringify(data),
    }),

  // Google sign-in: the backend publishes its (public) client ID and verifies Google's ID token
  getAuthProviders: () => fetchJson<{ google_client_id: string | null }>('/auth/providers'),

  googleSignIn: (credential: string) =>
    fetchJson<any>('/auth/google', {
      method: 'POST',
      signal: AbortSignal.timeout(AUTH_TIMEOUT_MS),
      body: JSON.stringify({ credential }),
    }),

  // AutoML Studio APIs
  getSampleDatasets: () =>
    fetchJson<any[]>('/automl/sample-datasets'),

  loadSampleDataset: (sample_id: string) =>
    fetchJson<any>(`/automl/load-sample?sample_id=${encodeURIComponent(sample_id)}`, {
      method: 'POST',
    }),

  uploadDataset: async (file: File, projectId?: string): Promise<any> => {
    const authHeaders = getAuthHeader();
    const formData = new FormData();
    formData.append('file', file);
    if (projectId) {
      formData.append('project_id', projectId);
    }
    const res = await fetch(`${BASE_URL}/automl/upload-dataset`, {
      method: 'POST',
      headers: {
        ...authHeaders,
      },
      body: formData,
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`Upload failed [${res.status}]: ${errText}`);
    }
    return res.json();
  },

  runAutoMLPipeline: (req: {
    dataset_id?: string;
    sample_id?: string;
    dataset_name?: string;
    target_column: string;
    model_type: string;
    test_size?: number;
    seed?: number;
    missing_strategy?: string;
    scaling?: string;
    tune_hyperparameters?: boolean;
    cv_folds?: number;
    user_id?: string;
    project_name?: string;
    project_id?: string;
  }) =>
    fetchJson<any>('/automl/run-pipeline', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  getProjectStatus: (projectName?: string, projectId?: string) => {
    const params = new URLSearchParams();
    if (projectName) params.append('project_name', projectName);
    if (projectId) params.append('project_id', projectId);
    const query = params.toString() ? `?${params.toString()}` : '';
    return fetchJson<any>(`/automl/project-status${query}`);
  },

  runDriftPipeline: (req: {
    project_id?: string;
    project_name?: string;
    dataset_id?: string;
    sample_id?: string;
    target_column?: string;
    has_labels?: boolean;
  }) =>
    fetchJson<any>('/automl/run-drift-pipeline', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  listModelVersions: (projectId: string) =>
    fetchJson<any[]>(`/models/versions?project_id=${encodeURIComponent(projectId)}`),

  getChampionHistory: (projectId: string) =>
    fetchJson<any[]>(`/adaptation/projects/${encodeURIComponent(projectId)}/champion/history`),

  getModelHistory: (modelName?: string, projectId?: string) => {
    const params = new URLSearchParams();
    if (modelName) params.append('model_name', modelName);
    if (projectId) params.append('project_id', projectId);
    const query = params.toString() ? `?${params.toString()}` : '';
    return fetchJson<MLflowModelVersion[]>(`/models/history${query}`);
  },

  getMonitoringStatus: (projectId: string) =>
    fetchJson<any>(`/monitoring/projects/${projectId}/status`),

  evaluateMonitoring: (req: {
    project_id: string;
    dataset_id?: string;
    sample_id?: string;
    alpha_ks?: number;
    beta_w1?: number;
    gamma_js?: number;
    theta_1?: number;
    theta_2?: number;
  }) =>
    fetchJson<any>('/monitoring/evaluate', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  getMonitoringRuns: (projectId: string) =>
    fetchJson<any[]>(`/monitoring/projects/${projectId}/runs`),

  getMonitoringRun: (runId: string) =>
    fetchJson<any>(`/monitoring/runs/${runId}`),

  evaluateAdaptationDecision: (req: {
    project_id: string;
    monitoring_run_id: string;
    policy_version?: string;
    unsupervised_drift_retrain?: boolean;
    min_retrain_samples?: number;
  }) =>
    fetchJson<any>('/adaptation/decide', {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  listAdaptationDecisions: (projectId: string) =>
    fetchJson<any[]>(`/adaptation/projects/${projectId}/decisions`),

  getAdaptationDecision: (decisionId: string) =>
    fetchJson<any>(`/adaptation/decisions/${decisionId}`),

  explainAdaptationDecision: (decisionId: string) =>
    fetchJson<any>(`/adaptation/decisions/${decisionId}/explain`, {
      method: 'POST',
    }),

  getExecutionPlan: (decisionId: string) =>
    fetchJson<any>(`/adaptation/decisions/${decisionId}/plan`),

  approveRecommendation: (decisionId: string, req: { expected_fingerprint: string; review_notes?: string }) =>
    fetchJson<any>(`/adaptation/decisions/${decisionId}/approve`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  rejectRecommendation: (decisionId: string, req: { rejection_reason: string; expected_fingerprint?: string }) =>
    fetchJson<any>(`/adaptation/decisions/${decisionId}/reject`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  startExecutionJob: (executionId: string) =>
    fetchJson<any>('/adaptation/executions/start', {
      method: 'POST',
      body: JSON.stringify({ execution_id: executionId }),
    }),

  getExecutionJob: (executionId: string) =>
    fetchJson<any>(`/adaptation/executions/${executionId}`),

  listProjectExecutions: (projectId: string) =>
    fetchJson<any[]>(`/adaptation/projects/${projectId}/executions`),

  cancelExecutionJob: (executionId: string) =>
    fetchJson<any>(`/adaptation/executions/${executionId}/cancel`, {
      method: 'POST',
    }),

  getApprovedEvaluationPolicies: (projectId: string) =>
    fetchJson<string[]>(`/adaptation/projects/${projectId}/policies/approved`),

  approveEvaluationPolicy: (projectId: string, policyVersion = 'multi_metric_v1') =>
    fetchJson<any>(`/adaptation/projects/${projectId}/policies/approve`, {
      method: 'POST',
      body: JSON.stringify({ policy_version: policyVersion }),
    }),

  promoteCandidate: (req: {
    project_id: string;
    candidate_model_version_id: string;
    expected_current_champion_version_id: string;
    expected_evidence_fingerprint: string;
    promotion_reason: string;
  }) =>
    fetchJson<any>('/adaptation/models/promote', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
};
