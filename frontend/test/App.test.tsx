/** @vitest-environment jsdom */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup } from '@testing-library/react';
import { App } from '../src/App';
import { api } from '../src/api';

vi.mock('../src/api', () => ({
  api: {
    getHealth: vi.fn(),
    getProjects: vi.fn(),
    createProject: vi.fn(),
    deleteProject: vi.fn(),
    deleteFeature: vi.fn(),
    getFeatures: vi.fn(),
    uploadVersion: vi.fn(),
    generateTestCases: vi.fn(),
    getTestCases: vi.fn(),
    getTestCase: vi.fn(),
    updateStatus: vi.fn(),
    updateTestCase: vi.fn(),
    regenerateTestCase: vi.fn(),
    bulkApprove: vi.fn(),
    exportContract: vi.fn(),
    getRegistry: vi.fn(),
    deleteDiscoveredScreen: vi.fn(),
    startDiscovery: vi.fn(),
    getDiscovery: vi.fn(),
    listDiscoveries: vi.fn(),
    getConnection: vi.fn(),
    startPipeline: vi.fn(),
    saveConnection: vi.fn(),
    generateScripts: vi.fn(),
    getTraceability: vi.fn(),
    getConflicts: vi.fn(),
    resolveConflict: vi.fn(),
    getCoverageMatrix: vi.fn(),
    downloadStep4Package: vi.fn(),
    remapSteps: vi.fn(),
    listTestFiles: vi.fn(),
    addTestFile: vi.fn(),
    deleteTestFile: vi.fn()
  }
}));

const now = new Date().toISOString();
const project = {
  id: 'p1', name: 'Mobile Banking', createdAt: now, updatedAt: now,
  _count: { documents: 2, testCases: 4, features: 1 }
};
const emptyProject = { id: 'p2', name: 'Fresh', createdAt: now, updatedAt: now, _count: { documents: 0, testCases: 0, features: 0 } };
const version = (id: string, n: number, note: string | null) => ({
  id, versionNumber: n, title: 'brd', filename: `brd-v${n}.docx`, changeNote: note, createdAt: now, _count: { requirements: 3 }
});
const feature = {
  id: 'f1', projectId: 'p1', name: 'Fund transfer', createdAt: now, updatedAt: now,
  _count: { documents: 2, testCases: 4 },
  statusCounts: { DRAFT: 2, REVIEWED: 1, APPROVED: 1, DEPRECATED: 0 },
  latestVersion: version('d2', 2, 'Added OTP'),
  versions: [version('d2', 2, 'Added OTP'), version('d1', 1, null)]
};
const testCase = {
  id: 'tc1', stableCode: 'TC-001', projectId: 'p1', featureId: 'f1', title: 'Transfer within daily limit',
  type: 'E2E', priority: 'P1', preConditions: ['User logged in'], postConditions: [], assumptions: [],
  expectedResult: 'Transfer succeeds', actualResult: 'Pending execution', automationReadiness: 'REQUIRES_DISCOVERY',
  status: 'DRAFT', tags: [], currentVersion: 1, createdAt: now, updatedAt: now,
  steps: [{ stepNumber: 1, action: 'click', description: 'Tap Transfer', requiresDiscovery: false, expectedResult: 'Form opens', timeoutMs: 5000 }],
  testData: [{ key: 'amount', value: '500', dataType: 'number', isMasked: false }]
};

const mocked = api as unknown as Record<string, ReturnType<typeof vi.fn>>;

/** A new feature has no saved connection yet: the URL and login are typed and kept as a draft until the feature is created. */
const fillLogin = async () => {
  fireEvent.change(await screen.findByPlaceholderText('https://sit.yourcompany.com'), { target: { value: 'https://qa.example.com' } });
  const boxes = screen.getAllByRole('textbox');
  const user = boxes.find((b) => (b as HTMLInputElement).closest('label')?.textContent?.startsWith('Username'));
  fireEvent.change(user as HTMLElement, { target: { value: 'qa' } });
  fireEvent.change(document.querySelector('input[type="password"]') as HTMLElement, { target: { value: 'pw123' } });
};

describe('QA Studio flow', () => {
  beforeEach(() => {
    cleanup();
    vi.clearAllMocks();
    mocked.getConnection.mockResolvedValue({ baseUrl: 'https://qa.example.com', environment: 'QA', logins: [{ role: 'default', username: 'qa', hasPassword: true }] });
    mocked.startPipeline.mockResolvedValue({ id: 'run1' });
    mocked.listTestFiles.mockResolvedValue([]);
    mocked.getHealth.mockResolvedValue({ status: 'ok', database: 'connected' });
    mocked.getConflicts.mockResolvedValue({ conflicts: [], open: 0, resolved: 0 });
    mocked.getProjects.mockResolvedValue([project, emptyProject]);
    mocked.getFeatures.mockImplementation(async (id: string) => (id === 'p1' ? [feature] : []));
    mocked.getTestCases.mockResolvedValue({
      testCases: [testCase],
      statusCounts: { DRAFT: 2, REVIEWED: 1, APPROVED: 1, DEPRECATED: 0, ARCHIVED: 0 },
      pagination: { page: 1, limit: 15, total: 1, totalPages: 1 }
    });
  });

  it('landing page has no project sidebar', async () => {
    window.location.hash = '#/';
    render(<App />);
    expect((await screen.findAllByText(/Epigee/i)).length).toBeGreaterThan(0);
    expect(screen.queryByRole('complementary', { name: 'Project navigation' })).toBeNull();
  });

  it('projects screen: one-field create jumps to the Add BRD screen', async () => {
    mocked.createProject.mockResolvedValue({ ...emptyProject, id: 'p3', name: 'Claims' });
    window.location.hash = '#/projects';
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Mobile Banking' })).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Project name'), { target: { value: 'Claims' } });
    fireEvent.click(screen.getByRole('button', { name: /Create project/ }));
    await waitFor(() => expect(mocked.createProject).toHaveBeenCalledWith('Claims'));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p3/ingest'));
  });

  it('projects screen: a project with no BRD opens straight to Add BRD; one with BRDs opens its features', async () => {
    window.location.hash = '#/projects';
    render(<App />);
    fireEvent.click(await screen.findByRole('heading', { name: 'Fresh' }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p2/ingest'));
    window.location.hash = '#/projects';
    fireEvent.click(await screen.findByRole('heading', { name: 'Mobile Banking' }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/features'));
  });

  it('features screen: delete asks for confirmation, then removes the feature', async () => {
    mocked.deleteFeature.mockResolvedValue({ id: 'f1', deletedTestCases: 3 });
    window.location.hash = '#/p/p1/features';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete Fund transfer' }));
    expect(mocked.deleteFeature).not.toHaveBeenCalled();
    expect(screen.getByRole('alertdialog', { name: 'Delete Fund transfer?' })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Delete feature' }));
    await waitFor(() => expect(mocked.deleteFeature).toHaveBeenCalledWith('f1'));
  });

  it('features screen: cancelling the delete keeps the feature', async () => {
    window.location.hash = '#/p/p1/features';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete Fund transfer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(mocked.deleteFeature).not.toHaveBeenCalled();
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('projects screen: delete asks for confirmation first', async () => {
    mocked.deleteProject.mockResolvedValue({ id: 'p2' });
    window.location.hash = '#/projects';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete Fresh' }));
    expect(mocked.deleteProject).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Delete project' }));
    await waitFor(() => expect(mocked.deleteProject).toHaveBeenCalledWith('p2'));
  });

  it('sidebar has Projects, Features, Test cases, Upload BRD and the automation entries, and collapses to an icon rail', async () => {
    window.location.hash = '#/p/p1/tests?feature=f1';
    const { container } = render(<App />);
    await screen.findByText('TC-001');
    for (const name of ['Projects', 'All features', 'Add feature', 'Application', 'Dashboard', 'Test cases', 'New BRD version']) {
      expect(screen.getAllByRole('button', { name: new RegExp('^' + name) }).length).toBeGreaterThan(0);
    }
    expect(container.querySelector('.version-links')).toBeNull();
    const aside = container.querySelector('.app-sidebar')!;
    fireEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }));
    expect(aside.classList.contains('collapsed')).toBe(true);
  });

  it('test screen: shows the 7 requested columns, stats and breadcrumbs', async () => {
    window.location.hash = '#/p/p1/tests?feature=f1';
    const { container } = render(<App />);
    expect(await screen.findByText('TC-001')).toBeTruthy();
    for (const h of ['TC ID', /Description/, 'Test steps', 'Test data', 'Expected result', 'Actual result', /Status/]) {
      expect(screen.getAllByRole('columnheader', { name: h as string | RegExp }).length).toBe(1);
    }
    expect(screen.getByText('Not run')).toBeTruthy();
    expect(container.querySelector('.topbar-crumbs')!.textContent).toContain('Fund transfer');
    expect(screen.getByText('approved')).toBeTruthy();
  });

  it('version history tab lists every BRD version and filters cases by version', async () => {
    window.location.hash = '#/p/p1/tests?feature=f1';
    render(<App />);
    await screen.findByText('TC-001');
    fireEvent.click(screen.getByRole('tab', { name: /Version history/ }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/tests?feature=f1&tab=history'));
    expect(await screen.findByText('Added OTP')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'View cases from v1' }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/tests?feature=f1&version=d1'));
  });

  it('version history shows what changed when a version was compared with the previous one', async () => {
    const withSummary = { ...feature, versions: [
      { ...version('d2', 2, 'Added OTP'), changeSummary: { mode: 'incremental', comparedWithVersion: 1,
        diff: { addedCount: 3, removedCount: 1, unchangedCount: 36, added: ['OTP required'], removed: ['No second factor'] },
        newCases: { count: 4, codes: ['TC-009'] }, retired: [{ stableCode: 'TC-002', reason: 'Rule removed' }], review: [],
        unchangedCases: 20, generatedAt: now } },
      version('d1', 1, null)] };
    mocked.getFeatures.mockResolvedValue([withSummary]);
    window.location.hash = '#/p/p1/tests?feature=f1&tab=history';
    render(<App />);
    expect(await screen.findByText('+4 new')).toBeTruthy();
    expect(screen.getByText('1 retired')).toBeTruthy();
    expect(screen.getByText('20 unchanged')).toBeTruthy();
    expect(screen.getByText(/Only the changes were sent to the AI/)).toBeTruthy();
  });

  it('test screen: Approve all confirms, then approves the scope', async () => {
    mocked.bulkApprove.mockResolvedValue({ approved: 3 });
    window.location.hash = '#/p/p1/tests?feature=f1';
    render(<App />);
    await screen.findByText('TC-001');
    fireEvent.click(screen.getByRole('button', { name: /Approve all \(3\)/ }));
    expect(mocked.bulkApprove).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Yes, approve' }));
    await waitFor(() => expect(mocked.bulkApprove).toHaveBeenCalledWith({ projectId: 'p1', featureId: 'f1', documentId: undefined }));
  });

  it('empty project: test screen invites the first BRD', async () => {
    window.location.hash = '#/p/p2/tests';
    render(<App />);
    expect(await screen.findByText('No test cases yet')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Add your first BRD/ })).toBeTruthy();
  });

  it('ingest: at least one source document (BRD, user manual or both) is required; schema and screens are optional', async () => {
    window.location.hash = '#/p/p1/ingest';
    render(<App />);
    const submit = await screen.findByRole('button', { name: 'Start' });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByLabelText('This is a test environment')).toBeTruthy();
    expect(screen.getByText('Optional if you add a manual')).toBeTruthy();
    expect(screen.getByText('Optional if you add a BRD')).toBeTruthy();
    expect(screen.getAllByText('Optional').length).toBe(4);
    expect(screen.getByLabelText('Use cases')).toBeTruthy();
    expect(screen.getByLabelText('Test data requirements')).toBeTruthy();

    await fillLogin();
    fireEvent.click(screen.getByLabelText('This is a test environment'));
    expect(screen.getByText(/then write test cases from BRD$/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Database schema text'), { target: { value: 'CREATE TABLE t (id int);' } });
    expect(screen.getByText(/then write test cases from BRD \+ DB schema/)).toBeTruthy();
  });

  it('ingest: the feature name is filled from the BRD file name, and an existing feature gets the next version', async () => {
    window.location.hash = '#/p/p1/ingest';
    render(<App />);
    const file = new File(['brd'], 'Fund_Transfer_BRD_v3.docx');
    fireEvent.change(await screen.findByTestId('brd-input'), { target: { files: [file] } });
    expect((screen.getByLabelText('Which feature is this for?') as HTMLInputElement).value).toBe('Fund Transfer');
    // typing the exact name of an existing feature switches to "next version" mode
    fireEvent.change(screen.getByLabelText('Which feature is this for?'), { target: { value: 'fund transfer' } });
    expect(screen.getByText(/Adds v3 to “Fund transfer”/)).toBeTruthy();
    expect(screen.getByLabelText('What changed in this version?')).toBeTruthy();
  });

  it('ingest: a user manual can be uploaded instead of a BRD and is sent as a manual', async () => {
    mocked.uploadVersion.mockResolvedValue({
      document: { id: 'd5', featureId: 'f5', versionNumber: 1 }, extraction: { duplicateOfVersion: null, wordCount: 10, pageCount: 1 }
    });
    window.location.hash = '#/p/p2/ingest';
    render(<App />);
    fireEvent.change(await screen.findByTestId('manual-input'), { target: { files: [new File(['m'], 'Bank_User_Manual.pdf')] } });
    await fillLogin();
    expect((screen.getByLabelText('Which feature is this for?') as HTMLInputElement).value).toBe('Bank');
    fireEvent.click(screen.getByLabelText('This is a test environment'));
    expect(await screen.findByText(/then write test cases from User manual/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    await waitFor(() => expect(mocked.uploadVersion).toHaveBeenCalled());
    const sent = mocked.uploadVersion.mock.calls[0][1] as { brd?: File; manual?: File };
    expect(sent.manual?.name).toBe('Bank_User_Manual.pdf');
    expect(sent.brd).toBeUndefined();
  });

  it('ingest: files for upload tests can be added and removed', async () => {
    mocked.listTestFiles.mockResolvedValueOnce([]).mockResolvedValue([{ name: 'statement.xlsx', size: 2048 }]);
    mocked.addTestFile.mockResolvedValue({ name: 'statement.xlsx', size: 2048 });
    mocked.deleteTestFile.mockResolvedValue({ deleted: 'statement.xlsx' });
    window.location.hash = '#/p/p2/ingest';
    render(<App />);
    const input = (await screen.findByLabelText('Add test files')) as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(['x'], 'statement.xlsx')] } });
    await waitFor(() => expect(mocked.addTestFile).toHaveBeenCalledWith('p2', expect.any(File)));
    fireEvent.click(await screen.findByLabelText('Remove statement.xlsx'));
    await waitFor(() => expect(mocked.deleteTestFile).toHaveBeenCalledWith('p2', 'statement.xlsx'));
  });

  it('ingest: a BRD and a user manual can both be added and are sent together', async () => {
    mocked.uploadVersion.mockResolvedValue({
      document: { id: 'd6', featureId: 'f6', versionNumber: 1 }, extraction: { duplicateOfVersion: null, wordCount: 10, pageCount: 1 }
    });
    window.location.hash = '#/p/p2/ingest';
    render(<App />);
    fireEvent.change(await screen.findByTestId('manual-input'), { target: { files: [new File(['m'], 'A_Manual.pdf')] } });
    await fillLogin();
    fireEvent.change(screen.getByTestId('brd-input'), { target: { files: [new File(['b'], 'B_BRD.pdf')] } });
    expect(screen.getByText('A_Manual.pdf')).toBeTruthy();
    expect(screen.getByText('B_BRD.pdf')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('This is a test environment'));
    expect(await screen.findByText(/then write test cases from BRD \+ user manual/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    await waitFor(() => expect(mocked.uploadVersion).toHaveBeenCalled());
    const sent = mocked.uploadVersion.mock.calls[0][1] as { brd?: File; manual?: File };
    expect(sent.brd?.name).toBe('B_BRD.pdf');
    expect(sent.manual?.name).toBe('A_Manual.pdf');
  });

  it('ingest: needs the test-environment confirmation, then uploads and starts one run that explores first', async () => {
    mocked.uploadVersion.mockResolvedValue({
      document: { id: 'd9', featureId: 'f9' }, extraction: { duplicateOfVersion: null, wordCount: 10, pageCount: 1 }
    });
    window.location.hash = '#/p/p2/ingest';
    render(<App />);
    fireEvent.change(await screen.findByTestId('brd-input'), { target: { files: [new File(['x'], 'KYC_BRD.pdf')] } });
    await fillLogin();
    const start = screen.getByRole('button', { name: 'Start' }) as HTMLButtonElement;
    expect(start.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText('This is a test environment'));
    await waitFor(() => expect(start.disabled).toBe(false));
    fireEvent.click(start);

    await waitFor(() => expect(mocked.uploadVersion).toHaveBeenCalled());
    expect(mocked.uploadVersion.mock.calls[0][0]).toEqual({ projectId: 'p2', featureName: 'KYC' });
    await waitFor(() => expect(mocked.startPipeline).toHaveBeenCalledWith('p2', expect.objectContaining({
      documentId: 'd9', featureId: 'f9', options: expect.objectContaining({ testEnvironmentConfirmed: true, locatorSource: 'discovery' })
    })));
    expect(mocked.generateTestCases).not.toHaveBeenCalled();
    await waitFor(() => expect(window.location.hash).toBe('#/p/p2/pipeline?feature=f9'));
  });

  it('ingest: without a saved application login the run cannot be started', async () => {
    mocked.getConnection.mockResolvedValue({ baseUrl: '', environment: 'QA', logins: [] });
    window.location.hash = '#/p/p2/ingest';
    render(<App />);
    fireEvent.change(await screen.findByTestId('brd-input'), { target: { files: [new File(['x'], 'KYC_BRD.pdf')] } });
    fireEvent.click(screen.getByLabelText('This is a test environment'));
    expect((screen.getByRole('button', { name: 'Start' }) as HTMLButtonElement).disabled).toBe(true);
  });

  it('ingest: if the run does not start the upload is kept and Retry start does not upload again', async () => {
    mocked.uploadVersion.mockResolvedValue({
      document: { id: 'd7', featureId: 'f7', versionNumber: 1 }, extraction: { duplicateOfVersion: null, wordCount: 10, pageCount: 1 }
    });
    mocked.startPipeline.mockRejectedValueOnce(new Error('Server busy.')).mockResolvedValueOnce({ id: 'run2' });
    window.location.hash = '#/p/p2/ingest';
    render(<App />);
    fireEvent.change(await screen.findByTestId('brd-input'), { target: { files: [new File(['x'], 'Claims_BRD.pdf')] } });
    await fillLogin();
    fireEvent.click(screen.getByLabelText('This is a test environment'));
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));

    const retry = await screen.findByRole('button', { name: 'Retry start' });
    expect(screen.getByText(/v1 saved/)).toBeTruthy();
    fireEvent.click(retry);
    await waitFor(() => expect(window.location.hash).toBe('#/p/p2/pipeline?feature=f7'));
    expect(mocked.uploadVersion).toHaveBeenCalledTimes(1);
    expect(mocked.startPipeline).toHaveBeenCalledTimes(2);
  });

  it('test screen: a saved BRD version with no test cases offers Generate, and runs it without re-uploading', async () => {
    const empty = { ...feature, latestVersion: { ...version('d3', 3, null), _count: { requirements: 0 } },
      versions: [{ ...version('d3', 3, null), _count: { requirements: 0 } }] };
    mocked.getFeatures.mockImplementation(async () => [empty]);
    mocked.generateTestCases.mockResolvedValue({ requirementsCreated: 4, testCasesGenerated: 12 });
    window.location.hash = '#/p/p1/tests?feature=f1';
    render(<App />);
    expect(await screen.findByText(/haven’t been generated yet/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Generate test cases' }));
    await waitFor(() => expect(mocked.generateTestCases).toHaveBeenCalledWith('d3', 'auto'));
    expect(mocked.uploadVersion).not.toHaveBeenCalled();
  });

  it('shows an actionable error panel when the backend fails', async () => {
    mocked.getProjects.mockRejectedValue(new Error('Invalid `prisma.project.findMany()` invocation: Unknown field `features`'));
    window.location.hash = '#/projects';
    render(<App />);
    expect(await screen.findByText(/Can’t load your workspace/)).toBeTruthy();
    expect(screen.getByText('npm run dev')).toBeTruthy();
  });

  it('features screen shows one card per feature and opens its pipeline', async () => {
    window.location.hash = '#/p/p1/features';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Fund transfer' }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/pipeline?feature=f1'));
  });

  it('application screen: saves the connection, runs discovery and lists what was found, with no locator file options', async () => {
    mocked.getConnection.mockResolvedValue({ baseUrl: '', environment: 'QA', logins: [] });
    mocked.getRegistry.mockResolvedValueOnce(null).mockResolvedValue({
      application: { name: 'A', baseUrl: '' }, source: 'discovery', generatedAt: null, totalElements: 2,
      screens: [{ name: 'Assign Policy Handler', path: '/policy/assign-handler', elements: 2, elementList: [
        { name: 'Save', type: 'button', status: 'validated', locator: 'button named "Save"' },
        { name: 'Handler', type: 'select', status: 'validated', locator: 'field labelled "Handler"' }] }]
    });
    const run = { id: 'r1', status: 'done', scope: 'application', screenName: null, startUrl: 'https://qa.example.com', engineStatus: 'completed', pages: 1, elements: 2, validated: 2, inferred: 0, skippedUnresolved: 0, notes: [], message: null, startedAt: now, finishedAt: now };
    mocked.listDiscoveries.mockResolvedValueOnce([]).mockResolvedValue([run]);
    mocked.startDiscovery.mockResolvedValue({ ...run, status: 'running' });
    mocked.saveConnection.mockResolvedValue({ baseUrl: 'https://qa.example.com', environment: 'QA', logins: [] });
    window.location.hash = '#/p/p1/connect?feature=f1';
    render(<App />);
    expect(screen.queryByText(/sample/i)).toBeNull();
    expect(screen.queryByLabelText('Locator file')).toBeNull();
    fireEvent.change(await screen.findByPlaceholderText('https://qa.yourcompany.com'), { target: { value: 'https://qa.example.com' } });
    fireEvent.click(screen.getByTestId('discover-all'));
    await waitFor(() => expect(mocked.saveConnection).toHaveBeenCalledWith('p1', 'f1', { baseUrl: 'https://qa.example.com', environment: 'QA', logins: [] }));
    await waitFor(() => expect(mocked.startDiscovery).toHaveBeenCalledWith('p1', 'f1', undefined));
  });

  it('application screen: shows how each discovered element is found', async () => {
    mocked.getConnection.mockResolvedValue({ baseUrl: 'https://qa.example.com', environment: 'QA', logins: [] });
    mocked.getRegistry.mockResolvedValue({
      application: { name: 'A', baseUrl: '' }, source: 'discovery', generatedAt: null, totalElements: 1,
      screens: [{ name: 'Rates', path: '/rates', elements: 1, elementList: [{ name: 'Submit transfer', type: 'button', status: 'validated', locator: 'button named "Submit transfer"' }] }]
    });
    mocked.listDiscoveries.mockResolvedValue([]);
    window.location.hash = '#/p/p1/connect?feature=f1';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: 'Show Rates' }));
    expect(await screen.findByText('button named "Submit transfer"')).toBeTruthy();
  });

  it('scripts screen: lists generated scripts with gaps and shows the code', async () => {
    mocked.generateScripts.mockResolvedValue({
      scripts: [
        { stableCode: 'TC-001', title: 'Assign one policy', fileName: 'tc-001.spec.ts', status: 'ready', stepCount: 3, resolvedCount: 3, unresolved: [], body: '', code: "await page.getByRole('button', { name: 'Assign' }).click();" },
        { stableCode: 'TC-002', title: 'Edit policy', fileName: 'tc-002.spec.ts', status: 'needs-locators', stepCount: 2, resolvedCount: 1,
          unresolved: [{ stepNumber: 2, action: 'fill', text: 'Attempt modification', reason: 'No element in the registry matches "Attempt modification".' }], body: '', code: '// TODO' }
      ],
      combined: 'all', totals: { cases: 2, ready: 1, needsLocators: 1 }
    });
    window.location.hash = '#/p/p1/scripts';
    render(<App />);
    // the default view is one unified script for all tests
    expect(await screen.findByText('All 2 tests in one file')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Download unified script' })).toBeTruthy();
    fireEvent.click(screen.getByText('Assign one policy'));
    expect(await screen.findByText('tc-001.spec.ts')).toBeTruthy();
    expect(screen.getByText(/name: 'Assign'/)).toBeTruthy();
    fireEvent.click(screen.getByText('Edit policy'));
    expect(await screen.findByText(/These steps need a locator/)).toBeTruthy();
  });

  it('scripts screen: before discovery it sends the person to the Application screen', async () => {
    mocked.generateScripts.mockRejectedValueOnce(new Error('No locator registry yet. Run discovery on the Application screen.'));
    mocked.getRegistry.mockResolvedValue(null);
    window.location.hash = '#/p/p1/scripts';
    render(<App />);
    expect(await screen.findByText('The application has not been discovered yet')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Upload locator file/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Open Application' }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/connect'));
  });

  it('once test cases are approved the feature screen offers to run the tests', async () => {
    window.location.hash = '#/p/p1/tests?feature=f1';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Run tests/ }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/results?feature=f1'));
  });

  const trace = (gaps: Partial<import('../src/types').TraceabilityData['gaps']> = {}) => ({
    scenarioVersions: [{ documentId: 'd2', versionNumber: 2, scenarios: [{ id: 'I-01', requirementCode: 'REQ-001', kind: 'rule', statement: 'Handler can reassign a policy', cases: [{ stableCode: 'TC-001', title: 'Reassign', status: 'DRAFT' }] }, { id: 'I-02', requirementCode: 'REQ-002', kind: 'audit', statement: 'Audit entry is written', cases: [] }] }],
    requirements: [
      { requirementCode: 'REQ-001', summary: 'Handler can reassign a policy', priority: 'High', category: 'x', isAmbiguous: false, ambiguityNotes: null, assumptions: [], cases: [{ stableCode: 'TC-001', title: 'Reassign', status: 'DRAFT' }] },
      { requirementCode: 'REQ-002', summary: 'Audit trail is kept', priority: 'Medium', category: 'x', isAmbiguous: true, ambiguityNotes: 'format not stated', assumptions: [], cases: [] }
    ],
    totals: { requirements: 2, covered: 1, uncovered: 1, cases: 1, ambiguous: 1 },
    testData: [{ stableCode: 'TC-001', key: 'new_handler', value: 'Handler_Beta', dataType: 'string', isMasked: false, usedInSteps: [1] }],
    gaps: { registryUsed: true, assumptions: [{ stableCode: 'TC-001', text: 'BRD does not specify: toast text' }], unmappedSteps: [], uncoveredRequirements: ['REQ-002'], ambiguousRequirements: [{ requirementCode: 'REQ-002', notes: 'format not stated' }], ...gaps }
  });

  it('traceability tab shows requirement coverage and the steps that could not be matched to an element', async () => {
    mocked.getTraceability.mockResolvedValue(
      trace({ unmappedSteps: [{ stableCode: 'TC-001', title: 'Reassign', stepNumber: 2, action: 'click', text: 'Save reassignment', reason: 'no element named' }] })
    );
    window.location.hash = '#/p/p1/tests?feature=f1';
    render(<App />);
    await screen.findByText('TC-001');
    fireEvent.click(screen.getByRole('tab', { name: /Traceability/ }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/tests?feature=f1&tab=trace'));
    expect(await screen.findByText(/1 of 2 requirements covered/)).toBeTruthy();
    expect(screen.getByText('No test case')).toBeTruthy();
    expect(screen.getByText(/Unclear in the BRD: format not stated/)).toBeTruthy();
    expect(screen.getByText(/Save reassignment/)).toBeTruthy();
    expect(screen.getByText('Handler_Beta')).toBeTruthy();
    expect(screen.getByText(/BRD does not specify: toast text/)).toBeTruthy();
  });

  it('scenarios tab lists the AI scenarios with the cases that cover them', async () => {
    mocked.getTraceability.mockResolvedValue(trace());
    window.location.hash = '#/p/p1/tests?feature=f1';
    render(<App />);
    await screen.findByText('TC-001');
    fireEvent.click(screen.getByRole('tab', { name: /Test scenarios/ }));
    await waitFor(() => expect(window.location.hash).toBe('#/p/p1/tests?feature=f1&tab=scenarios'));
    expect(await screen.findByText(/2 scenarios · 1 covered/)).toBeTruthy();
    expect(screen.getByText('Audit entry is written')).toBeTruthy();
    expect(screen.getByText('No test case')).toBeTruthy();
  });

  it('traceability tab re-checks unresolved steps against the discovered application without AI', async () => {
    mocked.getTraceability.mockResolvedValue(trace());
    mocked.remapSteps.mockResolvedValue({ cases: 3, stepsChecked: 10, stepsResolved: 7, casesNowReady: 2, skippedApproved: 0 });
    window.location.hash = '#/p/p1/tests?feature=f1&tab=trace';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Re-check against the application/ }));
    expect(await screen.findByText(/7 matched now, 2 cases ready/)).toBeTruthy();
    expect(mocked.remapSteps).toHaveBeenCalledWith('p1', 'f1');
  });

  it('traceability tab downloads the Excel package', async () => {
    mocked.getTraceability.mockResolvedValue(trace());
    mocked.downloadStep4Package.mockResolvedValue(new Blob(['x']));
    (URL as unknown as { createObjectURL: unknown }).createObjectURL = vi.fn(() => 'blob:x');
    (URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = vi.fn();
    window.location.hash = '#/p/p1/tests?feature=f1&tab=trace';
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Download Excel package/ }));
    await waitFor(() => expect(mocked.downloadStep4Package).toHaveBeenCalledWith('p1', 'f1'));
  });

  it('traceability tab before discovery explains how to get step matching', async () => {
    mocked.getTraceability.mockResolvedValue(trace({ registryUsed: false }));
    window.location.hash = '#/p/p1/tests?feature=f1&tab=trace';
    render(<App />);
    expect(await screen.findByText(/has not been discovered yet/)).toBeTruthy();
  });
});
