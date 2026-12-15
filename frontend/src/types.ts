export interface HealthData {
  status: string;
  timestamp: string;
  uptimeSeconds: number;
  service: string;
  environment: string;
  database: string;
  version: string;
}

export interface StatusCounts {
  DRAFT: number;
  REVIEWED: number;
  APPROVED: number;
  DEPRECATED: number;
  ARCHIVED?: number;
}

export interface ProjectData {
  id: string;
  name: string;
  description?: string | null;
  createdAt: string;
  updatedAt: string;
  _count?: {
    documents: number;
    testCases: number;
    features: number;
  };
}

export interface ChangeSummary {
  mode: 'full' | 'incremental';
  comparedWithVersion?: number;
  reason?: string;
  diff?: { addedCount: number; removedCount: number; unchangedCount: number; added: string[]; removed: string[] };
  newCases: { count: number; codes: string[] };
  retired: Array<{ stableCode: string; reason: string }>;
  review: Array<{ stableCode: string; reason: string }>;
  unchangedCases: number;
  generatedAt: string;
}

export interface GenerateResult {
  requirementsCreated: number;
  testCasesGenerated: number;
  mode?: 'full' | 'incremental';
  summary?: ChangeSummary;
}

export interface FeatureVersion {
  id: string;
  versionNumber: number;
  title: string;
  filename?: string | null;
  changeNote?: string | null;
  processingStatus?: string;
  createdAt: string;
  changeSummary?: ChangeSummary | null;
  _count?: { requirements: number };
}

export interface FeatureData {
  id: string;
  projectId: string;
  name: string;
  description?: string | null;
  createdAt: string;
  updatedAt: string;
  _count?: { documents: number; testCases: number };
  latestVersion?: FeatureVersion | null;
  versions?: FeatureVersion[];
  statusCounts?: StatusCounts;
}

export interface AnalysisJobData {
  id: string;
  projectId: string;
  documentId: string;
  jobType: string;
  status: string;
  startedAt?: string | null;
  completedAt?: string | null;
  modelUsed?: string | null;
  metrics?: {
    totalRequirements?: number;
    totalTestCases?: number;
    coveragePercentage?: number;
    durationMs?: number;
  } | null;
  createdAt: string;
}

export interface ExtractedPage {
  pageNumber: number;
  text: string;
}

export interface ExtractedSection {
  title?: string;
  text: string;
}

export interface UploadedDocumentData {
  id: string;
  projectId: string;
  featureId?: string | null;
  versionNumber: number;
  changeNote?: string | null;
  title: string;
  filename?: string | null;
  mimeType?: string | null;
  fileSizeBytes?: number | null;
  checksum?: string | null;
  rawContent?: string;
  version: string;
  processingStatus: 'PENDING' | 'PROCESSING' | 'COMPLETED' | 'FAILED';
  errorInformation?: Record<string, unknown> | null;
  metadata?: {
    pageCount?: number;
    wordCount?: number;
    characterCount?: number;
    sectionsCount?: number;
    storageKey?: string;
    extractedPages?: Array<{ pageNumber: number; characterCount: number }>;
    dbSchema?: string | null;
    dbSchemaFilename?: string | null;
    screenDesigns?: Array<{
      filename?: string;
      description?: string;
      mimeType?: string;
      fileSizeBytes?: number;
      hasImage?: boolean;
    }> | null;
  } | null;
  createdAt: string;
  updatedAt: string;
  _count?: {
    requirements: number;
  };
  requirements?: RequirementData[];
}

export interface RequirementData {
  id: string;
  documentId: string;
  requirementCode: string;
  category: string;
  summary: string;
  description?: string | null;
  acceptanceCriteria: string[];
  priority: string;
  sourceSection?: string | null;
  sourcePage?: number | null;
  sourceParagraph?: string | null;
  isAmbiguous: boolean;
  ambiguityNotes?: string | null;
  assumptions: string[];
  createdAt: string;
  updatedAt: string;
  testCaseMappings?: Array<{
    testCase: {
      id: string;
      stableCode: string;
      title: string;
      status: string;
    };
  }>;
}

export interface TestStepData {
  id?: string;
  stepNumber: number;
  action: string;
  description?: string | null;
  locator?: {
    strategy: string;
    value: string;
    description?: string;
    alternatives?: Array<{ strategy: string; value: string }>;
  } | null;
  requiresDiscovery: boolean;
  inputData?: unknown;
  expectedResult: string;
  timeoutMs: number;
}

export interface TestDataItem {
  id?: string;
  key: string;
  value: string;
  dataType: string;
  description?: string | null;
  isMasked: boolean;
}

export interface TestCaseVersionData {
  id: string;
  testCaseId: string;
  versionNumber: number;
  title: string;
  description?: string | null;
  priority: string;
  type: string;
  status: string;
  automationReadiness: string;
  snapshot: Record<string, unknown>;
  changeSummary?: string | null;
  isApproved: boolean;
  approvedAt?: string | null;
  approvedBy?: string | null;
  aiGenerated: boolean;
  createdAt: string;
}

export type InputSource = 'BRD' | 'User manual' | 'Screenshot' | 'DB schema' | 'Use case';

export interface TestCaseData {
  id: string;
  stableCode: string;
  projectId: string;
  featureId?: string | null;
  title: string;
  description?: string | null;
  type: string;
  priority: string;
  preConditions: string[];
  postConditions: string[];
  assumptions: string[];
  expectedResult?: string | null;
  actualResult?: string | null;
  statusReasoning?: string | null;
  automationReadiness: string;
  status: 'DRAFT' | 'REVIEWED' | 'APPROVED' | 'DEPRECATED' | 'ARCHIVED';
  tags: string[];
  /** Which uploaded inputs the case comes from: one or more of BRD, User manual, Screenshot, DB schema, Use case. */
  sources?: InputSource[];
  /** Conflicts (two inputs disagree) this case is one version of. */
  conflictIds?: string[];
  currentVersion: number;
  introducedInVersion?: number | null;
  fingerprint?: string | null;
  createdAt: string;
  updatedAt: string;
  steps: TestStepData[];
  testData?: TestDataItem[];
  versions?: TestCaseVersionData[];
  requirementMappings?: Array<{
    requirement: {
      id: string;
      requirementCode: string;
      summary: string;
      priority: string;
      category: string;
      sourceSection?: string | null;
      sourcePage?: number | null;
      acceptanceCriteria?: string[];
    };
  }>;
  executionPrerequisites?: {
    requiresDiscovery: boolean;
    requiresEnvironmentSetup: boolean;
    requiresCredentials: boolean;
    requiresExternalServices: boolean;
    requiresHumanReview: boolean;
    setupInstructions?: string | null;
  };
}

// ---- Automation ----
export interface DiscoveredElement {
  name: string;
  type: string;
  status: string;
  /** how the element is found, in plain words */
  locator: string;
  note?: string;
}

export interface RegistrySummary {
  application: { name: string; baseUrl: string };
  source: string;
  generatedAt: string | null;
  screens: Array<{ name: string; path: string; pageType?: string; elements: number; elementList: DiscoveredElement[] }>;
  totalElements: number;
  remapped?: RemapSummary;
}

export interface EngineOutputFile {
  file: string;
  url: string | null;
  title: string | null;
  pageType: string | null;
  schemaVersion: string | null;
  elements: number;
  states: number;
  transitions: number;
  bytes: number;
}

export interface DiscoveryRunData {
  id: string;
  status: 'running' | 'done' | 'error';
  scope: 'application' | 'screen';
  screenName: string | null;
  startUrl: string;
  engineStatus: string | null;
  pages: number;
  elements: number;
  validated: number;
  inferred: number;
  skippedUnresolved: number;
  notes: string[];
  message: string | null;
  startedAt: string;
  finishedAt: string | null;
}

export interface RemapSummary {
  cases: number;
  stepsChecked: number;
  stepsResolved: number;
  casesNowReady: number;
  skippedApproved: number;
}

export interface ConnectionLogin {
  role: string;
  username: string;
  password?: string;
  hasPassword?: boolean;
}

export interface ConnectionData {
  baseUrl: string;
  environment: string;
  logins: ConnectionLogin[];
}

export interface GeneratedScript {
  stableCode: string;
  title: string;
  fileName: string;
  status: 'ready' | 'needs-locators';
  stepCount: number;
  resolvedCount: number;
  unresolved: Array<{ stepNumber: number; action: string; text: string; reason: string }>;
  body: string;
  code: string;
}

export interface SpecResult {
  featureName: string;
  files: Array<{ path: string; content: string }>;
  summary: {
    cases: number;
    runnable: number;
    fixme: number;
    steps: number;
    stepsResolved: number;
    locatorHandles: number;
    ai: { used: boolean; slots: number; accepted: number; keptDefault: number; calls: number; note: string };
    login: { locators: 'locator file' | 'standard fields'; credentialsSaved: boolean };
  };
  warnings: string[];
  gaps: Array<{ stableCode: string; title: string; stepNumber: number; action: string; text: string; reason: string }>;
}

export interface ScriptsResult {
  scripts: GeneratedScript[];
  combined: string;
  totals: { cases: number; ready: number; needsLocators: number };
}

export interface ScenarioVersionData {
  documentId: string;
  versionNumber: number;
  scenarios: Array<{
    id: string;
    requirementCode: string;
    kind: string;
    statement: string;
    cases: Array<{ stableCode: string; title: string; status: string }>;
  }>;
}

export interface TraceabilityData {
  scenarioVersions: ScenarioVersionData[];
  requirements: Array<{
    requirementCode: string;
    summary: string;
    priority: string;
    category: string;
    isAmbiguous: boolean;
    ambiguityNotes: string | null;
    assumptions: string[];
    cases: Array<{ stableCode: string; title: string; status: string }>;
  }>;
  totals: { requirements: number; covered: number; uncovered: number; cases: number; ambiguous: number };
  testData: Array<{ stableCode: string; key: string; value: string; dataType: string; isMasked: boolean; usedInSteps: number[] }>;
  gaps: {
    registryUsed: boolean;
    unmappedSteps: Array<{ stableCode: string; title: string; stepNumber: number; action: string; text: string; reason: string }>;
    uncoveredRequirements: string[];
    ambiguousRequirements: Array<{ requirementCode: string; notes: string | null }>;
    assumptions: Array<{ stableCode: string; text: string }>;
  };
}

export type RunStatus = 'running' | 'passed' | 'failed' | 'error' | 'cancelled';
export interface RunCaseData {
  stableCode: string;
  title: string;
  status: 'passed' | 'failed' | 'blocked';
  durationMs: number;
  error?: string;
  failedStep?: string;
  reason?: string;
  screenshot?: string;
  trace?: string;
}
export interface RunSummaryData {
  id: string;
  featureId?: string;
  featureName: string;
  baseUrl: string;
  status: RunStatus;
  startedAt: string;
  finishedAt?: string;
  durationMs?: number;
  message?: string;
  setup: { status: 'passed' | 'failed' | 'not-run'; error?: string };
  progress?: { done: number; total: number };
  totals: { cases: number; passed: number; failed: number; blocked: number };
}
export interface RunData extends RunSummaryData {
  cases: RunCaseData[];
  requirements: Array<{ requirementCode: string; summary: string; priority?: string; cases: string[] }>;
}

// ---- Pipeline (orchestrator) ----
export type PipelineStepStatus = 'pending' | 'running' | 'succeeded' | 'skipped' | 'waiting' | 'failed';
export type PipelineStatus = 'queued' | 'running' | 'waiting' | 'succeeded' | 'failed' | 'cancelled';
export type PipelineWaitingFor = 'locator-file' | 'connection' | 'approval';

export interface PipelineOptionsData {
  approval: 'manual' | 'auto';
  locatorSource: 'discovery';
  regenerate: boolean;
  aiAssertions: boolean;
  /** the person confirmed the application is a TEST environment (discovery logs in for real) */
  testEnvironmentConfirmed?: boolean;
  /** crawl again even when locators already exist */
  rediscover?: boolean;
  /** go on without locators (test cases from the BRD alone) */
  skipLocators?: boolean;
}

export interface PipelineStepData {
  id: string;
  name: string;
  stage: string;
  usesAI: boolean;
  status: PipelineStepStatus;
  attempts: number;
  message?: string;
  waitingFor?: PipelineWaitingFor;
  durationMs?: number;
}

export interface PipelineRunData {
  id: string;
  projectId: string;
  featureId?: string;
  featureName: string;
  documentId: string;
  options: PipelineOptionsData;
  status: PipelineStatus;
  createdAt: string;
  finishedAt?: string;
  message?: string;
  steps: PipelineStepData[];
  aiSteps: string[];
  result?: {
    verdict: 'passed' | 'failed' | 'error' | 'cancelled' | 'incomplete';
    testRunId?: string;
    totals?: { cases: number; passed: number; failed: number; blocked: number };
    problems?: Array<{ stableCode: string; title: string; status: string; error?: string; reason?: string }>;
    reportUrl?: string;
  };
}

export interface PipelineAgentData {
  order: number;
  id: string;
  name: string;
  stage: string;
  goal: string;
  usesAI: boolean;
  humanGate: boolean;
  tools: string[];
}

export interface TestFileInfo {
  name: string;
  size: number;
}


// ---- Sources, conflicts and the coverage matrix ----
export type ConflictDecision = 'DOCUMENT' | 'OTHER' | 'REOPEN';

export interface ConflictCaseData {
  id: string;
  stableCode: string;
  title: string;
  description: string;
  priority: string;
  status: string;
  sources: InputSource[];
  /** document = follows the BRD / manual; other = follows the screenshot (or DB schema / use case) */
  side: 'document' | 'other';
  expectedResult: string;
  steps: Array<{ stepNumber: number; action: string; description: string }>;
  /** dropped by a person's decision (shown struck through, can be brought back) */
  dropped: boolean;
}

export interface ConflictData {
  id: string;
  item: string;
  requirementCode?: string;
  documentSource: InputSource;
  documentSays: string;
  otherSource: InputSource;
  otherSays: string;
  status: 'OPEN' | 'RESOLVED';
  decision?: ConflictDecision | null;
  decidedAt?: string | null;
  documentId: string;
  versionNumber: number;
  cases: ConflictCaseData[];
}

export interface ConflictsData {
  conflicts: ConflictData[];
  open: number;
  resolved: number;
}

export type MatrixStatus = 'COVERED' | 'CONFLICT' | 'NOT_IN_DOCUMENT' | 'NOT_VISIBLE_IN_SCREENSHOTS' | 'NOT_COVERED';

export interface CoverageMatrixData {
  documentId: string | null;
  versionNumber: number | null;
  granularity: 'scenario' | 'requirement';
  inputs: Array<{ key: InputSource; provided: boolean }>;
  /** one row per test case; from[input] = is the case written from that input */
  cases: Array<{
    stableCode: string;
    title: string;
    priority: string;
    status: string;
    requirementCodes: string[];
    sources: InputSource[];
    from: Partial<Record<InputSource, boolean>>;
    conflictIds: string[];
    openConflict: boolean;
  }>;
  rows: Array<{
    id: string;
    label: string;
    kind: string;
    requirementCode: string;
    counts: Partial<Record<InputSource, number>>;
    caseCodes: string[];
    conflictIds: string[];
    status: MatrixStatus;
    note: string;
  }>;
  summary: {
    rows: number;
    cases: number;
    unassignedCases: string[];
    byStatus: Record<MatrixStatus, number>;
    bySource: Array<{ sources: InputSource[]; count: number }>;
    conflicts: { open: number; resolved: number };
  };
}
