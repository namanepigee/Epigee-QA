import { useEffect, useState } from 'react';
import { api } from '../api';
import { FeatureData, TraceabilityData } from '../types';

/** The test scenarios the AI listed from the BRD, and which test cases cover each one. */
export function ScenariosView({ projectId, feature }: { projectId: string; feature: FeatureData }) {
  const [data, setData] = useState<TraceabilityData | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    setData(null);
    setError('');
    api
      .getTraceability(projectId, feature.id)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e instanceof Error ? e.message : 'Could not load the test scenarios'));
    return () => {
      alive = false;
    };
  }, [projectId, feature.id]);

  if (error) return <p className="trace-note" role="alert">{error}</p>;
  if (!data) return <p className="hint">Loading test scenarios…</p>;

  const versions = data.scenarioVersions ?? [];
  if (versions.length === 0) {
    return (
      <div className="empty-state">
        <h3>No test scenarios saved yet</h3>
        <p>Scenarios are saved when test cases are generated. Generate the test cases for this feature again to see them here.</p>
      </div>
    );
  }

  return (
    <div className="trace">
      {versions.map((v) => {
        const covered = v.scenarios.filter((s) => s.cases.length > 0).length;
        return (
          <section className="card trace-card" key={v.documentId}>
            <h2>BRD version {v.versionNumber}</h2>
            <p className="scn-sum">{v.scenarios.length} scenarios · {covered} covered by a test case</p>
            <table className="data-table">
              <thead>
                <tr><th>Scenario</th><th>Type</th><th>What is tested</th><th>Requirement</th><th>Test cases</th></tr>
              </thead>
              <tbody>
                {v.scenarios.map((s) => (
                  <tr key={s.id}>
                    <td className="tc-code">{s.id}</td>
                    <td>{s.kind}</td>
                    <td>{s.statement}</td>
                    <td>{s.requirementCode}</td>
                    <td>
                      {s.cases.length === 0 ? (
                        <span className="scn-miss">No test case</span>
                      ) : (
                        s.cases.map((c) => (
                          <span key={c.stableCode} className="trace-chip" title={c.title}>{c.stableCode}</span>
                        ))
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        );
      })}
    </div>
  );
}
