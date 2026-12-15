/** @vitest-environment jsdom */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react';
import { ConflictsModal } from '../src/components/ConflictsModal';
import { CoverageMatrixView } from '../src/components/CoverageMatrixView';
import { TestsScreen } from '../src/components/TestsScreen';
import { api } from '../src/api';
import type { ConflictData, CoverageMatrixData, FeatureData, ProjectData, TestCaseData } from '../src/types';

vi.mock('../src/api', () => ({
  api: {
    getConflicts: vi.fn(),
    resolveConflict: vi.fn(),
    getCoverageMatrix: vi.fn(),
    getTestCases: vi.fn()
  }
}));
const mocked = vi.mocked(api);

const caseOf = (id: string, title: string, side: 'document' | 'other', sources: ConflictData['cases'][0]['sources']): ConflictData['cases'][0] => ({
  id, stableCode: `TC-${id}`, title, description: '', priority: 'P1', status: 'DRAFT', sources, side, expectedResult: `${title} works`, steps: [], dropped: false
});
const conflict = (over: Partial<ConflictData> = {}): ConflictData => ({
  id: 'C-01', item: 'Close control', documentSource: 'BRD', documentSays: 'A button labelled Close', otherSource: 'Screenshot', otherSays: 'An X icon with no label',
  status: 'OPEN', documentId: 'd1', versionNumber: 2,
  cases: [caseOf('1', 'Close button is shown', 'document', ['BRD']), caseOf('2', 'X icon is shown', 'other', ['Screenshot'])], ...over
});

describe('ConflictsModal', () => {
  beforeEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('shows both versions side by side with their test cases', async () => {
    mocked.getConflicts.mockResolvedValue({ conflicts: [conflict()], open: 1, resolved: 0 });
    render(<ConflictsModal projectId="p1" featureId="f1" onClose={() => {}} onChanged={() => {}} />);
    const card = await screen.findByRole('region', { name: 'Conflict C-01' });
    expect(within(card).getByText('BRD says')).toBeTruthy();
    expect(within(card).getByText('Screenshot shows')).toBeTruthy();
    expect(within(card).getByText('A button labelled Close')).toBeTruthy();
    expect(within(card).getByText('An X icon with no label')).toBeTruthy();
    expect(within(card).getByText('Close button is shown')).toBeTruthy();
    expect(within(card).getByText('X icon is shown')).toBeTruthy();
    expect(mocked.getConflicts).toHaveBeenCalledWith('p1', { featureId: 'f1', documentId: undefined });
  });

  it('saves the decision, marks the winner and tells the screen behind it', async () => {
    const onChanged = vi.fn();
    mocked.getConflicts.mockResolvedValue({ conflicts: [conflict()], open: 1, resolved: 0 });
    mocked.resolveConflict.mockResolvedValue(
      conflict({
        status: 'RESOLVED', decision: 'DOCUMENT',
        cases: [caseOf('1', 'Close button is shown', 'document', ['BRD']), { ...caseOf('2', 'X icon is shown', 'other', ['Screenshot']), dropped: true, status: 'DEPRECATED' }]
      })
    );
    render(<ConflictsModal projectId="p1" onClose={() => {}} onChanged={onChanged} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Keep the BRD version' }));
    await waitFor(() => expect(mocked.resolveConflict).toHaveBeenCalledWith('d1', 'C-01', 'DOCUMENT'));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    // an open filter hides it once decided; "All" shows the outcome and the undo
    fireEvent.click(screen.getByRole('button', { name: /^All/ }));
    expect(await screen.findByText('Kept')).toBeTruthy();
    expect(screen.getByText('Dropped')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Undo decision/ })).toBeTruthy();
  });

  it('undoes a decision', async () => {
    mocked.getConflicts.mockResolvedValue({ conflicts: [conflict({ status: 'RESOLVED', decision: 'OTHER' })], open: 0, resolved: 1 });
    mocked.resolveConflict.mockResolvedValue(conflict());
    render(<ConflictsModal projectId="p1" onClose={() => {}} onChanged={() => {}} />);
    fireEvent.click(await screen.findByRole('button', { name: /Undo decision/ }));
    await waitFor(() => expect(mocked.resolveConflict).toHaveBeenCalledWith('d1', 'C-01', 'REOPEN'));
  });

  it('says so when nothing conflicts, shows errors, and closes with Escape', async () => {
    const onClose = vi.fn();
    mocked.getConflicts.mockResolvedValue({ conflicts: [], open: 0, resolved: 0 });
    const { unmount } = render(<ConflictsModal projectId="p1" onClose={onClose} onChanged={() => {}} />);
    expect(await screen.findByText('Your inputs agree with each other.')).toBeTruthy();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalled();
    unmount();
    mocked.getConflicts.mockRejectedValue(new Error('Server down'));
    render(<ConflictsModal projectId="p1" onClose={() => {}} onChanged={() => {}} />);
    expect((await screen.findByRole('alert')).textContent).toContain('Server down');
  });
});

const matrix = (over: Partial<CoverageMatrixData> = {}): CoverageMatrixData => ({
  documentId: 'd1', versionNumber: 1, granularity: 'scenario',
  inputs: [{ key: 'BRD', provided: true }, { key: 'User manual', provided: false }, { key: 'Screenshot', provided: true }, { key: 'DB schema', provided: false }, { key: 'Use case', provided: false }],
  rows: [
    { id: 'I-01', label: 'Login button exists', kind: 'ui', requirementCode: 'REQ-1', counts: { BRD: 1, Screenshot: 1 }, caseCodes: ['TC-1'], conflictIds: [], status: 'COVERED', note: '' },
    { id: 'I-02', label: 'Close control', kind: 'ui', requirementCode: 'REQ-1', counts: { BRD: 1, Screenshot: 1 }, caseCodes: ['TC-2', 'TC-3'], conflictIds: ['C-01'], status: 'CONFLICT', note: 'Two inputs disagree about this and no one has decided yet.' },
    { id: 'I-03', label: 'Audit log is written', kind: 'audit', requirementCode: 'REQ-1', counts: { BRD: 1, Screenshot: 0 }, caseCodes: ['TC-4'], conflictIds: [], status: 'NOT_VISIBLE_IN_SCREENSHOTS', note: 'The BRD / user manual describes it, but none of the provided screenshots shows it.' },
    { id: 'I-04', label: 'Promo code field', kind: 'ui', requirementCode: 'REQ-1', counts: { BRD: 0, Screenshot: 1 }, caseCodes: ['TC-5'], conflictIds: [], status: 'NOT_IN_DOCUMENT', note: 'Found only in the other inputs. The BRD / user manual does not mention it.' }
  ],
  summary: {
    rows: 4, cases: 5, unassignedCases: [], byStatus: { COVERED: 1, CONFLICT: 1, NOT_IN_DOCUMENT: 1, NOT_VISIBLE_IN_SCREENSHOTS: 1, NOT_COVERED: 0 },
    bySource: [{ sources: ['BRD'], count: 2 }, { sources: ['Screenshot'], count: 2 }, { sources: ['BRD', 'Screenshot'], count: 1 }], conflicts: { open: 1, resolved: 0 }
  },
  ...over
});
const feature = { id: 'f1', projectId: 'p1', name: 'Login' } as FeatureData;

describe('CoverageMatrixView', () => {
  beforeEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('has a column for every uploaded input and flags what is missing on either side', async () => {
    mocked.getCoverageMatrix.mockResolvedValue(matrix());
    const onOpen = vi.fn();
    render(<CoverageMatrixView projectId="p1" feature={feature} onOpenConflicts={onOpen} />);
    const table = await screen.findByRole('table');
    const headers = within(table).getAllByRole('columnheader').map((h) => h.textContent);
    expect(headers).toEqual(['Scenario', 'BRD', 'Screenshot', 'Test cases', 'Status']); // only what was uploaded
    expect(within(table).getByText('Not in BRD / manual')).toBeTruthy();
    expect(within(table).getByText('Not visible in screenshots')).toBeTruthy();
    expect(within(table).getByText('Conflict')).toBeTruthy();
    expect(screen.getByText(/Not uploaded: User manual, DB schema, Use case/)).toBeTruthy();
    expect(screen.getByText(/from BRD \+ Screenshot/)).toBeTruthy();
    expect(screen.getByText(/1 open conflict/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Review conflicts' }));
    expect(onOpen).toHaveBeenCalled();
  });

  it('filters by status and handles the empty and error cases', async () => {
    mocked.getCoverageMatrix.mockResolvedValue(matrix());
    render(<CoverageMatrixView projectId="p1" feature={feature} />);
    const table = await screen.findByRole('table');
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'NOT_IN_DOCUMENT' } });
    expect(within(table).queryByText('Login button exists')).toBeNull();
    expect(within(table).getByText('Promo code field')).toBeTruthy();
    cleanup();

    mocked.getCoverageMatrix.mockResolvedValue(matrix({ rows: [], documentId: null }));
    render(<CoverageMatrixView projectId="p1" feature={feature} />);
    expect(await screen.findByText('No coverage to show yet')).toBeTruthy();
    cleanup();

    mocked.getCoverageMatrix.mockRejectedValue(new Error('Boom'));
    render(<CoverageMatrixView projectId="p1" feature={feature} />);
    expect((await screen.findByRole('alert')).textContent).toContain('Boom');
  });
});

describe('Test cases screen: Source and conflicts', () => {
  const project = { id: 'p1', name: 'Bank' } as ProjectData;
  const tc = (over: Partial<TestCaseData>): TestCaseData => ({
    id: 't1', stableCode: 'TC-001', projectId: 'p1', featureId: 'f1', title: 'Login button is shown', type: 'UI', priority: 'P1', preConditions: [], postConditions: [],
    assumptions: [], status: 'DRAFT', tags: [], currentVersion: 1, createdAt: '', updatedAt: '', steps: [], automationReadiness: 'REQUIRES_DISCOVERY', ...over
  } as TestCaseData);
  const renderScreen = () =>
    render(
      <TestsScreen
        project={project}
        features={[{ ...feature, versions: [], _count: { documents: 1, testCases: 2 } } as FeatureData]}
        featureId="f1"
        refreshKey={0}
        onOpen={() => {}}
        onEdit={() => {}}
        onApprove={async () => {}}
        onApproveAll={async () => {}}
        onExport={() => {}}
        onGenerate={async () => {}}
      />
    );

  beforeEach(() => {
    cleanup();
    vi.clearAllMocks();
    mocked.getTestCases.mockResolvedValue({
      testCases: [tc({ sources: ['BRD', 'Screenshot'] }), tc({ id: 't2', stableCode: 'TC-002', title: 'Close button', sources: ['BRD'], conflictIds: ['C-01'] })],
      statusCounts: { DRAFT: 2 }, pagination: { page: 1, limit: 50, total: 2, totalPages: 1 }
    } as never);
  });

  it('shows the Source of every case and a banner that opens the conflicts pop-up', async () => {
    mocked.getConflicts.mockResolvedValue({ conflicts: [conflict()], open: 1, resolved: 0 });
    renderScreen();
    expect(await screen.findByText('Login button is shown')).toBeTruthy();
    expect(screen.getByLabelText('Source: BRD, Screenshot')).toBeTruthy();
    expect(screen.getByLabelText('Source: BRD')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Conflict C-01' })).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: 'Review conflicts' }));
    expect(await screen.findByRole('dialog', { name: /Conflicts between your inputs/ })).toBeTruthy();
    expect(await screen.findByText('A button labelled Close')).toBeTruthy();
  });

  it('shows no banner when nothing conflicts', async () => {
    mocked.getConflicts.mockResolvedValue({ conflicts: [], open: 0, resolved: 0 });
    renderScreen();
    await screen.findByText('Login button is shown');
    expect(screen.queryByRole('button', { name: 'Review conflicts' })).toBeNull();
  });
});
