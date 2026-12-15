import React, { useCallback, useEffect, useRef, useState } from 'react';
import { CheckCircle2, CircleDashed, CircleSlash, Clock, Download, Loader2, Play, Sparkles, Square, XCircle } from 'lucide-react';
import { api } from '../api';
import { FeatureData, PipelineAgentData, PipelineOptionsData, PipelineRunData, PipelineStepData, ProjectData } from '../types';
import { FeatureTabs } from './FeatureTabs';
import { navigate } from '../route';
import { LocatorOutputModal } from './LocatorOutputModal';
import { PipelineOutputModal } from './PipelineOutputModal';

interface Props {
  project: ProjectData;
  features: FeatureData[];
  featureId?: string;
  onToast: (type: 'success' | 'error' | 'info', message: string) => void;
}

const LOCATOR_STEP_DONE = new Set(['succeeded', 'skipped', 'waiting', 'failed']);
const ACTIVE = new Set(['queued', 'running']);

const StepIcon: React.FC<{ s: PipelineStepData['status'] }> = ({ s }) => {
  if (s === 'succeeded') return <CheckCircle2 size={18} className="pipe-icon ok" aria-hidden />;
  if (s === 'skipped') return <CircleSlash size={18} className="pipe-icon idle" aria-hidden />;
  if (s === 'failed') return <XCircle size={18} className="pipe-icon bad" aria-hidden />;
  if (s === 'running') return <Loader2 size={18} className="pipe-icon animate-spin" aria-hidden />;
  if (s === 'waiting') return <Clock size={18} className="pipe-icon wait" aria-hidden />;
  return <CircleDashed size={18} className="pipe-icon idle" aria-hidden />;
};

const runPill: Record<PipelineRunData['status'], string> = {
  queued: 'running',
  running: 'running',
  waiting: 'blocked',
  succeeded: 'passed',
  failed: 'failed',
  cancelled: 'cancelled'
};

const verdictText: Record<string, string> = {
  passed: 'All tests passed',
  failed: 'Some tests failed',
  error: 'The tests could not run',
  cancelled: 'Cancelled',
  incomplete: 'Stopped before the tests ran'
};

/**
 * Pipeline screen: run the runtime agents for one feature (explore the application -> test cases -> review -> scripts -> run),
 * watch each one, and act when the run waits for a person. The order and texts come from the backend.
 */
export const PipelineScreen: React.FC<Props> = ({ project, features, featureId, onToast }) => {
  const feature = features.find((f) => f.id === featureId);
  const versions = feature?.versions?.length ? feature.versions : feature?.latestVersion ? [feature.latestVersion] : [];
  const [documentId, setDocumentId] = useState<string>(feature?.latestVersion?.id ?? versions[0]?.id ?? '');
  const [options, setOptions] = useState<PipelineOptionsData>({ approval: 'manual', locatorSource: 'discovery', regenerate: false, aiAssertions: false });
  const [run, setRun] = useState<PipelineRunData | null>(null);
  const [showLocators, setShowLocators] = useState(false);
  const [showOutput, setShowOutput] = useState(false);
  const [agents, setAgents] = useState<PipelineAgentData[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    if (!documentId && versions[0]) setDocumentId(feature?.latestVersion?.id ?? versions[0].id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [feature?.id]);

  const load = useCallback(async () => {
    try {
      const [runs, list] = await Promise.all([api.listPipelineRuns(project.id, featureId), api.getPipelineAgents().catch(() => [])]);
      setRun(runs[0] ?? null);
      setAgents(list);
    } catch (e) {
      onToast('error', e instanceof Error ? e.message : 'Could not load the pipeline');
    } finally {
      setLoading(false);
    }
  }, [project.id, featureId, onToast]);

  useEffect(() => {
    load();
  }, [load]);

  // while the agents are working, check on the run every two seconds
  useEffect(() => {
    if (timer.current) window.clearInterval(timer.current);
    if (!run || !ACTIVE.has(run.status)) return;
    timer.current = window.setInterval(async () => {
      try {
        setRun(await api.getPipelineRun(project.id, run.id));
      } catch {
        /* keep the last known state */
      }
    }, 2000);
    return () => {
      if (timer.current) window.clearInterval(timer.current);
    };
  }, [run, project.id]);

  const act = async (fn: () => Promise<PipelineRunData>, okMessage?: string) => {
    setBusy(true);
    try {
      setRun(await fn());
      if (okMessage) onToast('info', okMessage);
    } catch (e) {
      onToast('error', e instanceof Error ? e.message : 'That did not work');
    } finally {
      setBusy(false);
    }
  };

  if (!feature) return null;
  const working = !!run && ACTIVE.has(run.status);
  const waiting = run?.status === 'waiting' ? run.steps.find((s) => s.status === 'waiting') : undefined;
  const set = <K extends keyof PipelineOptionsData>(k: K, v: PipelineOptionsData[K]) => setOptions((o) => ({ ...o, [k]: v }));
  const start = () => act(() => api.startPipeline(project.id, { documentId, featureId: feature.id, options }));

  return (
    <div className="page wide">
      <div className="page-header">
        <div>
          <h1>{feature.name}</h1>
          <p>Run every step in one go: explore the application → write test cases from what was found → review → Playwright scripts → test run. It pauses when it needs you.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn-secondary" onClick={() => setShowOutput(true)} title="Read or copy the locators, test cases and scripts">
            View pipeline output
          </button>
          <button type="button" className="btn-primary" disabled={busy || working || !documentId} onClick={start}>
            <Play size={15} /> Run pipeline
          </button>
        </div>
      </div>
      <FeatureTabs project={project} feature={feature} active="pipeline" />

      <div className="card-block">
        <h2>Run settings</h2>
        {versions.length === 0 ? (
          <div className="empty-state">
            <p>This feature has no requirements document yet.</p>
            <button type="button" className="btn-secondary" onClick={() => navigate({ name: 'ingest', projectId: project.id, featureId: feature.id })}>
              Upload a BRD
            </button>
          </div>
        ) : (
          <>
            <div className="field pipe-doc">
              <label className="input-label" htmlFor="pipe-doc">
                Requirements document
              </label>
              <select id="pipe-doc" className="select-input" value={documentId} onChange={(e) => setDocumentId(e.target.value)} disabled={working}>
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    Version {v.versionNumber}: {v.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="pipe-options">
              <label>
                <input type="checkbox" checked={options.approval === 'auto'} onChange={(e) => set('approval', e.target.checked ? 'auto' : 'manual')} disabled={working} />
                Approve the generated test cases automatically
              </label>
              <label>
                <input type="checkbox" checked={!!options.testEnvironmentConfirmed} onChange={(e) => set('testEnvironmentConfirmed', e.target.checked)} disabled={working} />
                This is a test environment (needed to explore the application)
              </label>
              <label>
                <input type="checkbox" checked={!!options.rediscover} onChange={(e) => set('rediscover', e.target.checked)} disabled={working} />
                Explore the application again even if it was explored before
              </label>
              <label>
                <input type="checkbox" checked={options.regenerate} onChange={(e) => set('regenerate', e.target.checked)} disabled={working} />
                Generate test cases again even if they exist <span className="pipe-ai">uses AI</span>
              </label>
              <label>
                <input type="checkbox" checked={options.aiAssertions} onChange={(e) => set('aiAssertions', e.target.checked)} disabled={working} />
                Let the AI word the check lines of the scripts <span className="pipe-ai">uses AI</span>
              </label>
            </div>
            <p className="hint">The application is explored first (no AI, nothing is submitted). The AI then writes the test cases using the real screens and fields it found.</p>
          </>
        )}
      </div>

      {loading && <div className="card-block hint">Loading…</div>}

      {!loading && !run && versions.length > 0 && (
        <div className="card-block">
          <div className="empty-state">
            <p>No pipeline run yet for this feature. Press Run pipeline to start.</p>
          </div>
        </div>
      )}

      {run && (
        <div className="card-block" aria-live="polite">
          <h2>
            Latest run <span className={`res-pill ${runPill[run.status]}`}>{run.status}</span>
          </h2>
          {run.message && <p className="hint">{run.message}</p>}

          <ol className="pipe-steps">
            {run.steps.map((s, i) => (
              <li key={s.id} className={`pipe-step ${s.status}`}>
                <StepIcon s={s.status} />
                <div>
                  <div className="pipe-step-name">
                    {i + 1}. {s.name}
                    {s.usesAI && (
                      <span className="pipe-ai" title="This step can call an AI model">
                        <Sparkles size={11} aria-hidden /> AI
                      </span>
                    )}
                    <span className="pipe-step-status">{s.status}</span>
                  </div>
                  {s.message && <div className="hint">{s.message}</div>}
                  {s.id === 'locators' && LOCATOR_STEP_DONE.has(s.status) && (
                    <button type="button" className="btn-secondary" style={{ marginTop: '0.35rem' }} onClick={() => setShowLocators(true)}>
                      View locator output
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ol>

          <div className="row-actions pipe-actions">
            {waiting?.waitingFor === 'approval' && (
              <>
                <button type="button" className="btn-secondary" onClick={() => navigate({ name: 'tests', projectId: project.id, featureId: feature.id })}>
                  Review test cases
                </button>
                <button type="button" className="btn-success" disabled={busy} onClick={() => act(() => api.approvePipelineRun(project.id, run.id), 'Approved. Continuing.')}>
                  Approve all and continue
                </button>
              </>
            )}
            {(waiting?.waitingFor === 'connection' || waiting?.waitingFor === 'locator-file') && (
              <>
                <button type="button" className="btn-secondary" onClick={() => navigate({ name: 'connect', projectId: project.id, featureId })}>
                  Open Application
                </button>
                <label className="check-inline">
                  <input type="checkbox" checked={!!options.testEnvironmentConfirmed} onChange={(e) => set('testEnvironmentConfirmed', e.target.checked)} aria-label="This is a test environment" /> This is a test environment
                </label>
                <button type="button" className="btn-primary" disabled={busy} onClick={() => act(() => api.resumePipelineRun(project.id, run.id, { testEnvironmentConfirmed: !!options.testEnvironmentConfirmed }))}>
                  I added the URL and login, continue
                </button>
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => act(() => api.resumePipelineRun(project.id, run.id, { skipLocators: true }), 'Continuing without locators.')}>
                  Continue without locators
                </button>
              </>
            )}
            {run.status === 'failed' && (
              <button type="button" className="btn-primary" disabled={busy} onClick={() => act(() => api.resumePipelineRun(project.id, run.id))}>
                Retry from the failed step
              </button>
            )}
            {(working || run.status === 'waiting') && (
              <button type="button" className="btn-danger" disabled={busy} onClick={() => act(() => api.cancelPipelineRun(project.id, run.id))}>
                <Square size={12} aria-hidden /> Cancel run
              </button>
            )}
          </div>

          {run.result && run.result.verdict !== 'incomplete' && (
            <div className="pipe-result">
              <h3>{verdictText[run.result.verdict]}</h3>
              {run.result.totals && (
                <p>
                  {run.result.totals.passed} passed · {run.result.totals.failed} failed · {run.result.totals.blocked} blocked (of {run.result.totals.cases})
                </p>
              )}
              {run.result.problems && run.result.problems.length > 0 && (
                <ul className="pipe-problems">
                  {run.result.problems.map((p) => (
                    <li key={p.stableCode}>
                      <span className="code-pill">{p.stableCode}</span> {p.title} <span className={`res-pill ${p.status}`}>{p.status}</span>
                      {(p.error || p.reason) && <div className="hint">{p.error || p.reason}</div>}
                    </li>
                  ))}
                </ul>
              )}
              {run.result.reportUrl && (
                <a className="btn-secondary" href={run.result.reportUrl} target="_blank" rel="noreferrer">
                  <Download size={15} aria-hidden /> Open the full report
                </a>
              )}
            </div>
          )}
          <p className="hint pipe-foot">{run.aiSteps.length ? `AI was used in: ${run.aiSteps.join(', ')}.` : 'No AI call was made in this run.'}</p>
        </div>
      )}

      {agents.length > 0 && (
        <div className="card-block">
          <h2>The agents in this pipeline</h2>
          <ol className="pipe-steps">
            {agents.map((a) => (
              <li key={a.id} className="pipe-step">
                <div>
                  <div className="pipe-step-name">
                    {a.order}. {a.name}
                    {a.usesAI && (
                      <span className="pipe-ai">
                        <Sparkles size={11} aria-hidden /> AI
                      </span>
                    )}
                    {a.humanGate && <span className="pipe-ai">can wait for you</span>}
                  </div>
                  <div className="hint">{a.goal}</div>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
      {showOutput && feature && <PipelineOutputModal projectId={project.id} featureId={feature.id} onClose={() => setShowOutput(false)} />}
      {showLocators && feature && <LocatorOutputModal projectId={project.id} featureId={feature.id} projectName={project.name} onClose={() => setShowLocators(false)} />}
    </div>
  );
};
