import {
  ConnectionData,
  DiscoveryRunData,
  RegistrySummary,
  EngineOutputFile,
  TestFileInfo,
  RemapSummary,
  ScriptsResult,
  SpecResult,
  RunData,
  RunSummaryData,
  TraceabilityData,
  ConflictData,
  ConflictDecision,
  ConflictsData,
  CoverageMatrixData,
  GenerateResult,
  HealthData,
  ProjectData,
  FeatureData,
  UploadedDocumentData,
  TestCaseData,
  PipelineRunData,
  PipelineOptionsData,
  PipelineAgentData
} from './types';

export class ApiError extends Error {
  public readonly code?: string;
  public readonly details?: unknown;

  constructor(message: string, code?: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.details = details;
  }
}

async function request<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const res = await fetch(endpoint, options);
  let json: { success?: boolean; data?: T; error?: { message?: string; code?: string; details?: unknown }; message?: string };
  try {
    json = await res.json();
  } catch {
    throw new ApiError(`HTTP ${res.status}: Failed to parse server response`);
  }

  if (!res.ok || json.success === false) {
    const errorMsg = json.error?.message || json.message || `Request failed with status ${res.status}`;
    throw new ApiError(errorMsg, json.error?.code, json.error?.details);
  }

  return json.data as T;
}

export interface ArtifactInput {
  /** BRD (default) or a user manual; a manual is cleaned of boilerplate and prompted differently */
  sourceType?: 'BRD' | 'USER_MANUAL';
  dbSchemaFile?: File;
  dbSchemaText?: string;
  screenFiles?: File[];
  screenNotes?: string;
  useCasesText?: string;
  testDataRequirementsText?: string;
}

export interface TestCaseQuery {
  projectId?: string;
  featureId?: string;
  documentId?: string;
  status?: string;
  priority?: string;
  search?: string;
  page?: number;
  limit?: number;
  sortBy?: string;
  sortOrder?: 'asc' | 'desc';
}

const jsonInit = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body)
});

export const api = {
  // Health
  getHealth: async (): Promise<HealthData> => {
    // The health endpoint returns a bare object (no {success,data} envelope) and uses 503 when the DB is down.
    const res = await fetch('/api/health');
    const json = (await res.json()) as HealthData;
    if (!json || typeof json !== 'object' || !('status' in json)) throw new ApiError('Invalid health response');
    return json;
  },

  // Projects
  getProjects: () => request<ProjectData[]>('/api/projects'),
  createProject: (name: string, description?: string) =>
    request<ProjectData>('/api/projects', jsonInit('POST', { name, description })),
  deleteFeature: (id: string) => request<{ id: string; deletedTestCases: number }>(`/api/features/${id}`, { method: 'DELETE' }),
  deleteProject: (id: string) => request<{ id: string }>(`/api/projects/${id}`, { method: 'DELETE' }),

  // Features (Project > Feature > BRD versions)
  getFeatures: (projectId: string) => request<FeatureData[]>(`/api/projects/${projectId}/features`),


  // BRD versions (documents). Every upload creates the next version of the feature.
  uploadVersion: (
    target: { projectId: string; featureId?: string; featureName?: string },
    files: File | { brd?: File; manual?: File },
    options: ArtifactInput & { changeNote?: string } = {}
  ) => {
    // a BRD and/or a user manual (at least one). A plain File is the older single-document call (see sourceType).
    const named = files instanceof File ? undefined : files;
    const file = files instanceof File ? files : (files.brd ?? files.manual);
    if (!file) throw new Error('Choose a BRD, a user manual, or both.');
    const formData = new FormData();
    if (named) {
      if (named.brd) formData.append('brdFile', named.brd);
      if (named.manual) formData.append('manualFile', named.manual);
    } else {
      formData.append('file', file);
    }
    formData.append('projectId', target.projectId);
    if (target.featureId) formData.append('featureId', target.featureId);
    else if (target.featureName) formData.append('featureName', target.featureName);
    formData.append('title', file.name.replace(/\.[^/.]+$/, ''));
    if (options.changeNote) formData.append('changeNote', options.changeNote);
    if (options.sourceType) formData.append('sourceType', options.sourceType);
    if (options.dbSchemaFile) formData.append('dbSchemaFile', options.dbSchemaFile);
    if (options.dbSchemaText) formData.append('dbSchemaText', options.dbSchemaText);
    options.screenFiles?.forEach((sf) => formData.append('screenFiles', sf));
    if (options.screenNotes) formData.append('screenNotes', options.screenNotes);
    if (options.useCasesText) formData.append('useCasesText', options.useCasesText);
    if (options.testDataRequirementsText) formData.append('testDataRequirementsText', options.testDataRequirementsText);

    return request<{
      document: UploadedDocumentData;
      extraction: { duplicateOfVersion: number | null; wordCount: number; pageCount: number };
    }>('/api/documents/upload', { method: 'POST', body: formData });
  },

  // Backend resolves BRD + stored DB schema + stored screenshots, picks the prompt mode itself.
  // mode 'auto' compares with the previous BRD version and only writes what changed; 'full' regenerates everything.
  generateTestCases: (documentId: string, mode: 'auto' | 'full' = 'auto') =>
    request<GenerateResult>(`/api/documents/${documentId}/generate`, jsonInit('POST', { mode })),

  // Automation: locator registry, application connection, Playwright scripts
  getRegistry: (projectId: string, featureId: string) =>
    request<RegistrySummary | null>(`/api/projects/${projectId}/automation/registry?featureId=${featureId}`),
  deleteDiscoveredScreen: (projectId: string, featureId: string, path: string) =>
    request<RegistrySummary | null>(`/api/projects/${projectId}/automation/registry/screens?featureId=${featureId}&path=${encodeURIComponent(path)}`, { method: 'DELETE' }),
  /** Files the user provides for tests that attach a file (kept per project). */
  listTestFiles: (projectId: string) => request<TestFileInfo[]>(`/api/projects/${projectId}/automation/test-files`),
  addTestFile: (projectId: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<TestFileInfo>(`/api/projects/${projectId}/automation/test-files`, { method: 'POST', body: form });
  },
  deleteTestFile: (projectId: string, name: string) =>
    request<{ deleted: string }>(`/api/projects/${projectId}/automation/test-files?name=${encodeURIComponent(name)}`, { method: 'DELETE' }),
  /** The engine's own exported page files (list), or one of them exactly as written. */
  listEngineOutput: (projectId: string, featureId: string) =>
    request<EngineOutputFile[]>(`/api/projects/${projectId}/automation/discovery-output?featureId=${featureId}`),
  getEngineOutput: (projectId: string, featureId: string, file: string) =>
    request<unknown>(`/api/projects/${projectId}/automation/discovery-output?featureId=${featureId}&file=${encodeURIComponent(file)}`),
  /** Start discovery in the background: the whole application, or one screen by path. Poll getDiscovery. */
  startDiscovery: (projectId: string, featureId: string, screen?: { screenPath: string; screenName?: string }) =>
    request<DiscoveryRunData>(`/api/projects/${projectId}/automation/discover?featureId=${featureId}`, jsonInit('POST', screen ?? {})),
  getDiscovery: (projectId: string, featureId: string) =>
    request<DiscoveryRunData | null>(`/api/projects/${projectId}/automation/discover?featureId=${featureId}`),
  listDiscoveries: (projectId: string, featureId: string) =>
    request<DiscoveryRunData[]>(`/api/projects/${projectId}/automation/discover/runs?featureId=${featureId}`),
  getConnection: (projectId: string, featureId: string) =>
    request<ConnectionData>(`/api/projects/${projectId}/automation/connection?featureId=${featureId}`),
  saveConnection: (projectId: string, featureId: string, data: ConnectionData) =>
    request<ConnectionData>(`/api/projects/${projectId}/automation/connection?featureId=${featureId}`, jsonInit('PUT', data)),
  remapSteps: (projectId: string, featureId: string) =>
    request<RemapSummary>(`/api/projects/${projectId}/automation/remap?featureId=${featureId}`, jsonInit('POST', {})),
  getTraceability: (projectId: string, featureId?: string) =>
    request<TraceabilityData>(`/api/test-cases/traceability?projectId=${projectId}${featureId ? `&featureId=${featureId}` : ''}`),
  /** Conflicts between inputs (BRD vs screenshot, ...) with the linked test cases, and the person's decision on each. */
  getConflicts: (projectId: string, scope: { featureId?: string; documentId?: string } = {}) =>
    request<ConflictsData>(`/api/test-cases/conflicts?projectId=${projectId}${scope.featureId ? `&featureId=${scope.featureId}` : ''}${scope.documentId ? `&documentId=${scope.documentId}` : ''}`),
  /** DOCUMENT keeps the BRD / manual version, OTHER keeps the screenshot (or DB schema / use case) version, REOPEN undoes the decision. */
  resolveConflict: (documentId: string, conflictId: string, decision: ConflictDecision) =>
    request<ConflictData>('/api/test-cases/conflicts/resolve', jsonInit('POST', { documentId, conflictId, decision })),
  /** What was uploaded against the test cases written from it (one BRD version). */
  getCoverageMatrix: (projectId: string, scope: { featureId?: string; documentId?: string } = {}) =>
    request<CoverageMatrixData>(`/api/test-cases/coverage-matrix?projectId=${projectId}${scope.featureId ? `&featureId=${scope.featureId}` : ''}${scope.documentId ? `&documentId=${scope.documentId}` : ''}`),
  /** The four step 4 outputs as one Excel workbook. */
  downloadStep4Package: async (projectId: string, featureId?: string): Promise<Blob> => {
    const res = await fetch(`/api/test-cases/export/step4?projectId=${projectId}${featureId ? `&featureId=${featureId}` : ''}`);
    if (!res.ok) {
      let message = `HTTP ${res.status}`;
      try {
        message = (await res.json())?.error?.message ?? message;
      } catch {
        /* keep the status */
      }
      throw new ApiError(message);
    }
    return res.blob();
  },
  generateScripts: (projectId: string, options: { featureId?: string; onlyApproved?: boolean }) =>
    request<ScriptsResult>(`/api/projects/${projectId}/automation/scripts`, jsonInit('POST', options)),
  // Step 5: one Playwright project (config, login setup, unified spec) from the approved test cases
  buildSpec: (projectId: string, options: { featureId?: string; quick?: boolean }) =>
    request<SpecResult>(`/api/projects/${projectId}/automation/spec`, jsonInit('POST', options)),

  // Before a run: how many approved cases can run, and why not for the rest
  getReadiness: (projectId: string, featureId?: string) =>
    request<{ total: number; ready: number; needAttention: number; cases: { stableCode: string; title: string; ready: boolean; reasons: string[] }[] }>(
      `/api/projects/${projectId}/automation/readiness${featureId ? `?featureId=${encodeURIComponent(featureId)}` : ''}`),

  // What each stage produced, as plain text to read or paste
  getPipelineOutput: (projectId: string, featureId?: string) =>
    request<{ featureName: string; counts: Record<string, number>; locators: string; testCases: string; scripts: string }>(
      `/api/projects/${projectId}/automation/pipeline-output${featureId ? `?featureId=${encodeURIComponent(featureId)}` : ''}`),

  // Step 6: run the Playwright project, keep the results
  startRun: (projectId: string, featureId?: string) =>
    request<RunData>(`/api/projects/${projectId}/automation/runs`, jsonInit('POST', { featureId })),
  listRuns: (projectId: string, featureId?: string) =>
    request<{ running: boolean; runs: RunSummaryData[] }>(`/api/projects/${projectId}/automation/runs${featureId ? `?featureId=${featureId}` : ''}`),
  getRun: (projectId: string, runId: string) => request<RunData>(`/api/projects/${projectId}/automation/runs/${runId}`),
  cancelRun: (projectId: string, runId: string) =>
    request<{ cancelled: boolean }>(`/api/projects/${projectId}/automation/runs/${runId}/cancel`, jsonInit('POST', {})),
  runReportUrl: (projectId: string, runId: string) => `/api/projects/${projectId}/automation/runs/${runId}/report`,
  runFileUrl: (projectId: string, runId: string, file: string) =>
    `/api/projects/${projectId}/automation/runs/${runId}/artifact?file=${encodeURIComponent(file)}`,

  // Test cases
  getTestCases: (params: TestCaseQuery) => {
    const query = new URLSearchParams();
    (Object.entries(params) as Array<[string, string | number | undefined]>).forEach(([k, v]) => {
      if (v === undefined || v === '' || v === 'ALL') return;
      query.set(k, String(v));
    });
    return request<{
      testCases: TestCaseData[];
      statusCounts: Record<string, number>;
      pagination: { page: number; limit: number; total: number; totalPages: number };
    }>(`/api/test-cases?${query.toString()}`);
  },

  getTestCase: (id: string) => request<TestCaseData>(`/api/test-cases/${id}`),

  updateStatus: (id: string, status: string, changeSummary?: string, reviewer?: string) =>
    request<TestCaseData>(`/api/test-cases/${id}/status`, jsonInit('PATCH', { status, changeSummary, reviewer })),

  updateTestCase: (id: string, payload: Partial<TestCaseData> & { changeSummary?: string }) =>
    request<TestCaseData>(`/api/test-cases/${id}`, jsonInit('PUT', payload)),

  bulkApprove: (scope: { projectId: string; featureId?: string; documentId?: string }) =>
    request<{ approved: number }>('/api/test-cases/bulk-approve', jsonInit('POST', scope)),

  regenerateTestCase: (id: string) =>
    request<{
      preservedApprovedVersion?: number;
      candidateDraftVersion?: number;
      candidate?: unknown;
    }>(`/api/test-cases/${id}/regenerate`, { method: 'POST' }),

  exportContract: (projectId: string, scope: { featureId?: string; documentId?: string } = {}) => {
    const query = new URLSearchParams({ projectId });
    if (scope.featureId) query.set('featureId', scope.featureId);
    if (scope.documentId) query.set('documentId', scope.documentId);
    return request<Record<string, unknown>>(`/api/test-cases/export/contract?${query.toString()}`);
  },

  // Orchestrator: the whole pipeline for one feature (locators -> test cases -> approval -> scripts -> run)
  startPipeline: (projectId: string, body: { documentId: string; featureId?: string; options?: Partial<PipelineOptionsData> }) =>
    request<PipelineRunData>(`/api/projects/${projectId}/pipeline/runs`, jsonInit('POST', body)),
  listPipelineRuns: (projectId: string, featureId?: string) =>
    request<PipelineRunData[]>(`/api/projects/${projectId}/pipeline/runs${featureId ? `?featureId=${featureId}` : ''}`),
  getPipelineRun: (projectId: string, runId: string) => request<PipelineRunData>(`/api/projects/${projectId}/pipeline/runs/${runId}`),
  resumePipelineRun: (projectId: string, runId: string, options?: Partial<PipelineOptionsData>) =>
    request<PipelineRunData>(`/api/projects/${projectId}/pipeline/runs/${runId}/resume`, jsonInit('POST', { options })),
  approvePipelineRun: (projectId: string, runId: string) =>
    request<PipelineRunData>(`/api/projects/${projectId}/pipeline/runs/${runId}/approve`, jsonInit('POST', {})),
  cancelPipelineRun: (projectId: string, runId: string) =>
    request<PipelineRunData>(`/api/projects/${projectId}/pipeline/runs/${runId}/cancel`, jsonInit('POST', {})),
  getPipelineAgents: () => request<PipelineAgentData[]>('/api/pipeline/agents')
};
