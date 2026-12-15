/** @vitest-environment jsdom */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { PipelineScreen } from '../src/components/PipelineScreen';
import { api } from '../src/api';
import type { FeatureData, PipelineRunData, ProjectData } from '../src/types';

vi.mock('../src/api', () => ({
  api: {
    listPipelineRuns: vi.fn(),
    getPipelineRun: vi.fn(),
    getPipelineAgents: vi.fn(),
    startPipeline: vi.fn(),
    approvePipelineRun: vi.fn(),
    resumePipelineRun: vi.fn(),
    cancelPipelineRun: vi.fn(),
    getRegistry: vi.fn(),
    listEngineOutput: vi.fn(),
    getEngineOutput: vi.fn()
  }
}));

const project = { id: 'p1', name: 'Proj' } as ProjectData;
const feature = {
  id: 'f1', projectId: 'p1', name: 'Login', createdAt: '', updatedAt: '',
  latestVersion: { id: 'd1', versionNumber: 1, title: 'BRD', createdAt: '' },
  versions: [{ id: 'd1', versionNumber: 1, title: 'BRD', createdAt: '' }]
} as FeatureData;

const baseRun: PipelineRunData = {
  id: 'r1', projectId: 'p1', featureId: 'f1', featureName: 'Login', documentId: 'd1',
  options: { approval: 'manual', locatorSource: 'discovery', regenerate: false, aiAssertions: false },
  status: 'waiting', createdAt: '2026-11-17T10:00:00Z', message: '3 test cases are waiting for review.', aiSteps: ['test-cases'],
  steps: [
    { id: 'test-cases', name: 'Test cases', stage: '03-test-generation', usesAI: true, status: 'succeeded', attempts: 1, message: 'Generated 3 test cases. No locator file yet.' },
    { id: 'review', name: 'Review and approve', stage: '03-test-generation', usesAI: false, status: 'waiting', attempts: 1, waitingFor: 'approval' },
    { id: 'locators', name: 'Find locators and login', stage: '02-locator-registry', usesAI: false, status: 'pending', attempts: 0 },
    { id: 'scripts', name: 'Playwright scripts', stage: '04-script-generation', usesAI: false, status: 'pending', attempts: 0 },
    { id: 'execution', name: 'Run the tests', stage: '05-test-execution', usesAI: false, status: 'pending', attempts: 0 }
  ]
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getPipelineAgents).mockResolvedValue([]);
});

describe('PipelineScreen', () => {
  it('starts a run with the chosen options', async () => {
    vi.mocked(api.listPipelineRuns).mockResolvedValue([]);
    vi.mocked(api.startPipeline).mockResolvedValue({ ...baseRun, status: 'running' });
    render(<PipelineScreen project={project} features={[feature]} featureId="f1" onToast={vi.fn()} />);
    await waitFor(() => expect(api.listPipelineRuns).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText(/Approve the generated test cases automatically/));
    fireEvent.click(screen.getByRole('button', { name: /Run pipeline/ }));
    await waitFor(() => expect(api.startPipeline).toHaveBeenCalled());
    expect(vi.mocked(api.startPipeline).mock.calls[0][1]).toMatchObject({ documentId: 'd1', featureId: 'f1', options: { approval: 'auto', regenerate: false } });
  });

  it('shows the waiting step and lets the person approve', async () => {
    vi.mocked(api.listPipelineRuns).mockResolvedValue([baseRun]);
    vi.mocked(api.approvePipelineRun).mockResolvedValue({ ...baseRun, status: 'running' });
    render(<PipelineScreen project={project} features={[feature]} featureId="f1" onToast={vi.fn()} />);
    expect(await screen.findByText('3 test cases are waiting for review.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Approve all and continue/ }));
    await waitFor(() => expect(api.approvePipelineRun).toHaveBeenCalledWith('p1', 'r1'));
  });

  it('a run waiting for discovery sends the person to the Application screen and can continue', async () => {
    const waitingRun = {
        ...baseRun,
        message: 'Discovery found nothing yet. Check the URL and login on the Application screen, then continue.',
        steps: baseRun.steps.map((s) =>
          s.id === 'review' ? { ...s, status: 'succeeded' as const, waitingFor: undefined } : s.id === 'locators' ? { ...s, status: 'waiting' as const, waitingFor: 'locator-file' as const } : s
        )
    };
    vi.mocked(api.listPipelineRuns).mockResolvedValue([waitingRun]);
    vi.mocked(api.resumePipelineRun).mockResolvedValue(waitingRun);
    render(<PipelineScreen project={project} features={[feature]} featureId="f1" onToast={vi.fn()} />);
    expect(await screen.findByRole('button', { name: /Open Application/ })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /I added the URL and login, continue/ }));
    await waitFor(() => expect(api.resumePipelineRun).toHaveBeenCalledWith('p1', 'r1', { testEnvironmentConfirmed: false }));
    fireEvent.click(screen.getByRole('button', { name: /Continue without locators/ }));
    await waitFor(() => expect(api.resumePipelineRun).toHaveBeenCalledWith('p1', 'r1', { skipLocators: true }));
  });

  it('shows the verdict, the problems and where AI was used', async () => {
    vi.mocked(api.listPipelineRuns).mockResolvedValue([
      {
        ...baseRun,
        status: 'succeeded',
        message: undefined,
        steps: baseRun.steps.map((s) => ({ ...s, status: 'succeeded' as const })),
        result: {
          verdict: 'failed',
          totals: { cases: 4, passed: 3, failed: 1, blocked: 0 },
          problems: [{ stableCode: 'TC-2', title: 'Save visible', status: 'failed', error: 'element not found' }],
          reportUrl: '/report'
        }
      }
    ]);
    render(<PipelineScreen project={project} features={[feature]} featureId="f1" onToast={vi.fn()} />);
    expect(await screen.findByText('Some tests failed')).toBeTruthy();
    expect(screen.getByText(/TC-2/)).toBeTruthy();
    expect(screen.getByText(/AI was used in: test-cases/)).toBeTruthy();
    expect(screen.getByRole('link', { name: /Open the full report/ }).getAttribute('href')).toBe('/report');
  });

  it('shows the discovery output exactly as written, in a popup after the locator step', async () => {
    const run = { ...baseRun, steps: baseRun.steps.map((st) => (st.id === 'locators' ? { ...st, status: 'succeeded' as const } : st)) };
    vi.mocked(api.listPipelineRuns).mockResolvedValue([run]);
    vi.mocked(api.listEngineOutput).mockResolvedValue([{ file: 'a.json', url: 'https://a.test/sla', title: 'T', pageType: 'listing_table', schemaVersion: '1.2', elements: 76, states: 6, transitions: 5, bytes: 10 }]);
    vi.mocked(api.getEngineOutput).mockResolvedValue({ schema_version: '1.2', page: { url: 'https://a.test/sla' } });
    render(<PipelineScreen project={project} features={[feature]} featureId="f1" onToast={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'View locator output' }));
    await waitFor(() => expect(document.querySelector('pre')?.textContent).toContain('"schema_version": "1.2"'));
    expect(screen.getByText(/76 elements, 6 states, 5 transitions/)).toBeTruthy();
    expect(api.getEngineOutput).toHaveBeenCalledWith('p1', 'f1', 'a.json');
    expect(screen.queryByRole('button', { name: 'Summary JSON' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog', { name: 'Discovery output' })).toBeNull();
  });
});
