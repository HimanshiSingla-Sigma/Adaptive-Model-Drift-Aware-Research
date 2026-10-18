import {
  HealthStatus,
  PlatformInfo,
  ChampionModel,
  DriftReport,
  PolicyDecisionResult,
  WorkflowRunResult,
  BenchmarkRow,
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
};
