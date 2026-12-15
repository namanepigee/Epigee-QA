import { useEffect, useState } from 'react';
import { Download, Loader2 } from 'lucide-react';
import { api } from '../api';
import { FeatureData, TraceabilityData } from '../types';
import { navigate } from '../route';

export function TraceabilityView({ projectId, feature }: { projectId: string; feature: FeatureData }) {
  const [data, setData] = useState<TraceabilityData | null>(null);
  const [error, setError] = useState('');
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');
  const [rechecking, setRechecking] = useState(false);
  const [recheckMsg, setRecheckMsg] = useState('');

  useEffect(() => {
    let alive = true;
    setData(null);
    setError('');
    api
      .getTraceability(projectId, feature.id)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : 'Could not load the traceability matrix'));
    return () => {
      alive = false;
    };
  }, [projectId, feature.id]);

  const reload = () =>
    api.getTraceability(projectId, feature.id).then(setData).catch((e) => setError(e instanceof Error ? e.message : 'Could not reload'));

  const recheck = async () => {
    setRechecking(true);
    setRecheckMsg('');
    try {
      const r = await api.remapSteps(projectId, feature.id);
      setRecheckMsg(`Checked ${r.stepsChecked} unresolved steps: ${r.stepsResolved} matched now, ${r.casesNowReady} cases ready for automation.${r.skippedApproved ? ` ${r.skippedApproved} approved cases were left unchanged.` : ''}`);
      await reload();
    } catch (e) {
      setRecheckMsg(e instanceof Error ? e.message : 'Could not re-check the steps');
    } finally {
      setRechecking(false);
    }
  };

  const download = async () => {
    setExporting(true);
    setExportError('');
    try {
      const blob = await api.downloadStep4Package(projectId, feature.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${feature.name.replace(/\W+/g, '-').toLowerCase()}-test-package.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setExportError(e instanceof Error ? e.message : 'Could not create the Excel file');
    } finally {
      setExporting(false);
    }
  };

  if (error) return <div className="empty-state"><h3>Could not load</h3><p>{error}</p></div>;
  if (!data) return <div className="empty-state"><Loader2 size={20} className="animate-spin" /></div>;
  if (data.requirements.length === 0) {
    return (
      <div className="empty-state">
        <h3>No requirements yet</h3>
        <p>Generate test cases from a BRD and each requirement will be listed here with the cases that cover it.</p>
      </div>
    );
  }

  const { totals, gaps } = data;
  return (
    <div className="trace">
      <div className="trace-top">
        <p className="trace-summary">
          {totals.covered} of {totals.requirements} requirements covered by {totals.cases} test cases
          {totals.uncovered > 0 ? ` · ${totals.uncovered} without a test case` : ''}
          {totals.ambiguous > 0 ? ` · ${totals.ambiguous} unclear in the BRD` : ''}
        </p>
        <button type="button" className="btn-secondary" onClick={recheck} disabled={rechecking}>
          {rechecking ? <Loader2 size={15} className="animate-spin" /> : null} Re-check against the application
        </button>
        <button type="button" className="btn-secondary" onClick={download} disabled={exporting}>
          {exporting ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Download Excel package
        </button>
      </div>
      {recheckMsg && <p className="trace-note" role="status">{recheckMsg}</p>}
      {exportError && <p className="trace-note" role="alert">{exportError}</p>}

      <section className="card trace-card">
        <h2>Requirement coverage</h2>
        <table className="data-table">
          <thead>
            <tr><th>Requirement</th><th>Priority</th><th>Test cases</th></tr>
          </thead>
          <tbody>
            {data.requirements.map((r) => (
              <tr key={r.requirementCode}>
                <td>
                  <div className="tc-code">{r.requirementCode}</div>
                  <div>{r.summary}</div>
                  {r.isAmbiguous && <div className="trace-note">Unclear in the BRD{r.ambiguityNotes ? `: ${r.ambiguityNotes}` : ''}</div>}
                </td>
                <td>{r.priority}</td>
                <td>
                  {r.cases.length === 0 ? (
                    <span className="trace-none">No test case</span>
                  ) : (
                    r.cases.map((c) => (
                      <span key={c.stableCode} className="trace-chip" title={c.title}>{c.stableCode}</span>
                    ))
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card trace-card">
        <h2>Test data</h2>
        {data.testData.length === 0 ? (
          <p className="hint">No test data was saved with these cases.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr><th>Test case</th><th>Key</th><th>Value</th><th>Used in step</th></tr>
            </thead>
            <tbody>
              {data.testData.map((t, i) => (
                <tr key={`${t.stableCode}-${t.key}-${i}`}>
                  <td><span className="tc-code">{t.stableCode}</span></td>
                  <td>{t.key}</td>
                  <td>{t.value}</td>
                  <td>{t.usedInSteps.length ? t.usedInSteps.join(', ') : <span className="trace-none">not used by a step</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="card trace-card">
        <h2>Unresolved gaps</h2>
        {!gaps.registryUsed ? (
          <p className="hint">
            The application has not been discovered yet, so steps are not matched to its elements.{' '}
            <button type="button" className="link-btn" onClick={() => navigate({ name: 'connect', projectId, featureId: feature.id })}>Discover the application</button>{' '}
            and generate again to see which steps can’t be matched.
          </p>
        ) : gaps.unmappedSteps.length === 0 ? (
          <p className="hint">Every step that acts on the page is matched to an element found in the application.</p>
        ) : (
          <ul className="trace-gaps">
            {gaps.unmappedSteps.map((g) => (
              <li key={`${g.stableCode}-${g.stepNumber}`}>
                <strong>{g.stableCode}</strong> step {g.stepNumber} ({g.action}): {g.text || 'no description'}
                <span className="trace-note"> — {g.reason}</span>
              </li>
            ))}
          </ul>
        )}
        {(gaps.assumptions ?? []).length > 0 && (
          <>
            <h3 className="trace-sub">Assumptions the AI made</h3>
            <ul className="trace-gaps">
              {gaps.assumptions.map((a, i) => (
                <li key={`${a.stableCode}-${i}`}><strong>{a.stableCode}</strong> {a.text}</li>
              ))}
            </ul>
          </>
        )}
        {gaps.uncoveredRequirements.length > 0 && <p className="hint">Without a test case: {gaps.uncoveredRequirements.join(', ')}</p>}
      </section>
    </div>
  );
}
