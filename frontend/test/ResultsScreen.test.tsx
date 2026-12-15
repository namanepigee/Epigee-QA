/** @vitest-environment jsdom */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { ResultsScreen, requirementResult } from '../src/components/ResultsScreen';
import { api } from '../src/api';
import type { ProjectData, RunData } from '../src/types';

vi.mock('../src/api', () => ({
  api: {
    listRuns: vi.fn(),
    getRun: vi.fn(),
    getTraceability: vi.fn(),
    startRun: vi.fn(),
    buildSpec: vi.fn(),
    cancelRun: vi.fn(),
    getConnection: vi.fn(),
    saveConnection: vi.fn(),
    runReportUrl: (p: string, r: string) => `/report/${p}/${r}`,
    runFileUrl: (p: string, r: string, f: string) => `/file/${p}/${r}/${f}`
  }
}));

const project = { id: 'p1', name: 'Proj' } as ProjectData;

const run: RunData = {
  id: 'r1', featureName: 'SLA Table', baseUrl: 'https://x', status: 'failed', startedAt: '2026-11-12T10:00:00Z', durationMs: 5800,
  setup: { status: 'passed' }, totals: { cases: 3, passed: 1, failed: 1, blocked: 1 },
  cases: [
    { stableCode: 'TC-1', title: 'Add visible', status: 'passed', durationMs: 300 },
    { stableCode: 'TC-2', title: 'Save visible', status: 'failed', durationMs: 2100, error: 'element(s) not found', failedStep: '2. assert: Verify Save', screenshot: 'artifacts/a/shot.png' },
    { stableCode: 'TC-3', title: 'Export', status: 'blocked', durationMs: 0, reason: 'Step 2 (click): No element matches "Export to PDF"' }
  ],
  requirements: [
    { requirementCode: 'REQ-1', summary: 'Add SLA', cases: ['TC-1', 'TC-2'] },
    { requirementCode: 'REQ-2', summary: 'Export SLA', cases: ['TC-3'] },
    { requirementCode: 'REQ-3', summary: 'View SLA', cases: ['TC-1'] }
  ]
};

describe('requirementResult', () => {
  it('failed if any case failed, passed only when all passed', () => {
    const m = new Map<string, 'passed' | 'failed' | 'blocked'>([['A', 'passed'], ['B', 'failed'], ['C', 'blocked']]);
    expect(requirementResult(['A'], m)).toBe('passed');
    expect(requirementResult(['A', 'B'], m)).toBe('failed');
    expect(requirementResult(['A', 'C'], m)).toBe('partial');
    expect(requirementResult(['C', 'Z'], m)).toBe('not-run');
  });
});

describe('ResultsScreen', () => {
  const setup = () => {
    vi.mocked(api.getConnection).mockResolvedValue({ baseUrl: 'https://sit.x.com', environment: 'SIT', logins: [{ role: 'default', username: 'qa@x.com', hasPassword: true }] });
    vi.mocked(api.listRuns).mockResolvedValue({ running: false, runs: [run] });
    vi.mocked(api.getRun).mockResolvedValue(run);
    vi.mocked(api.getTraceability).mockResolvedValue({
      scenarioVersions: [], testData: [],
      requirements: [{ requirementCode: 'REQ-1', summary: 'Add SLA', priority: 'P1', category: '', isAmbiguous: false, ambiguityNotes: null, assumptions: [], cases: [{ stableCode: 'TC-1', title: '', status: 'APPROVED' }] }],
      totals: { requirements: 3, covered: 3, uncovered: 0, cases: 3, ambiguous: 0 },
      gaps: { registryUsed: true, unmappedSteps: [], uncoveredRequirements: [], ambiguousRequirements: [], assumptions: [] }
    });
    return render(<ResultsScreen project={project} features={[]} featureId="f1" onToast={vi.fn()} />);
  };

  it('shows the dashboard numbers, every case with why it failed, and the requirement matrix with results', async () => {
    setup();
    await screen.findByText('Add visible');
    const strip = screen.getByLabelText('Dashboard');
    expect(strip.textContent).toContain('33%');
    expect(screen.getByText(/2\. assert: Verify Save: element\(s\) not found/)).toBeTruthy();
    expect(screen.getByRole('heading', { name: /1 of 3 test cases failed/ })).toBeTruthy();
    expect(screen.getByAltText('Screenshot of TC-2').getAttribute('src')).toBe('/file/p1/r1/artifacts/a/shot.png');
    expect(screen.getByText('Step 2 (click): No element matches "Export to PDF"')).toBeTruthy();
    const matrix = screen.getByLabelText('Requirement traceability');
    expect(matrix.textContent).toContain('REQ-1');
    expect(matrix.textContent).toMatch(/failed/);
    expect(matrix.textContent).toMatch(/passed/);
    expect(matrix.textContent).toMatch(/not run/);
  });

  it('starts a run when Run tests is pressed', async () => {
    setup();
    vi.mocked(api.buildSpec).mockResolvedValue({} as never);
    vi.mocked(api.startRun).mockResolvedValue({ ...run, status: 'running', cases: [], totals: { cases: 0, passed: 0, failed: 0, blocked: 0 } });
    await screen.findByText('Add visible');
    fireEvent.click(screen.getByRole('button', { name: /Run tests/ }));
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith('p1', 'f1'));
    await screen.findByText(/Preparing your tests|Signing in to your application|Running tests in a real browser/);
    expect(screen.getByLabelText('Progress')).toBeTruthy();
  });

  it('explains what to do when there is no run yet', async () => {
    vi.mocked(api.getConnection).mockResolvedValue({ baseUrl: 'https://sit.x.com', environment: 'SIT', logins: [{ role: 'default', username: 'qa@x.com', hasPassword: true }] });
    vi.mocked(api.listRuns).mockResolvedValue({ running: false, runs: [] });
    vi.mocked(api.getTraceability).mockResolvedValue(null as never);
    render(<ResultsScreen project={project} features={[]} featureId="f1" onToast={vi.fn()} />);
    await screen.findByText('Nothing to run yet');
  });
});

describe('login card on the results screen', () => {
  const empty = () => {
    vi.mocked(api.getConnection).mockResolvedValue({ baseUrl: '', environment: 'QA', logins: [] });
    vi.mocked(api.listRuns).mockResolvedValue({ running: false, runs: [] });
    vi.mocked(api.getTraceability).mockResolvedValue(null as never);
  };

  it('asks for the URL and login, keeps Run tests off until they are saved, then saves them', async () => {
    empty();
    vi.mocked(api.saveConnection).mockResolvedValue({ baseUrl: 'https://sit.x.com', environment: 'QA', logins: [{ role: 'default', username: 'qa@x.com', hasPassword: true }] });
    render(<ResultsScreen project={project} features={[]} featureId="f1" onToast={vi.fn()} />);
    await screen.findByText(/Application URL and test login for this feature/);
    expect((screen.getByRole('button', { name: /Run tests/ }) as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Save login' }));
    await screen.findByText('The application URL must start with http:// or https://');

    fireEvent.change(screen.getByLabelText('Application URL'), { target: { value: 'https://sit.x.com' } });
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'qa@x.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save login' }));
    await screen.findByText('Enter the password for this login.');

    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'S3cret!' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save login' }));
    await waitFor(() => expect(api.saveConnection).toHaveBeenCalledWith('p1', 'f1', { baseUrl: 'https://sit.x.com', environment: 'QA', logins: [{ role: 'default', username: 'qa@x.com', password: 'S3cret!' }] }));
    await screen.findByText(/password saved, never shown/);
    await waitFor(() => expect((screen.getByRole('button', { name: /Run tests/ }) as HTMLButtonElement).disabled).toBe(false));
  });
});
