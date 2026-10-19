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

const BASE_URL = '/api/v1';

async function fetchJson<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${endpoint}`, {
    headers: {
      'Content-Type': 'application/json',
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
  getChampionModel: () => fetchJson<ChampionModel>('/models/champion'),
  getDatasetProfile: (id: string = 'elec2') => fetchJson<any>(`/datasets/${id}/profile`),
  listProjects: () => fetchJson<any[]>('/projects'),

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
      body: JSON.stringify(data),
    }),

  login: (data: { email: string; password: string }) =>
    fetchJson<any>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  // AutoML Studio APIs
  getSampleDatasets: () =>
    fetchJson<any[]>('/automl/sample-datasets'),

  loadSampleDataset: (sample_id: string) =>
    fetchJson<any>(`/automl/load-sample?sample_id=${encodeURIComponent(sample_id)}`, {
      method: 'POST',
    }),

  uploadDataset: async (file: File): Promise<any> => {
    const formData = new FormData();
    formData.append('file', file);
    const res = await fetch(`${BASE_URL}/automl/upload-dataset`, {
      method: 'POST',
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
    user_id?: string;
    project_name?: string;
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

  getModelHistory: (modelName?: string) => {
    const query = modelName ? `?model_name=${encodeURIComponent(modelName)}` : '';
    return fetchJson<MLflowModelVersion[]>(`/models/history${query}`);
  },
};
