import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { api } from '../api';
import { CoverageMatrixData, FeatureData, MatrixStatus } from '../types';

export const STATUS_LABEL: Record<MatrixStatus, string> = {
  COVERED: 'Covered',
  CONFLICT: 'Conflict',
  NOT_IN_DOCUMENT: 'Not in BRD / manual',
  NOT_VISIBLE_IN_SCREENSHOTS: 'Not visible in screenshots',
  NOT_COVERED: 'No test case'
};
const STATUS_CLASS: Record<MatrixStatus, string> = {
  COVERED: 'ok',
  CONFLICT: 'warn',
  NOT_IN_DOCUMENT: 'warn',
  NOT_VISIBLE_IN_SCREENSHOTS: 'info',
  NOT_COVERED: 'bad'
};
const ORDER: MatrixStatus[] = ['CONFLICT', 'NOT_IN_DOCUMENT', 'NOT_VISIBLE_IN_SCREENSHOTS', 'NOT_COVERED', 'COVERED'];

interface Props {
  projectId: string;
  feature: FeatureData;
  documentId?: string;
  refreshKey?: number;
  onOpenConflicts?: () => void;
}

/** What the person uploaded (BRD / manual, screenshots, DB schema, use cases) against the test cases written from it. */
export const CoverageMatrixView: React.FC<Props> = ({ projectId, feature, documentId, refreshKey = 0, onOpenConflicts }) => {
  const [data, setData] = useState<CoverageMatrixData | null>(null);
  const [error, setError] = useState('');
  const [q, setQ] = useState('');

  useEffect(() => {
    let alive = true;
    setError('');
    api
      .getCoverageMatrix(projectId, { featureId: feature.id, documentId })
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : 'Could not load the coverage matrix'));
    return () => {
      alive = false;
    };
  }, [projectId, feature.id, documentId, refreshKey]);

  if (error) return <div className="alert-error" role="alert">{error}</div>;
  if (!data) return <div className="empty-state"><Loader2 size={20} className="animate-spin" aria-label="Loading" /></div>;
  if (data.rows.length === 0) {
    return (
      <div className="empty-state">
        <h3>No coverage to show yet</h3>
        <p>Generate test cases from a BRD and each scenario will be listed here with the inputs it comes from.</p>
      </div>
    );
  }

  const provided = data.inputs.filter((i) => i.provided).map((i) => i.key);
  const missing = data.inputs.filter((i) => !i.provided).map((i) => i.key);
  const { summary } = data;
  const needle = q.trim().toLowerCase();
  const cases = (data.cases ?? []).filter((c) => !needle || `${c.stableCode} ${c.title}`.toLowerCase().includes(needle));
  const noSource = (data.cases ?? []).filter((c) => c.sources.length === 0).length;
  const uncovered = data.rows.filter((r) => r.status === 'NOT_COVERED');

  return (
    <div className="trace">
      <div className="trace-top">
        <p className="trace-summary">
          BRD version {data.versionNumber}: {summary.rows} {data.granularity === 'scenario' ? 'scenarios' : 'requirements'} · {summary.cases} test cases
          {summary.conflicts.open > 0 ? ` · ${summary.conflicts.open} open conflict${summary.conflicts.open === 1 ? '' : 's'}` : ''}
        </p>
        {summary.conflicts.open > 0 && onOpenConflicts && (
          <button type="button" className="btn-secondary" onClick={onOpenConflicts}>Review conflicts</button>
        )}
      </div>

      <section className="card trace-card" aria-label="Summary">
        <h2>Where the test cases come from</h2>
        <div className="mx-sources">
          {summary.bySource.map((b) => (
            <span key={b.sources.join('+')} className="mx-combo">
              <strong>{b.count}</strong> from {b.sources.length ? b.sources.join(' + ') : 'no source'}{b.sources.length === 1 ? ' only' : ''}
            </span>
          ))}
        </div>
        <div className="mx-status-row">
          {ORDER.filter((s) => summary.byStatus[s] > 0).map((s) => (
            <span key={s} className={`mx-pill ${STATUS_CLASS[s]}`}><strong>{summary.byStatus[s]}</strong> {STATUS_LABEL[s]}</span>
          ))}
        </div>
        {missing.length > 0 && <p className="hint">Not uploaded: {missing.join(', ')}. Add them in a new version to get test cases from them too.</p>}
        {summary.unassignedCases.length > 0 && (
          <p className="hint">{summary.unassignedCases.length} test case{summary.unassignedCases.length === 1 ? '' : 's'} not tied to a scenario: {summary.unassignedCases.join(', ')}</p>
        )}
      </section>

      <section className="card trace-card">
        <div className="mx-head">
          <h2>Test cases and where each comes from</h2>
          <input className="select-input" placeholder="Search test case" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search test cases" />
        </div>
        <div className="table-container">
          <table className="data-table mx-table">
            <thead>
              <tr>
                <th>Test case</th>
                {provided.map((p) => (
                  <th key={p} className="mx-col">{p}</th>
                ))}
                <th>Requirement</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Conflict</th>
              </tr>
            </thead>
            <tbody>
              {cases.map((c) => (
                <tr key={c.stableCode}>
                  <td>
                    <div className="tc-code">{c.stableCode}</div>
                    <div>{c.title}</div>
                  </td>
                  {provided.map((p) => (
                    <td key={p} className="mx-col" aria-label={`${p}: ${c.from[p] ? 'yes' : 'no'}`}>
                      <span className={`mx-pill ${c.from[p] ? 'ok' : ''}`}>{c.from[p] ? 'Yes' : 'No'}</span>
                    </td>
                  ))}
                  <td>{c.requirementCodes.length ? c.requirementCodes.map((r) => <span key={r} className="trace-chip">{r}</span>) : <span className="trace-none">–</span>}</td>
                  <td>{c.priority || '–'}</td>
                  <td>{c.status || '–'}</td>
                  <td>{c.conflictIds.length ? <span className={`mx-pill ${c.openConflict ? 'warn' : 'ok'}`}>{c.conflictIds.join(', ')}{c.openConflict ? ' (open)' : ''}</span> : <span className="trace-none">–</span>}</td>
                </tr>
              ))}
              {cases.length === 0 && (
                <tr><td colSpan={provided.length + 5} className="trace-none">No test cases match.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {noSource > 0 && <p className="hint">{noSource} test case{noSource === 1 ? ' has' : 's have'} no source recorded, so every input shows No for {noSource === 1 ? 'it' : 'them'}.</p>}
        {uncovered.length > 0 && (
          <p className="hint">Not covered by any test case ({uncovered.length}): {uncovered.map((r) => `${r.id} ${r.label}`).join(' · ')}</p>
        )}
      </section>
    </div>
  );
};
