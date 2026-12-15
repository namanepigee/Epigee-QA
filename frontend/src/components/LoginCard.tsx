import React, { useCallback, useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { api } from '../api';
import { ConnectionData } from '../types';

/** What the person typed, for a feature that does not exist yet (saved onto the feature once it is created). */
export interface LoginDraft {
  baseUrl: string;
  username: string;
  password: string;
}

interface Props {
  projectId: string;
  /** The feature this URL and login belong to. Without one (a brand-new feature) the form only collects a draft: see onDraft. */
  featureId?: string;
  onDraft?: (draft: LoginDraft) => void;
  /** tells the screen whether the URL and a login with a saved password exist */
  onReady?: (ready: boolean) => void;
  onToast: (type: 'success' | 'error' | 'info', message: string) => void;
}

/**
 * The application URL and test login OF ONE FEATURE. It writes the same connection the Application screen of that feature uses. The password is encrypted on the server and is never shown or sent to the AI.
 */
export const LoginCard: React.FC<Props> = ({ projectId, featureId, onDraft, onReady, onToast }) => {
  const [conn, setConn] = useState<ConnectionData | null>(null);
  const [baseUrl, setBaseUrl] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const apply = useCallback(
    (c: ConnectionData) => {
      setConn(c);
      setBaseUrl(c.baseUrl);
      setUsername(c.logins[0]?.username ?? '');
      const ready = !!c.baseUrl && !!c.logins[0]?.username && !!c.logins[0]?.hasPassword;
      setEditing(!ready);
      onReady?.(ready);
    },
    [onReady]
  );

  useEffect(() => {
    if (!featureId) {
      setConn(null);
      setEditing(true);
      return;
    }
    api.getConnection(projectId, featureId).then(apply).catch(() => onReady?.(false));
  }, [projectId, featureId, apply, onReady]);

  // a feature that does not exist yet: report what was typed, nothing is saved until the feature is created
  useEffect(() => {
    if (featureId) return;
    onDraft?.({ baseUrl: baseUrl.trim(), username: username.trim(), password });
    onReady?.(/^https?:\/\//i.test(baseUrl.trim()) && !!username.trim() && !!password);
  }, [featureId, baseUrl, username, password, onDraft, onReady]);

  const first = conn?.logins[0];
  const save = async () => {
    setError('');
    const url = baseUrl.trim();
    const user = username.trim();
    if (!/^https?:\/\//i.test(url)) return setError('The application URL must start with http:// or https://');
    if (!user) return setError('Enter the username of the test login.');
    // the saved password belongs to the saved username: a different username needs its password typed again
    if (!password && !(first?.hasPassword && first.username === user)) return setError('Enter the password for this login.');
    setSaving(true);
    try {
      const rest = (conn?.logins ?? []).slice(1).map((l) => ({ role: l.role, username: l.username }));
      const saved = await api.saveConnection(projectId, featureId as string, {
        baseUrl: url,
        environment: conn?.environment || 'QA',
        logins: [{ role: first?.role || 'default', username: user, password: password || undefined }, ...rest]
      });
      setPassword('');
      apply(saved);
      onToast('success', 'Application login saved.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the login');
    } finally {
      setSaving(false);
    }
  };

  if (featureId && !conn) return null;

  if (featureId && conn && !editing) {
    return (
      <div className="version-banner" role="status" aria-label="Application login">
        <span>
          Tests sign in to <strong>{conn.baseUrl}</strong> as <strong>{first?.username}</strong> (password saved, never shown)
        </span>
        <button type="button" className="link-btn" onClick={() => setEditing(true)}>
          Change
        </button>
      </div>
    );
  }

  return (
    <section className="gap-box" aria-label="Application login">
      <strong>Application URL and test login for this feature</strong>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
        <label className="field grow" style={{ minWidth: 260 }}>
          <span>Application URL</span>
          <input className="text-input" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://sit.yourcompany.com" />
        </label>
        <label className="field">
          <span>Username</span>
          <input className="text-input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            className="text-input"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            placeholder={first?.hasPassword && first.username === username.trim() ? 'Saved. Leave blank to keep' : ''}
          />
        </label>
      </div>
      <p className="hint" style={{ margin: '6px 0' }}>The password is encrypted on the server. It is never shown again and never sent to the AI.</p>
      {error && <p role="alert" style={{ color: 'var(--status-deprecated-text)', margin: '4px 0' }}>{error}</p>}
      {featureId && conn && (
        <div className="block-actions">
          <button type="button" className="btn-primary btn-sm" disabled={saving} onClick={save}>
            {saving ? <Loader2 size={14} className="animate-spin" /> : null} Save login
          </button>
          {first?.hasPassword && (
            <button type="button" className="btn-secondary btn-sm" onClick={() => apply(conn)}>
              Cancel
            </button>
          )}
        </div>
      )}
    </section>
  );
};
