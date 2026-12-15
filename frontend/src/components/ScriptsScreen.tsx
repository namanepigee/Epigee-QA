import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Copy, Download, Loader2, Wand2 } from 'lucide-react';
import { api } from '../api';
import { FeatureData, GeneratedScript, ProjectData, RegistrySummary, ScriptsResult, SpecResult } from '../types';
import { navigate } from '../route';
import { LoginCard } from './LoginCard';

interface Props {
  project: ProjectData;
  features: FeatureData[];
  featureId?: string;
  refreshKey: number;
  onToast: (type: 'success' | 'error' | 'info', message: string) => void;
}

const ALL = '__all__';

const save = (name: string, text: string) => {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
};

export const ScriptsScreen: React.FC<Props> = ({ project, features, featureId, refreshKey, onToast }) => {
  const [onlyApproved, setOnlyApproved] = useState(true);
  const [registry, setRegistry] = useState<RegistrySummary | null>(null);
  const [result, setResult] = useState<ScriptsResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [noRegistry, setNoRegistry] = useState(false);
  const [selected, setSelected] = useState<string | null>(ALL);
  const [filter, setFilter] = useState<'all' | 'ready' | 'needs-locators'>('all');
  const [spec, setSpec] = useState<SpecResult | null>(null);
  const [building, setBuilding] = useState(false);
  const [specFile, setSpecFile] = useState(0);
  const specRef = useRef<HTMLDivElement>(null);

  const buildSpec = async () => {
    setBuilding(true);
    try {
      const r = await api.buildSpec(project.id, { featureId });
      setSpec(r);
      setSpecFile(Math.max(0, r.files.findIndex((f) => f.path.endsWith('.spec.ts') && !f.path.includes('auth'))));
      onToast('success', `Playwright project built from ${r.summary.cases} approved test case${r.summary.cases === 1 ? '' : 's'}.`);
      // the result opens above the list: bring it into view
      window.setTimeout(() => specRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }), 50);
    } catch (err) {
      onToast('error', err instanceof Error ? err.message : 'Could not build the Playwright project');
    } finally {
      setBuilding(false);
    }
  };

  const run = useCallback(async () => {
    setLoading(true);
    setNoRegistry(false);
    try {
      setRegistry(featureId ? await api.getRegistry(project.id, featureId) : null);
      const r = await api.generateScripts(project.id, { featureId, onlyApproved });
      setResult(r);
      setSelected((cur) => (cur && (cur === ALL || r.scripts.some((s) => s.stableCode === cur)) ? cur : ALL));
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Could not generate scripts';
      if (/registry/i.test(msg)) setNoRegistry(true);
      else onToast('error', msg);
      setResult(null);
    } finally {
      setLoading(false);
    }
  }, [project.id, featureId, onlyApproved, onToast, refreshKey]);

  useEffect(() => {
    run();
  }, [run]);

  const setFeature = (id?: string) => navigate({ name: 'scripts', projectId: project.id, featureId: id });
  const scripts = (result?.scripts ?? []).filter((s) => filter === 'all' || s.status === filter);
  const feature = features.find((f) => f.id === featureId);
  const unifiedName = `${(feature?.name ?? project.name).replace(/\W+/g, '-').toLowerCase()}.spec.ts`;
  // the default view is ONE unified script holding every test; single tests are still available in the list
  const unified: GeneratedScript | undefined = result && result.scripts.length
    ? {
        stableCode: ALL,
        title: `All ${result.scripts.length} tests in one file`,
        fileName: unifiedName,
        status: result.totals.needsLocators ? 'needs-locators' : 'ready',
        stepCount: result.scripts.reduce((n, s) => n + s.stepCount, 0),
        resolvedCount: result.scripts.reduce((n, s) => n + s.resolvedCount, 0),
        unresolved: result.scripts.flatMap((s) => s.unresolved.map((u) => ({ ...u, text: `${s.stableCode}: ${u.text}` }))),
        body: '',
        code: result.combined
      }
    : undefined;
  const current: GeneratedScript | undefined = selected === ALL ? unified : result?.scripts.find((s) => s.stableCode === selected);

  return (
    <div className={`page wide ${spec ? '' : 'fill'}`}>
      <div className="page-header">
        <div>
          <h1>Playwright scripts</h1>
          <p>Built from your approved test cases and the elements found in the application. Code writes the script. The AI only words the check lines, and each one is checked before it is used.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn-primary" disabled={building} onClick={buildSpec}>
            {building ? <Loader2 size={15} className="animate-spin" /> : <Wand2 size={15} />} Build Playwright project
          </button>
          {result && result.scripts.length > 0 && (
            <button type="button" className="btn-primary" onClick={() => save(unifiedName, result.combined)}>
              <Download size={15} /> Download unified script
            </button>
          )}
        </div>
      </div>

      {noRegistry ? (
        <div className="empty-state">
          <h3>The application has not been discovered yet</h3>
          <p>Scripts use the buttons and fields that discovery finds in the real application. Add the URL and a login on the Application screen and run discovery. Nothing needs to be uploaded.</p>
          <div className="block-actions" style={{ justifyContent: 'center' }}>
            <button type="button" className="btn-primary" onClick={() => navigate({ name: 'connect', projectId: project.id, featureId })}>
              Open Application
            </button>
          </div>
        </div>
      ) : (
        <>
          {registry && (
            <div className="version-banner" role="status">
              <span>
                Found in the application: <strong>{registry.screens.length} screens</strong> · {registry.totalElements} elements
              </span>
              <button type="button" className="link-btn" onClick={() => navigate({ name: 'connect', projectId: project.id, featureId })}>
                Open Application
              </button>
            </div>
          )}
          <div className="toolbar">
            <select className="select-input" value={featureId ?? ''} onChange={(e) => setFeature(e.target.value || undefined)} aria-label="Feature">
              <option value="">All features</option>
              {features.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
            <label className="check-inline">
              <input type="checkbox" checked={onlyApproved} onChange={(e) => setOnlyApproved(e.target.checked)} /> Approved test cases only
            </label>
            <span className="spacer" />
            {result && (
              <div className="seg" role="group" aria-label="Show">
                {(['all', 'ready', 'needs-locators'] as const).map((f) => (
                  <button key={f} type="button" className={filter === f ? 'on' : ''} onClick={() => setFilter(f)}>
                    {f === 'all' ? `All ${result.totals.cases}` : f === 'ready' ? `Ready ${result.totals.ready}` : `Needs locators ${result.totals.needsLocators}`}
                  </button>
                ))}
              </div>
            )}
          </div>

          {featureId && <LoginCard projectId={project.id} featureId={featureId} onToast={onToast} />}
          {spec && (
            <div ref={specRef}>
            <section className="script-view" aria-label="Playwright project" style={{ marginBottom: 16 }}>
              <header>
                <div>
                  <strong>Playwright project: {spec.featureName}</strong>
                  <span className="muted-line">
                    {spec.summary.runnable} of {spec.summary.cases} approved cases ready to run · {spec.summary.fixme} skipped for gaps · {spec.summary.stepsResolved} of {spec.summary.steps} steps resolved · {spec.summary.locatorHandles} shared locators
                  </span>
                  <span className="muted-line">{spec.summary.ai.note}</span>
                  <span className="muted-line">
                    Login: {spec.summary.login.locators === 'locator file' ? 'from the discovered sign-in page' : 'standard username and password fields'} · {spec.summary.login.credentialsSaved ? 'credentials saved on the Application screen (read at run time)' : 'no saved password yet'}
                  </span>
                </div>
                <div className="row-actions">
                  <button type="button" className="btn-secondary btn-sm" onClick={() => navigator.clipboard?.writeText(spec.files[specFile].content).then(() => onToast('success', 'File copied.'))}>
                    <Copy size={13} /> Copy
                  </button>
                  <button type="button" className="btn-secondary btn-sm" onClick={() => save(spec.files[specFile].path.split('/').pop() ?? 'file.txt', spec.files[specFile].content)}>
                    <Download size={13} /> Download
                  </button>
                </div>
              </header>
              {spec.warnings.length > 0 && (
                <div className="gap-box" role="note">
                  <strong>Before you run this</strong>
                  <ul>
                    {spec.warnings.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}
              {spec.gaps.length > 0 && (
                <div className="gap-box" role="note">
                  <strong>These steps are skipped until they have a locator or test data</strong>
                  <ul>
                    {spec.gaps.map((g) => (
                      <li key={`${g.stableCode}-${g.stepNumber}`}>
                        {g.stableCode} step {g.stepNumber} ({g.action}): {g.reason}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="seg" role="group" aria-label="Project files">
                {spec.files.map((f, i) => (
                  <button key={f.path} type="button" className={specFile === i ? 'on' : ''} onClick={() => setSpecFile(i)}>
                    {f.path}
                  </button>
                ))}
              </div>
              <pre className="code-view" style={{ maxHeight: 480 }}>{spec.files[specFile].content}</pre>
            </section>
            </div>
          )}

          {loading && !result ? (
            <div className="empty-state">
              <h3>
                <Loader2 size={16} className="animate-spin" /> Building scripts…
              </h3>
            </div>
          ) : !result || result.scripts.length === 0 ? (
            <div className="empty-state">
              <h3>No test cases to convert</h3>
              <p>{onlyApproved ? 'No approved test cases here yet. Approve test cases on the feature screen, or untick “Approved test cases only”.' : 'Generate test cases from a BRD first.'}</p>
            </div>
          ) : (
            <div className="scripts-layout">
              <ul className="script-list" aria-label="Scripts">
                <li>
                  <button type="button" className={`script-item unified ${selected === ALL ? 'active' : ''}`} onClick={() => setSelected(ALL)}>
                    <span className="tc-code">Unified script</span>
                    <span className={`script-badge ${unified?.status ?? 'ready'}`}>{unified?.status === 'needs-locators' ? `${unified.unresolved.length} gaps` : 'Ready'}</span>
                    <span className="script-title">{unified?.title}</span>
                  </button>
                </li>
                {scripts.map((s) => (
                  <li key={s.stableCode}>
                    <button type="button" className={`script-item ${selected === s.stableCode ? 'active' : ''}`} onClick={() => setSelected(s.stableCode)}>
                      <span className="tc-code">{s.stableCode}</span>
                      <span className={`script-badge ${s.status}`}>{s.status === 'ready' ? 'Ready' : `${s.unresolved.length} gap${s.unresolved.length === 1 ? '' : 's'}`}</span>
                      <span className="script-title">{s.title}</span>
                    </button>
                  </li>
                ))}
              </ul>

              {current ? (
                <section className="script-view" aria-label={`Script ${current.stableCode}`}>
                  <header>
                    <div>
                      <strong>{current.fileName}</strong>
                      <span className="muted-line">
                        {current.resolvedCount} of {current.stepCount} steps resolved{current.stableCode === ALL ? ` · ${result?.totals.ready} of ${result?.totals.cases} tests ready` : ''}
                      </span>
                    </div>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={() => navigator.clipboard?.writeText(current.code).then(() => onToast('success', 'Script copied.'))}
                      >
                        <Copy size={13} /> Copy
                      </button>
                      <button type="button" className="btn-secondary btn-sm" onClick={() => save(current.fileName, current.code)}>
                        <Download size={13} /> Download
                      </button>
                    </div>
                  </header>
                  {current.unresolved.length > 0 && (
                    <div className="gap-box" role="note">
                      <strong>These steps need a locator or test data</strong>
                      <ul>
                        {current.unresolved.map((u) => (
                          <li key={u.stepNumber}>
                            Step {u.stepNumber} ({u.action}): {u.reason}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <pre className="code-view">{current.code}</pre>
                </section>
              ) : (
                <div className="empty-state">
                  <p>No script matches this filter.</p>
                </div>
              )}
            </div>
          )}
          {result && result.scripts.length > 0 && (
            <p className="hint run-hint">
              To run: put the file in a Playwright project and run <code>BASE_URL=https://your-qa-url npx playwright test</code>. Steps with gaps are skipped until fixed.
            </p>
          )}
        </>
      )}
    </div>
  );
};
