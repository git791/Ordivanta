import type {
  HealthResponse, ScenarioSummary, ScenarioResponse, ScenarioCreate,
  ValidationResponse, SolveRequest, SolveResponse, RunSummary,
  MetricsResponse, Employee, ProductionUnit, Shift,
  DatasetMetadata, InstanceSummary, LoadInstanceResponse,
} from './types';

const rawBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000';
export const BASE = rawBase.trim().replace(/\/+$/, '');
const TOKEN_STORAGE_KEY = 'ordivanta_token';

export interface TaskBenchmarkSummary {
  instance_id: string;
  name: string;
  filename: string;
  workers: number;
  tasks: number;
  compatibility_status: string;
  notes: string;
}

export interface LargeScaleJobResponse {
  job_id: string;
  status: string;
  progress: number;
  current_step: string;
  [key: string]: unknown;
}

export interface AuthUser {
  username: string;
  role: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

export function getAuthToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  if (typeof window === 'undefined') return;
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${BASE}${cleanPath}`;
  const token = getAuthToken();
  const authHeader: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};

  const res = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...authHeader,
      ...init?.headers,
    },
    ...init,
  });

  if (res.status === 401 && cleanPath !== '/api/auth/login') {
    setAuthToken(null);
    if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/login')) {
      window.location.assign('/login');
    }
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const body = await res.json();
  if (!res.ok) throw body;
  return body as T;
}

export const api = {
  health: () => apiFetch<HealthResponse>('/api/health'),

  login: async (username: string, password: string): Promise<LoginResponse> => {
    const res = await apiFetch<LoginResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setAuthToken(res.access_token);
    return res;
  },
  logout: () => {
    setAuthToken(null);
  },
  me: () => apiFetch<AuthUser>('/api/auth/me'),

  getScenarios: () => apiFetch<ScenarioSummary[]>('/api/scenarios'),
  getScenario: (id: string) => apiFetch<ScenarioResponse>(`/api/scenarios/${id}`),
  createScenario: (body: ScenarioCreate) =>
    apiFetch<ScenarioResponse>('/api/scenarios', { method: 'POST', body: JSON.stringify(body) }),
  validateScenario: (id: string) =>
    apiFetch<ValidationResponse>(`/api/scenarios/${id}/validate`, { method: 'POST' }),
  loadSample: () =>
    apiFetch<ScenarioResponse>('/api/scenarios/sample', { method: 'POST' }),
  importTemplateUrl: () => `${BASE}/api/scenarios/import/template`,
  importWorkbook: async (file: File, scenarioName?: string): Promise<ScenarioResponse> => {
    const form = new FormData();
    form.append('file', file);
    form.append('scenario_name', scenarioName || file.name.replace(/\.[^.]+$/, ''));
    const token = getAuthToken();
    const res = await fetch(`${BASE}/api/scenarios/import`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
    const body = await res.json();
    if (!res.ok) throw body;
    return body as ScenarioResponse;
  },
  deleteScenario: (id: string) =>
    apiFetch<void>(`/api/scenarios/${id}`, { method: 'DELETE' }),

  solve: (body: SolveRequest) =>
    apiFetch<SolveResponse>('/api/schedules/solve', { method: 'POST', body: JSON.stringify(body) }),
  getRuns: () => apiFetch<RunSummary[]>('/api/schedules'),
  getRun: (runId: string) => apiFetch<SolveResponse>(`/api/schedules/${runId}`),
  getMetrics: (runId: string) => apiFetch<MetricsResponse>(`/api/schedules/${runId}/metrics`),
  exportCsvUrl: (runId: string) => `${BASE}/api/schedules/${runId}/export`,

  getEmployees: () => apiFetch<Employee[]>('/api/employees'),
  getUnits: () => apiFetch<ProductionUnit[]>('/api/units'),
  getShifts: () => apiFetch<Shift[]>('/api/shifts'),

  getDatasets: () => apiFetch<DatasetMetadata[]>('/api/datasets'),
  getDataset: (datasetId: string) => apiFetch<DatasetMetadata>(`/api/datasets/${datasetId}`),
  getDatasetInstances: (datasetId: string) =>
    apiFetch<InstanceSummary[]>(`/api/datasets/${datasetId}/instances`),
  getInstanceDetails: (datasetId: string, instanceId: string) =>
    apiFetch<InstanceSummary>(`/api/datasets/${datasetId}/instances/${instanceId}`),
  loadDatasetInstance: (datasetId: string, instanceId: string) =>
    apiFetch<LoadInstanceResponse>(`/api/datasets/${datasetId}/load/${instanceId}`, { method: 'POST' }),

  getDatasetManifest: () => apiFetch<Record<string, unknown>>('/api/datasets/manifest'),
  getTaskBenchmarks: (datasetId?: string) =>
    apiFetch<Record<string, TaskBenchmarkSummary[]>>(`/api/tasks/benchmarks${datasetId ? `?dataset_id=${datasetId}` : ''}`),
  getTaskInstance: (datasetId: string, instanceId: string, maxTasks?: number) =>
    apiFetch<Record<string, unknown>>(`/api/tasks/instance/${datasetId}/${instanceId}${maxTasks ? `?max_tasks=${maxTasks}` : ''}`),
  solveTaskAllocation: (body: { dataset_id: string; instance_id: string; algorithm: string; max_tasks?: number; time_limit?: number }) =>
    apiFetch<Record<string, unknown>>('/api/tasks/solve', { method: 'POST', body: JSON.stringify(body) }),
  bridgeWorkflow: (body: { facility_id?: string; shift_name?: string; task_count?: number }) =>
    apiFetch<Record<string, unknown>>('/api/tasks/workflow/bridge', { method: 'POST', body: JSON.stringify(body) }),

  startLargeScaleBenchmark: (body: { workers: number; tasks: number; algorithm: string; time_limit: number; seed?: number }) =>
    apiFetch<LargeScaleJobResponse>('/api/tasks/large-scale/start', { method: 'POST', body: JSON.stringify(body) }),
  getLargeScaleJobStatus: (jobId: string) =>
    apiFetch<LargeScaleJobResponse>(`/api/tasks/large-scale/jobs/${jobId}`),
  cancelLargeScaleJob: (jobId: string) =>
    apiFetch<LargeScaleJobResponse>(`/api/tasks/large-scale/jobs/${jobId}/cancel`, { method: 'POST' }),
  exportLargeScaleJobUrl: (jobId: string, format: string = 'csv') =>
    `${BASE}/api/tasks/large-scale/jobs/${jobId}/export?format=${format}`,
};
