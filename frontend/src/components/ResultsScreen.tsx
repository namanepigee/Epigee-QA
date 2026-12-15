import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CheckCircle2, CircleSlash, Download, Loader2, Play, Square, XCircle } from 'lucide-react';
import { api } from '../api';
import { FeatureData, ProjectData, RunData, RunSummaryData, TestCaseData, TraceabilityData } from '../types';
import { LoginCard } from './LoginCard';
import { FeatureTabs } from './FeatureTabs';

interface Props {
  project: ProjectData;
  features: FeatureData[];
  featureId?: string;
  onToast: (type: 'success' | 'error' | 'info', message: string) => void;
  /** opens a test case in the same detail window the Test cases tab uses */
  onOpenCase?: (tc: TestCaseData) => void;
}

type ReqResult = 'passed' | 'failed' | 'partial' | 'not-run';

/** one requirement's result from the results of its cases */
export const requirementResult = (codes: string[], byCode: Map<string, 'passed' | 'failed' | 'blocked'>): ReqResult => {
  const ran = codes.map((c) => byCode.get(c)).filter((s): s is 'passed' | 'failed' | 'blocked' => !!s);
  if (ran.length === 0) return 'not-run';
  if (ran.includes('failed')) return 'failed';
  if (ran.every((s) => s === 'passed') && ran.length === codes.length) return 'passed';
  return ran.some((s) => s === 'passed') ? 'partial' : 'not-run';
};

const seconds = (ms?: number) => (ms === undefined ? '' : ms >= 60000 ? `${(ms / 60000).toFixed(1)} min` : `${(ms / 1000).toFixed(1)} s`);
const elapsed = (iso?: string) => {
  if (!iso) return '0 s';
  const sec = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  return sec >= 60 ? `${Math.floor(sec / 60)} min ${sec % 60} s` : `${sec} s`;
};
const when = (iso: string) => new Date(iso).toLocaleString();
const Pill: React.FC<{ s: string }> = ({ s }) => <span className={`res-pill ${s}`}>{s.replace('-', ' ')}</span>;

export const ResultsScreen: React.FC<Props> = ({ project, features, featureId, onToast, onOpenCase }) => {
  const [runs, setRuns] = useState<RunSummaryData[]>([]);
  const [run, setRun] = useState<RunData | null>(null);
  const [trace, setTrace] = useState<TraceabilityData | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [loginReady, setLoginReady] = useState<boolean | null>(null);
  const timer = useRef<number | null>(null);
  const [filter, setFilter] = useState<'all' | 'passed' | 'failed' | 'blocked'>('all');
  const [, setTick] = useState(0);
  const [readiness, setReadiness] = useState<Awaited<ReturnType<typeof api.getReadiness>> | null>(null);
  useEffect(() => {
    if (!featureId) return;
    api.getReadiness(project.id, featureId).then(setReadiness).catch(() => setReadiness(null));
  }, [project.id, featureId, run?.id]);

  const loadRun = useCallback(async (id: string) => {
    const r = await api.getRun(project.id, id);
    setRun(r);
    return r;
  }, [project.id]);

  const refresh = useCallback(async () => {
    try {
      const [list, t] = await Promise.all([api.listRuns(project.id, featureId), api.getTraceability(project.id, featureId).catch(() => null)]);
      setRuns(list.runs);
      setTrace(t);
      if (list.runs[0]) await loadRun(list.runs[0].id);
      else setRun(null);
    } catch (e) {
      onToast('error', e instanceof Error ? e.message : 'Could not load the results');
    } finally {
      setLoading(false);
    }
  }, [project.id, featureId, loadRun, onToast]);

  useEffect(() => {
    setLoading(true);
    refresh();
  }, [refresh]);

  // keep the dashboard current without a manual reload: a new run (started here, from the Pipeline, or by someone else) or a
  // change of the latest run's status is picked up every few seconds, and again when the tab is focused
  useEffect(() => {
    let alive = true;
    const check = async () => {
      try {
        const list = await api.listRuns(project.id, featureId);
        if (!alive) return;
        const top = list.runs[0];
        if (top && (top.id !== run?.id || top.status !== run?.status)) refresh();
      } catch {
        /* the next check tries again */
      }
    };
    const id = window.setInterval(check, 5000);
    const onVisible = () => document.visibilityState === 'visible' && check();
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', check);
    return () => {
      alive = false;
      window.clearInterval(id);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', check);
    };
  }, [project.id, featureId, run?.id, run?.status, refresh]);

  const openCase = async (code: string) => {
    if (!onOpenCase) return;
    try {
      const r = await api.getTestCases({ projectId: project.id, featureId, search: code, limit: 20 });
      const hit = r.testCases.find((t) => t.stableCode === code) ?? r.testCases[0];
      if (hit) onOpenCase(hit);
      else onToast('info', `${code} is not in the Test cases list any more (it may have been replaced by a newer generation).`);
    } catch (e) {
      onToast('error', e instanceof Error ? e.message : 'Could not open the test case');
    }
  };

  // while a run is in progress, check on it every two seconds
  useEffect(() => {
    if (timer.current) window.clearInterval(timer.current);
    if (run?.status !== 'running') return;
    const clock = window.setInterval(() => setTick((n) => n + 1), 1000);
    timer.current = window.setInterval(async () => {
      try {
        const r = await loadRun(run.id);
        if (r.status !== 'running') {
          window.clearInterval(timer.current!);
          setRuns((await api.listRuns(project.id, featureId)).runs);
          onToast(r.status === 'passed' ? 'success' : r.status === 'failed' ? 'info' : 'error', r.status === 'passed' ? 'All tests passed.' : r.status === 'failed' ? `${r.totals.failed} test(s) failed.` : r.message ?? 'The run did not finish.');
        }
      } catch {
        /* try again on the next tick */
      }
    }, 2000);
    return () => {
      window.clearInterval(clock);
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [run?.id, run?.status, loadRun, project.id, featureId, onToast]);

  const start = async () => {
    setStarting(true);
    setFilter('all');
    try {
      // always run the latest approved cases: rebuild the project first
      await api.buildSpec(project.id, { featureId, quick: true });
      setRun(await api.startRun(project.id, featureId));
    } catch (e) {
      onToast('error', e instanceof Error ? e.message : 'Could not start the run');
    } finally {
      setStarting(false);
    }
  };

  const cancel = async () => {
    if (!run) return;
    await api.cancelRun(project.id, run.id).catch(() => undefined);
  };

  const byCode = useMemo(() => new Map((run?.cases ?? []).map((c) => [c.stableCode, c.status] as const)), [run]);
  // the matrix of the run itself when there is one, otherwise the current matrix with no results yet
  const matrix = useMemo(
    () => (run?.requirements?.length ? run.requirements : (trace?.requirements ?? []).map((q) => ({ requirementCode: q.requirementCode, summary: q.summary, priority: q.priority, cases: q.cases.map((c) => c.stableCode) }))),
    [run, trace]
  );
  const approved = useMemo(() => new Set((trace?.requirements ?? []).flatMap((q) => q.cases.filter((c) => c.status === 'APPROVED').map((c) => c.stableCode))).size, [trace]);
  const reqCovered = matrix.filter((q) => requirementResult(q.cases, byCode) !== 'not-run').length;
  const executed = run ? (run.totals.executed ?? run.totals.passed + run.totals.failed) : 0;
  const passRate = run && executed ? Math.round((run.totals.passed / executed) * 100) : null;
  const running = run?.status === 'running';
  const feature = features.find((f) => f.id === featureId);

  return (
    <div className="page wide">
      <div className="page-header">
        <div>
          <h1>{feature?.name ?? 'Test results'}</h1>
          <p>Run the approved test cases in a real browser. Every case ends as passed, an application defect, or not executed (a test or setup issue), with a one-line reason.</p>
        </div>
        <div className="page-actions">
          {run && !running && (
            <a className="btn-secondary" href={api.runReportUrl(project.id, run.id)} download>
              <Download size={15} /> Download report
            </a>
          )}
          {running ? (
            <button type="button" className="btn-secondary" onClick={cancel}>
              <Square size={15} /> Stop run
            </button>
          ) : (
            <button type="button" className="btn-primary" disabled={starting || loginReady === false} title={loginReady === false ? 'Save the application URL and login first' : undefined} onClick={start}>
              {starting ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} Run tests
            </button>
          )}
        </div>
      </div>

      {feature && <FeatureTabs project={project} feature={feature} active="dashboard" />}

      {readiness && readiness.total > 0 && (
        <div className={`card readiness ${readiness.needAttention ? 'warn' : 'ok'}`}>
          <strong>{readiness.ready} of {readiness.total} approved cases are ready to run</strong>
          {readiness.needAttention > 0 && (
            <>
              <span>, {readiness.needAttention} need attention before they can run:</span>
              <ul>
                {readiness.cases.filter((c) => !c.ready).map((c) => (
                  <li key={c.stableCode}><b>{c.stableCode}</b> {c.title}: {c.reasons[0]}{c.reasons.length > 1 ? ` (+${c.reasons.length - 1} more)` : ''}</li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

      {loginReady === false && <p className="hint">Add the application URL and a test login at the bottom of this page, then run.</p>}

      {loading ? (
        <div className="empty-state">
          <h3>
            <Loader2 size={16} className="animate-spin" /> Loading…
          </h3>
        </div>
      ) : (
        <>
          {(starting || running) && (
            <section className="res-hero running" role="status" aria-live="polite">
              <div className="res-hero-top">
                <Loader2 size={28} className="animate-spin" />
                <div>
                  <h2>{starting && !running ? 'Preparing your tests…' : run?.setup.status !== 'passed' ? 'Signing in to your application…' : 'Running tests in a real browser'}</h2>
                  <p>
                    {starting && !running
                      ? 'Building the latest script from your approved test cases.'
                      : run?.progress && run.progress.total
                        ? `${run.progress.done} of ${run.progress.total} test cases finished · ${elapsed(run.startedAt)} elapsed`
                        : `${elapsed(run?.startedAt)} elapsed`}
                  </p>
                </div>
              </div>
              <div className="res-bar big" aria-label="Progress">
                {(() => {
                  const t = Math.max(run?.progress?.total ?? 0, 1);
                  const w = (n: number) => `${(n / t) * 100}%`;
                  return (
                    <>
                      <span className="seg passed" style={{ width: w(run?.totals.passed ?? 0) }} />
                      <span className="seg failed" style={{ width: w(run?.totals.failed ?? 0) }} />
                      <span className="seg blocked" style={{ width: w(run?.totals.blocked ?? 0) }} />
                    </>
                  );
                })()}
                {!run?.progress?.done && <span className="seg sweep" />}
              </div>
              <div className="res-live">
                <span className="ok"><CheckCircle2 size={15} /> {run?.totals.passed ?? 0} passed</span>
                <span className="bad"><XCircle size={15} /> {run?.totals.failed ?? 0} failed</span>
                <span className="warn"><CircleSlash size={15} /> {run?.totals.blocked ?? 0} not executed</span>
              </div>
            </section>
          )}

          {!starting && !running && run && (
            <section className={`res-hero done ${run.status}`}>
              <div className="res-hero-top">
                {run.totals.failed > 0 ? <XCircle size={30} /> : run.totals.passed > 0 ? <CheckCircle2 size={30} /> : <CircleSlash size={30} />}
                <div>
                  <h2>
                    {run.status === 'cancelled'
                      ? 'Run stopped'
                      : run.setup.status === 'failed'
                        ? 'Could not sign in'
                        : run.totals.failed > 0
                          ? `${run.totals.failed} application defect(s) found, ${run.totals.blocked} not executed`
                          : run.totals.passed === 0
                            ? 'No test case could run'
                            : run.totals.blocked > 0
                              ? `${run.totals.passed} passed, ${run.totals.blocked} not executed`
                              : `All ${run.totals.passed} test cases passed`}
                  </h2>
                  <p>
                    {when(run.startedAt)} · {seconds(run.durationMs)}
                  </p>
                </div>
                <div className="res-rate">
                  <strong>{passRate === null ? '-' : `${passRate}%`}</strong>
                  <span>pass rate</span>
                </div>
              </div>
              {run.totals.cases > 0 && (
                <div className="res-bar big" aria-label="Result split">
                  <span className="seg passed" style={{ width: `${(run.totals.passed / run.totals.cases) * 100}%` }} />
                  <span className="seg failed" style={{ width: `${(run.totals.failed / run.totals.cases) * 100}%` }} />
                  <span className="seg blocked" style={{ width: `${(run.totals.blocked / run.totals.cases) * 100}%` }} />
                </div>
              )}
            </section>
          )}

          {!starting && !running && !run && (
            <section className="res-hero ready">
              <div className="res-hero-top">
                <Play size={28} />
                <div>
                  <h2>{approved ? `${approved} approved test cases are ready to run` : 'Nothing to run yet'}</h2>
                  <p>{approved ? 'One click signs in with the saved test login and runs them all.' : 'Approve test cases first, then come back here.'}</p>
                </div>
              </div>
            </section>
          )}

          <div className="summary-strip" aria-label="Dashboard">
            <div className="stat"><strong>{trace ? `${reqCovered}/${matrix.length || trace.totals.requirements}` : '-'}</strong> requirements run</div>
            <div className="stat"><strong>{trace?.totals.cases ?? '-'}</strong> test cases</div>
            <div className="stat"><strong>{approved}</strong> approved</div>
            <div className="stat"><strong>{run ? `${executed} of ${run.totals.cases}` : '-'}</strong> executed</div>
            <div className="stat ok"><strong>{run?.totals.passed ?? '-'}</strong> passed</div>
            <div className={`stat ${run && run.totals.failed ? 'bad' : ''}`}><strong>{run?.totals.failed ?? '-'}</strong> application defects</div>
            <div className={`stat ${run && run.totals.blocked ? 'warn' : ''}`}><strong>{run?.totals.blocked ?? '-'}</strong> not executed (test issues)</div>
            <div className="stat"><strong>{passRate === null ? '-' : `${passRate}%`}</strong> pass rate (executed only)</div>
          </div>

          {run?.message && !running && !starting && (
            <div className="gap-box" role="note">
              <strong>{run.status === 'error' ? 'The run could not finish' : 'Note'}</strong>
              <p style={{ margin: '0.3rem 0 0' }}>{run.message}</p>
            </div>
          )}

          {!run ? null : (
            <>
              <section className="res-section" aria-label="Test cases">
                <div className="res-head">
                  <h2>Test cases</h2>
                  <div className="res-chips" role="tablist" aria-label="Filter results">
                    {(['all', 'failed', 'blocked', 'passed'] as const).map((f) => {
                      const n = f === 'all' ? run.cases.length : run.cases.filter((c) => c.status === f).length;
                      return (
                        <button key={f} type="button" role="tab" aria-selected={filter === f} className={`res-chip ${f} ${filter === f ? 'on' : ''}`} onClick={() => setFilter(f)}>
                          {f === 'all' ? 'All' : f === 'blocked' ? 'Not executed' : f === 'failed' ? 'App defects' : 'Passed'} <b>{n}</b>
                        </button>
                      );
                    })}
                  </div>
                </div>
                <table className="res-table">
                  <thead>
                    <tr><th>Case</th><th>Title</th><th>Result</th><th>Time</th><th>Details</th></tr>
                  </thead>
                  <tbody>
                    {run.cases.length === 0 && (
                      <tr><td colSpan={5}>{running ? 'Waiting for the first result…' : 'No test results.'}</td></tr>
                    )}
                    {run.cases.filter((c) => filter === 'all' || c.status === filter).map((c) => (
                      <tr key={c.stableCode} className={`row-${c.status}`}>
                        <td>
                          {onOpenCase ? (
                            <button type="button" className="link-btn" title="Open this test case" onClick={() => openCase(c.stableCode)}>{c.stableCode}</button>
                          ) : (
                            c.stableCode
                          )}
                        </td>
                        <td>{onOpenCase ? <button type="button" className="link-btn" onClick={() => openCase(c.stableCode)}>{c.title}</button> : c.title}</td>
                        <td><Pill s={c.status} /></td>
                        <td>{seconds(c.durationMs)}</td>
                        <td>
                          {c.status === 'failed' ? (
                            <div className="oneline" style={{ whiteSpace: 'normal', overflow: 'visible', textOverflow: 'clip' }}>{c.failedStep ? `${c.failedStep}: ` : ''}{(c.error ?? 'Failed').split('\n').find((l) => l.trim()) ?? 'Failed'}</div>
                          ) : c.status === 'blocked' ? (
                            <div className="oneline" style={{ whiteSpace: 'normal', overflow: 'visible', textOverflow: 'clip' }}>{c.categoryLabel ? `${c.categoryLabel}: ` : 'Not executed: '}{c.explain ?? c.reason ?? 'The test could not run.'}</div>
                          ) : (
                            <div className="oneline" style={{ whiteSpace: 'normal', overflow: 'visible', textOverflow: 'clip' }}>Every step and check ran as written.</div>
                          )}
                          {(c.error || c.screenshot || c.trace) && (
                            <details>
                              <summary>{c.screenshot ? 'Show screenshot' : 'Show details'}</summary>
                              {c.error && c.status === 'failed' && <pre>{c.error}</pre>}
                              {c.screenshot && (
                                <a href={api.runFileUrl(project.id, run.id, c.screenshot)} target="_blank" rel="noreferrer">
                                  <img alt={`Screenshot of ${c.stableCode}`} src={api.runFileUrl(project.id, run.id, c.screenshot)} />
                                </a>
                              )}
                              {c.trace && (
                                <a href={api.runFileUrl(project.id, run.id, c.trace)} download>
                                  Download trace
                                </a>
                              )}
                            </details>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </>
          )}

          {matrix.length > 0 && (
            <section className="res-section" aria-label="Requirement traceability">
              <h2>Requirement traceability</h2>
              <table className="res-table">
                <thead>
                  <tr><th>Requirement</th><th>Summary</th><th>Test cases</th><th>Result</th></tr>
                </thead>
                <tbody>
                  {matrix.map((q) => (
                    <tr key={q.requirementCode}>
                      <td>{q.requirementCode}</td>
                      <td>{q.summary}</td>
                      <td>{q.cases.length ? q.cases.join(', ') : 'No test case'}</td>
                      <td><Pill s={q.cases.length ? requirementResult(q.cases, byCode) : 'not-run'} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}

          {runs.length > 1 && (
            <section className="res-section" aria-label="Run history">
              <h2>Earlier runs</h2>
              <table className="res-table">
                <thead>
                  <tr><th>Started</th><th>Result</th><th>Passed</th><th>Defects</th><th>Not executed</th><th>Time</th><th /></tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.id}>
                      <td>{when(r.startedAt)}</td>
                      <td><Pill s={r.status} /></td>
                      <td>{r.totals.passed}</td>
                      <td>{r.totals.failed}</td>
                      <td>{r.totals.blocked}</td>
                      <td>{seconds(r.durationMs)}</td>
                      <td>
                        <button type="button" className="link-btn" onClick={() => loadRun(r.id).catch(() => onToast('error', 'Could not open that run'))}>
                          View
                        </button>{' '}
                        <a href={api.runReportUrl(project.id, r.id)} download>
                          Report
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </>
      )}

      <section className="res-section" aria-label="Application login">
        {featureId ? <LoginCard projectId={project.id} featureId={featureId} onReady={setLoginReady} onToast={onToast} /> : <p className="hint">Open a feature to set its application URL and login.</p>}
      </section>
    </div>
  );
};
