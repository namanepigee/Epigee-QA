import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Loader2, Plus, RefreshCw, Search, Trash2 } from 'lucide-react';
import { api } from '../api';
import { navigate } from '../route';
import { ConnectionLogin, DiscoveryRunData, RegistrySummary } from '../types';

interface Props {
  project: { id: string };
  /** the feature whose application this is (each feature has its own URL, login and screens) */
  feature: { id: string; name: string } | null;
  onToast: (type: 'success' | 'error' | 'info', message: string) => void;
}

const STATUS_WORDS: Record<string, string> = { validated: 'Checked', inferred: 'Likely (less certain)', unresolved: 'Not found' };

function describeRun(r: DiscoveryRunData): string {
  if (r.status === 'running') return r.scope === 'screen' ? `Looking at ${r.screenName || 'the screen'}…` : 'Looking through the application…';
  if (r.status === 'error') return r.message || 'Discovery failed.';
  const bits = [`${r.pages} screen${r.pages === 1 ? '' : 's'}`, `${r.elements} elements`];
  if (r.inferred) bits.push(`${r.inferred} less certain`);
  if (r.skippedUnresolved) bits.push(`${r.skippedUnresolved} not used`);
  return bits.join(' · ');
}

/** The one screen of the product's automation side: where the app is, how to sign in, and what discovery found. */
export const ApplicationScreen: React.FC<Props> = ({ project, feature, onToast }) => {
  const [baseUrl, setBaseUrl] = useState('');
  const [environment, setEnvironment] = useState('QA');
  const [logins, setLogins] = useState<ConnectionLogin[]>([]);
  const [registry, setRegistry] = useState<RegistrySummary | null>(null);
  const [runs, setRuns] = useState<DiscoveryRunData[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [screenPath, setScreenPath] = useState('');
  const timer = useRef<number | undefined>(undefined);

  const latest = runs[0];
  const running = latest?.status === 'running';

  const fid = feature?.id ?? '';

  const loadResults = useCallback(async () => {
    const [r, h] = await Promise.all([api.getRegistry(project.id, fid), api.listDiscoveries(project.id, fid)]);
    setRegistry(r);
    setRuns(h);
    return h[0];
  }, [project.id, fid]);

  const load = useCallback(async () => {
    if (!fid) return;
    setLoading(true);
    try {
      const c = await api.getConnection(project.id, fid);
      setBaseUrl(c.baseUrl);
      setEnvironment(c.environment || 'QA');
      setLogins(c.logins);
      await loadResults();
    } catch (err) {
      onToast('error', err instanceof Error ? err.message : 'Could not load the application settings');
    } finally {
      setLoading(false);
    }
  }, [project.id, fid, loadResults, onToast]);

  useEffect(() => {
    void load();
  }, [load]);

  // while a discovery runs, check on it every 3 seconds
  useEffect(() => {
    if (!running) return;
    timer.current = window.setInterval(() => {
      loadResults()
        .then((r) => {
          if (r && r.status !== 'running') onToast(r.status === 'done' ? 'success' : 'error', describeRun(r));
        })
        .catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(timer.current);
  }, [running, loadResults, onToast]);

  const setLogin = (i: number, patch: Partial<ConnectionLogin>) => setLogins((ls) => ls.map((l, idx) => (idx === i ? { ...l, ...patch } : l)));

  const save = async (): Promise<boolean> => {
    setSaving(true);
    try {
      const saved = await api.saveConnection(project.id, fid, {
        baseUrl: baseUrl.trim(),
        environment: environment.trim() || 'QA',
        logins: logins.filter((l) => l.role.trim()).map((l) => ({ role: l.role.trim(), username: l.username.trim(), password: l.password || undefined }))
      });
      setLogins(saved.logins);
      onToast('success', 'Saved.');
      return true;
    } catch (err) {
      onToast('error', err instanceof Error ? err.message : 'Could not save');
      return false;
    } finally {
      setSaving(false);
    }
  };

  const discover = async (screen?: { screenPath: string; screenName?: string }) => {
    if (!(await save())) return;
    try {
      const run = await api.startDiscovery(project.id, fid, screen);
      setRuns((rs) => [run, ...rs.filter((r) => r.id !== run.id)]);
      onToast('info', screen ? 'Looking at that screen. This takes a minute.' : 'Discovery started. This can take several minutes.');
    } catch (err) {
      onToast('error', err instanceof Error ? err.message : 'Could not start discovery');
    }
  };

  const forget = async (path: string) => {
    try {
      setRegistry(await api.deleteDiscoveredScreen(project.id, fid, path));
    } catch (err) {
      onToast('error', err instanceof Error ? err.message : 'Could not remove the screen');
    }
  };

  if (!feature) {
    return (
      <div className="page narrow">
        <div className="empty-state">
          <h3>Open a feature first</h3>
          <p>Each feature has its own application URL, test login and discovered screens.</p>
          <button type="button" className="btn-secondary" onClick={() => navigate({ name: 'features', projectId: project.id })}>Go to features</button>
        </div>
      </div>
    );
  }

  return (
    <div className="page narrow">
      <div className="page-header">
        <div>
          <h1>Application: {feature.name}</h1>
          <p>Where this feature's application runs and how to sign in. The screens, buttons and fields below are found automatically by looking at the real application. Nothing needs to be uploaded.</p>
        </div>
      </div>

      <section className="card-block">
        <h2>Application</h2>
        <div className="form-row">
          <label className="field grow">
            <span>Application URL</span>
            <input className="text-input" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://qa.yourcompany.com" disabled={loading} />
          </label>
          <label className="field">
            <span>Environment</span>
            <input className="text-input" value={environment} onChange={(e) => setEnvironment(e.target.value)} placeholder="QA" disabled={loading} />
          </label>
        </div>
        <p className="hint">Use a test environment. Discovery and test runs are never pointed at production.</p>
      </section>

      <section className="card-block">
        <div className="block-head">
          <h2>Test logins</h2>
          <button type="button" className="btn-secondary btn-sm" onClick={() => setLogins((l) => [...l, { role: '', username: '', password: '' }])}>
            <Plus size={13} /> Add login
          </button>
        </div>
        <p className="hint">One login per role the tests use. The first one is used to look through the application. Passwords are encrypted in the database and are never shown again or sent to the AI.</p>
        {logins.length === 0 ? (
          <p className="muted-line">No logins yet.</p>
        ) : (
          <div className="login-list">
            {logins.map((l, i) => (
              <div className="login-row" key={i}>
                <input className="text-input" aria-label={`Role ${i + 1}`} placeholder="Role" value={l.role} onChange={(e) => setLogin(i, { role: e.target.value })} />
                <input className="text-input" aria-label={`Username ${i + 1}`} placeholder="Username" value={l.username} onChange={(e) => setLogin(i, { username: e.target.value })} autoComplete="off" />
                <input
                  className="text-input"
                  aria-label={`Password ${i + 1}`}
                  type="password"
                  placeholder={l.hasPassword ? 'Saved. Leave blank to keep' : 'Password'}
                  value={l.password ?? ''}
                  onChange={(e) => setLogin(i, { password: e.target.value })}
                  autoComplete="new-password"
                />
                <button type="button" className="btn-ghost btn-sm" aria-label={`Remove login ${i + 1}`} onClick={() => setLogins((ls) => ls.filter((_, idx) => idx !== i))}>
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
          </div>
        )}
        <div className="block-actions">
          <button type="button" className="btn-secondary" disabled={saving || loading} onClick={() => void save()}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </section>

      <section className="card-block">
        <div className="block-head">
          <h2>Screens and elements</h2>
          <button type="button" className="btn-primary btn-sm" disabled={running || loading || !baseUrl.trim()} onClick={() => void discover()} data-testid="discover-all">
            {running ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />} {registry && registry.screens.length ? 'Discover again' : 'Discover application'}
          </button>
        </div>
        <p className="hint">The program signs in, visits the screens and finds a reliable way to reach every button, field and column. It only looks. It never submits, saves or deletes anything while exploring.</p>

        {latest && (
          <p className={`hint ${latest.status === 'error' ? 'trace-note' : ''}`} role="status">
            {latest.status === 'running' && <Loader2 size={13} className="animate-spin" />} Last discovery ({latest.scope === 'screen' ? latest.screenName || 'one screen' : 'whole application'}): {describeRun(latest)}
          </p>
        )}
        {latest?.notes?.length ? (
          <ul className="registry-screens">
            {latest.notes.slice(0, 5).map((n, i) => (
              <li key={i}><span className="muted-line">{n}</span></li>
            ))}
          </ul>
        ) : null}

        {registry && registry.screens.length > 0 ? (
          <div className="registry-summary">
            <div className="registry-head">
              <span className="muted-line">{registry.screens.length} screens · {registry.totalElements} elements</span>
            </div>
            <ul className="registry-screens">
              {registry.screens.map((s) => (
                <li key={s.path} style={{ display: 'block' }}>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <button type="button" className="btn-ghost btn-sm" aria-label={`${open[s.path] ? 'Hide' : 'Show'} ${s.name}`} onClick={() => setOpen((o) => ({ ...o, [s.path]: !o[s.path] }))}>
                      {open[s.path] ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                    </button>
                    <strong>{s.name}</strong>
                    <code>{s.path}</code>
                    <span className="muted-line">{s.elements} elements</span>
                    <span style={{ flex: 1 }} />
                    <button type="button" className="btn-ghost btn-sm" disabled={running} title="Look at this screen again" aria-label={`Re-discover ${s.name}`} onClick={() => void discover({ screenPath: s.path, screenName: s.name })}>
                      <RefreshCw size={13} />
                    </button>
                    <button type="button" className="btn-ghost btn-sm" disabled={running} title="Forget this screen" aria-label={`Forget ${s.name}`} onClick={() => void forget(s.path)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                  {open[s.path] && (
                    <ul className="registry-screens" style={{ marginLeft: 28 }}>
                      {s.elementList.map((e, i) => (
                        <li key={`${e.name}-${i}`}>
                          <span>{e.name}</span>
                          <span className="chip">{e.type}</span>
                          <span className="muted-line">{e.locator}</span>
                          {e.status !== 'validated' && <span className="chip">{STATUS_WORDS[e.status] ?? e.status}</span>}
                          {e.note && <span className="muted-line">{e.note}</span>}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="muted-line">{loading ? 'Loading…' : 'Nothing discovered yet. Save the URL and a login, then choose Discover application.'}</p>
        )}

        <div className="form-row" style={{ marginTop: 12 }}>
          <label className="field grow">
            <span>Only one screen (a path such as /payments)</span>
            <input className="text-input" value={screenPath} onChange={(e) => setScreenPath(e.target.value)} placeholder="/payments" disabled={running} />
          </label>
          <button type="button" className="btn-secondary" disabled={running || !screenPath.trim() || !baseUrl.trim()} onClick={() => void discover({ screenPath: screenPath.trim() })}>
            Discover this screen
          </button>
        </div>
      </section>
    </div>
  );
};
