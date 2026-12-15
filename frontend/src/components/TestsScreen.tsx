import React, { useEffect, useState } from 'react';
import { AlertTriangle, Download, FilePlus2, Play, Loader2 } from 'lucide-react';
import { api } from '../api';
import { FeatureData, ProjectData, TestCaseData, TestStepData } from '../types';
import { navigate } from '../route';
import { VersionHistory } from './VersionHistory';
import { ScenariosView } from './ScenariosView';
import { TraceabilityView } from './TraceabilityView';
import { FeatureTabs } from './FeatureTabs';
import { ConflictsModal } from './ConflictsModal';
import { CoverageMatrixView } from './CoverageMatrixView';
import { SourceChips } from './SourceChips';

interface TestsScreenProps {
  project: ProjectData;
  features: FeatureData[];
  featureId?: string;
  documentId?: string;
  tab?: 'history' | 'trace' | 'scenarios' | 'coverage' | 'conflicts';
  refreshKey: number;
  onOpen: (tc: TestCaseData) => void;
  onEdit: (tc: TestCaseData) => void;
  onApprove: (id: string) => Promise<void>;
  onApproveAll: (scope: { featureId?: string; documentId?: string }) => Promise<void>;
  onExport: (scope: { featureId?: string; documentId?: string }) => void;
  onGenerate: (documentId: string, mode?: 'auto' | 'full') => Promise<void>;
}

const LIMIT = 50;
const isPlaceholder = (v?: string | null) => !v || /^pending execution$/i.test(v.trim());

export const TestsScreen: React.FC<TestsScreenProps> = ({
  project,
  features,
  featureId,
  documentId,
  tab,
  refreshKey,
  onOpen,
  onEdit,
  onApprove,
  onApproveAll,
  onExport,
  onGenerate,
}) => {
  const [generating, setGenerating] = useState(false);
  const [cases, setCases] = useState<TestCaseData[]>([]);
  const [total, setTotal] = useState(0);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [debounced, setDebounced] = useState('');
  const [status, setStatus] = useState('ALL');
  const [priority, setPriority] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const [approvingAll, setApprovingAll] = useState(false);
  // conflicts between inputs (BRD vs screenshot, ...): the popup, how many are open, and a key that reloads lists after a decision
  const [conflictsOpen, setConflictsOpen] = useState(false);
  const [conflictCount, setConflictCount] = useState({ open: 0, resolved: 0 });
  const [decisionKey, setDecisionKey] = useState(0);

  const feature = features.find((f) => f.id === featureId);
  const version = feature?.versions?.find((v) => v.id === documentId);
  // A BRD version that was saved but has no requirements yet never finished generating
  const target = version ?? feature?.latestVersion ?? null;
  // nothing generated yet: no requirements, or the feature still has no test cases at all (e.g. an earlier run failed)
  const needsGeneration = !!target && ((target._count?.requirements ?? 0) === 0 || (!documentId && !!feature && (feature._count?.testCases ?? 0) === 0));
  const [generatingId, setGeneratingId] = useState<string | null>(null);
  const generate = async (id: string, mode: 'auto' | 'full' = 'auto') => {
    setGenerating(true);
    setGeneratingId(id);
    try {
      await onGenerate(id, mode);
    } finally {
      setGenerating(false);
      setGeneratingId(null);
    }
  };
  const showHistory = !!feature && tab === 'history';
  const showTrace = !!feature && tab === 'trace';
  const showScenarios = !!feature && tab === 'scenarios';
  const showCoverage = !!feature && tab === 'coverage';
  const showConflictsTab = !!feature && tab === 'conflicts';
  // the Conflicts tab opens the side-by-side popup; closing it returns to the list
  useEffect(() => {
    if (showConflictsTab) setConflictsOpen(true);
  }, [showConflictsTab]);
  const multiVersion = (feature?.versions?.length ?? 0) > 1;

  useEffect(() => {
    const t = setTimeout(() => setDebounced(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    setPage(1);
    setConfirmAll(false);
  }, [debounced, status, priority, documentId, featureId]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getTestCases({
        projectId: project.id,
        featureId,
        documentId,
        status,
        priority,
        search: debounced,
        page,
        limit: LIMIT,
        sortBy: 'stableCode',
        sortOrder: 'asc'
      })
      .then((res) => {
        if (!active) return;
        setCases(res.testCases);
        setTotal(res.pagination.total);
        setCounts(res.statusCounts ?? {});
      })
      .catch((err) => active && setError(err instanceof Error ? err.message : 'Could not load test cases'))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [project.id, featureId, documentId, status, priority, debounced, page, refreshKey, decisionKey]);

  useEffect(() => {
    let active = true;
    api
      .getConflicts(project.id, { featureId, documentId })
      .then((d) => active && setConflictCount({ open: d.open, resolved: d.resolved }))
      .catch(() => active && setConflictCount({ open: 0, resolved: 0 }));
    return () => {
      active = false;
    };
  }, [project.id, featureId, documentId, refreshKey, decisionKey]);

  const pages = Math.max(1, Math.ceil(total / LIMIT));
  // replaced (deprecated) and archived cases are history: the total is the live set, and they are counted next to it
  const retired = (counts.DEPRECATED ?? 0) + (counts.ARCHIVED ?? 0);
  const scopeTotal = Object.values(counts).reduce((a, b) => a + b, 0) - retired;
  const pending = (counts.DRAFT ?? 0) + (counts.REVIEWED ?? 0);
  const noContentYet = features.length === 0;
  const title = feature ? feature.name : 'All test cases';

  const setFeature = (id?: string) => navigate({ name: 'tests', projectId: project.id, featureId: id });
  const setVersion = (id?: string) => navigate({ name: 'tests', projectId: project.id, featureId, documentId: id });

  return (
    <div className={`page wide ${noContentYet ? '' : 'fill'}`}>
      <div className="page-header">
        <div>
          <h1>{title}</h1>
          <p>
            {feature
              ? `${feature.versions?.length ?? 0} BRD version${(feature.versions?.length ?? 0) === 1 ? '' : 's'} · latest v${feature.latestVersion?.versionNumber ?? '–'}`
              : `Everything generated for ${project.name}.`}
          </p>
        </div>
        <div className="page-actions">
          {scopeTotal > 0 && (
            <button type="button" className="btn-secondary" onClick={() => onExport({ featureId, documentId })}>
              <Download size={15} /> Test definitions (JSON)
            </button>
          )}
          <button
            type="button"
            className="btn-primary"
            onClick={() => navigate({ name: 'ingest', projectId: project.id, featureId })}
          >
            <FilePlus2 size={15} /> {feature ? 'New version' : 'Add BRD'}
          </button>
        </div>
      </div>

      {feature && (
        <FeatureTabs project={project} feature={feature} active={showHistory ? 'history' : showTrace ? 'trace' : showScenarios ? 'scenarios' : showCoverage ? 'coverage' : showConflictsTab ? 'conflicts' : 'cases'} />
      )}

      {showHistory && feature ? (
        <VersionHistory projectId={project.id} feature={feature} generatingId={generatingId} onGenerate={generate} />
      ) : showScenarios && feature ? (
        <ScenariosView projectId={project.id} feature={feature} />
      ) : showCoverage && feature ? (
        <CoverageMatrixView
          projectId={project.id}
          feature={feature}
          documentId={documentId}
          refreshKey={refreshKey + decisionKey}
          onOpenConflicts={() => setConflictsOpen(true)}
        />
      ) : showTrace && feature ? (
        <TraceabilityView projectId={project.id} feature={feature} />
      ) : noContentYet ? (
        <div className="empty-state">
          <h3>No test cases yet</h3>
          <p>Upload a BRD and we’ll write the test cases. You can review, edit and approve them here.</p>
          <button type="button" className="btn-primary" onClick={() => navigate({ name: 'ingest', projectId: project.id })}>
            <FilePlus2 size={15} /> Add your first BRD
          </button>
        </div>
      ) : (
        <>
          {needsGeneration && target && (
            <div className="version-banner" role="status">
              {generating ? (
                <span className="progress-line">
                  <Loader2 size={16} className="animate-spin" /> Writing test cases for v{target.versionNumber}. This can take a few minutes.
                </span>
              ) : (
                <>
                  <span>
                    <span className="v">v{target.versionNumber}</span> is saved, but its test cases haven’t been generated yet.
                  </span>
                  <button type="button" className="btn-primary btn-sm" onClick={() => generate(target.id)}>
                    Generate test cases
                  </button>
                </>
              )}
            </div>
          )}

          {conflictCount.open > 0 && (
            <div className="version-banner warn" role="status">
              <span>
                <AlertTriangle size={15} className="banner-icon" />
                <strong>{conflictCount.open} conflict{conflictCount.open === 1 ? '' : 's'}</strong> between your inputs (for example the BRD and a screenshot). Both versions are in the list; choose which one to keep.
              </span>
              <button type="button" className="btn-primary btn-sm" onClick={() => setConflictsOpen(true)}>
                Review conflicts
              </button>
            </div>
          )}

          {(counts.APPROVED ?? 0) > 0 && (
            <div className="version-banner next-step" role="status">
              <span>
                <strong>{counts.APPROVED} approved</strong> test case{counts.APPROVED === 1 ? '' : 's'} ready. Next: run them against your application.
              </span>
              <button
                type="button"
                className="btn-primary btn-sm"
                onClick={() => navigate({ name: 'results', projectId: project.id, featureId })}
              >
                <Play size={14} /> Run tests
              </button>
            </div>
          )}

          <div className="summary-strip">
            <div className="stat">
              <strong>{scopeTotal}</strong> total
            </div>
            <div className="stat">
              <strong>{counts.DRAFT ?? 0}</strong> draft
            </div>
            <div className="stat">
              <strong>{counts.REVIEWED ?? 0}</strong> reviewed
            </div>
            <div className="stat ok">
              <strong>{counts.APPROVED ?? 0}</strong> approved
            </div>
            {conflictCount.open === 0 && conflictCount.resolved > 0 && (
              <button type="button" className="link-btn" onClick={() => setConflictsOpen(true)}>
                {conflictCount.resolved} decided conflict{conflictCount.resolved === 1 ? '' : 's'}
              </button>
            )}
            {retired > 0 && (
              <div className="stat" title="Replaced by a newer generation. Choose the Deprecated status to see them.">
                <strong>{retired}</strong> deprecated
              </div>
            )}
          </div>

          {version && (
            <div className="version-banner">
              <span>
                Showing cases from <span className="v">v{version.versionNumber}</span>
                {version.changeNote ? ` — ${version.changeNote}` : ''}
              </span>
              <span style={{ display: 'flex', gap: '0.9rem' }}>
                {!needsGeneration && (
                  <button type="button" className="link-btn" disabled={generating} onClick={() => generate(version.id)}>
                    {generating ? 'Re-generating…' : 'Re-generate'}
                  </button>
                )}
                <button type="button" className="link-btn" onClick={() => setVersion(undefined)}>
                  Show all versions
                </button>
              </span>
            </div>
          )}

          {feature && (
            <div className="toolbar" role="group" aria-label="Sources and coverage">
              <button type="button" className="btn-secondary btn-sm" onClick={() => setConflictsOpen(true)}>
                <AlertTriangle size={14} /> Conflicts
                <span className="tab-count">{conflictCount.open}</span>
              </button>
              <button
                type="button"
                className="btn-secondary btn-sm"
                onClick={() => navigate({ name: 'tests', projectId: project.id, featureId: feature.id, tab: 'coverage' })}
              >
                Coverage matrix
              </button>
            </div>
          )}

          <div className="toolbar">
            <input
              className="text-input"
              placeholder="Search by ID or title"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Search test cases"
            />
            <select className="select-input" value={featureId ?? ''} onChange={(e) => setFeature(e.target.value || undefined)} aria-label="Feature">
              <option value="">All features</option>
              {features.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
            <select className="select-input" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="ALL">Any status</option>
              <option value="DRAFT">Draft</option>
              <option value="REVIEWED">Reviewed</option>
              <option value="APPROVED">Approved</option>
              <option value="DEPRECATED">Deprecated</option>
            </select>
            <select className="select-input" value={priority} onChange={(e) => setPriority(e.target.value)} aria-label="Priority">
              <option value="ALL">Any priority</option>
              <option value="P0">P0</option>
              <option value="P1">P1</option>
              <option value="P2">P2</option>
              <option value="P3">P3</option>
            </select>
            {(search || status !== 'ALL' || priority !== 'ALL' || featureId || documentId) && (
              <button
                type="button"
                className="link-btn"
                onClick={() => {
                  setSearch('');
                  setStatus('ALL');
                  setPriority('ALL');
                  navigate({ name: 'tests', projectId: project.id });
                }}
              >
                Clear filters
              </button>
            )}
            <span className="spacer" />
            {pending > 0 && (
              <div className="bulk-bar">
                {confirmAll ? (
                  <>
                    <span className="hint">Approve {pending} pending test cases?</span>
                    <button
                      type="button"
                      className="btn-success btn-sm"
                      disabled={approvingAll}
                      onClick={async () => {
                        setApprovingAll(true);
                        try {
                          await onApproveAll({ featureId, documentId });
                        } finally {
                          setApprovingAll(false);
                          setConfirmAll(false);
                        }
                      }}
                    >
                      {approvingAll ? 'Approving…' : 'Yes, approve'}
                    </button>
                    <button type="button" className="btn-secondary btn-sm" onClick={() => setConfirmAll(false)}>
                      Cancel
                    </button>
                  </>
                ) : (
                  <button type="button" className="btn-success" onClick={() => setConfirmAll(true)}>
                    Approve all ({pending})
                  </button>
                )}
              </div>
            )}
          </div>

          {error && <div className="alert-error">{error}</div>}

          {!loading && !error && cases.length === 0 ? (
            <div className="empty-state">
              <h3>No matching test cases</h3>
              <p>Nothing fits these filters. Clear a filter or search term to see more.</p>
            </div>
          ) : (
            <div className="table-container" style={{ opacity: loading ? 0.6 : 1 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="col-id">TC ID</th>
                    <th className="col-desc">Description &amp; pre-conditions</th>
                    <th className="col-steps">Test steps</th>
                    <th className="col-data">Test data</th>
                    <th className="col-exp">Expected result</th>
                    <th className="col-act">Actual result</th>
                    <th className="col-status">Status &amp; priority</th>
                  </tr>
                </thead>
                <tbody>
                  {cases.map((tc) => (
                    <tr key={tc.id}>
                      <td>
                        <div className="tc-code">{tc.stableCode}</div>
                        <span className="type-chip">{tc.type}</span>
                        <SourceChips sources={tc.sources} />
                        {(tc.conflictIds ?? []).length > 0 && (
                          <button type="button" className="ver-chip warn conflict-chip" title="This case is one version of a conflict between inputs" onClick={() => setConflictsOpen(true)}>
                            Conflict {(tc.conflictIds ?? []).join(', ')}
                          </button>
                        )}
                        {multiVersion && tc.introducedInVersion ? <span className="ver-chip" title="BRD version this case came from">v{tc.introducedInVersion}</span> : null}
                        {tc.tags?.includes('needs-review') && <span className="ver-chip warn" title={tc.statusReasoning ?? ''}>Review</span>}
                      </td>
                      <td>
                        <div className="tc-title" onClick={() => onOpen(tc)}>
                          {tc.title}
                        </div>
                        {tc.description && <div className="tc-sub">{tc.description}</div>}
                        {tc.preConditions.length > 0 && (
                          <>
                            <div className="pre-label">Pre-conditions</div>
                            <ul className="tc-list">
                              {tc.preConditions.map((p, i) => (
                                <li key={i}>{p}</li>
                              ))}
                            </ul>
                          </>
                        )}
                      </td>
                      <td>
                        <ol className="steps-ol">
                          {tc.steps.map((s) => (
                            <li key={s.stepNumber}>
                              <span className="n">{s.stepNumber}.</span>
                              <span>
                                <span className="act">{s.action}</span>
                                {s.description || s.expectedResult}
                                <StepTarget step={s} />
                              </span>
                            </li>
                          ))}
                        </ol>
                      </td>
                      <td>
                        {(tc.testData ?? []).length === 0 ? (
                          <span className="cell-pending">—</span>
                        ) : (
                          <div className="kv">
                            {(tc.testData ?? []).map((d, i) => (
                              <div className="item" key={i}>
                                <span className="k">{d.key}</span>
                                <span className="val">{d.isMasked ? '••••••' : d.value}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </td>
                      <td>{tc.expectedResult || <span className="cell-pending">—</span>}</td>
                      <td>{isPlaceholder(tc.actualResult) ? <span className="cell-pending">Not run</span> : tc.actualResult}</td>
                      <td>
                        <div className="status-cell">
                          <div className="badges">
                            <span className={`badge-status ${tc.status}`}>{tc.status.charAt(0) + tc.status.slice(1).toLowerCase()}</span>
                            <span className={`badge-priority ${tc.priority}`}>{tc.priority}</span>
                          </div>
                          <div className="row-actions">
                            {tc.status !== 'APPROVED' && (
                              <button type="button" className="btn-success btn-sm" onClick={() => onApprove(tc.id)}>
                                Approve
                              </button>
                            )}
                            <button type="button" className="btn-secondary btn-sm" onClick={() => onEdit(tc)}>
                              Edit
                            </button>
                            <button type="button" className="btn-ghost btn-sm" onClick={() => onOpen(tc)}>
                              Details
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {total > LIMIT && (
            <div className="pager">
              <span>
                Page {page} of {pages} · {total} test cases
              </span>
              <div className="btns">
                <button type="button" className="btn-secondary btn-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </button>
                <button type="button" className="btn-secondary btn-sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                  Next
                </button>
              </div>
            </div>
          )}
        </>
      )}

      {conflictsOpen && (
        <ConflictsModal
          projectId={project.id}
          featureId={featureId}
          documentId={documentId}
          onClose={() => {
            setConflictsOpen(false);
            if (showConflictsTab && feature) navigate({ name: 'tests', projectId: project.id, featureId: feature.id });
          }}
          onChanged={() => setDecisionKey((k) => k + 1)}
        />
      )}
    </div>
  );
};

const ELEMENT_ACTIONS = new Set(['click', 'fill', 'select', 'check', 'uncheck', 'hover', 'press', 'upload']);

/** Shows what a step is tied to: the matched screen element, "Not matched", or the expected check. */
function StepTarget({ step }: { step: TestStepData }) {
  const unmapped = step.locator?.description?.startsWith('UNMAPPED');
  const mapped = !!step.locator && !unmapped && !step.requiresDiscovery;
  if (step.action === 'assert' && step.expectedResult) {
    return <span className="step-expect">Expect: {step.expectedResult}</span>;
  }
  if (mapped && step.locator?.description) {
    return <span className="step-target ok" title={`${step.locator.strategy}: ${step.locator.value}`}>{step.locator.description}</span>;
  }
  if (ELEMENT_ACTIONS.has(step.action) && (unmapped || step.requiresDiscovery)) {
    return <span className="step-target miss" title="No matching element found in the application yet">Not matched</span>;
  }
  return null;
}
