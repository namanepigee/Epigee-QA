import React, { useEffect, useState } from 'react';
import { X, Download, Copy, Check, AlertTriangle } from 'lucide-react';
import { api } from '../api';
import { EngineOutputFile } from '../types';

interface Props {
  projectId: string;
  featureId: string;
  projectName: string;
  onClose: () => void;
}

/** Shows the discovery output exactly as the engine wrote it (one JSON file per page). Nothing is re-shaped. */
export const LocatorOutputModal: React.FC<Props> = ({ projectId, featureId, onClose }) => {
  const [files, setFiles] = useState<EngineOutputFile[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [engineFile, setEngineFile] = useState('');
  const [engineJson, setEngineJson] = useState('');
  const [engineLoading, setEngineLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    api.listEngineOutput(projectId, featureId).then((f) => {
      if (!active) return;
      setFiles(f);
      if (f[0]) setEngineFile(f[0].file);
    }).catch((e: unknown) => active && setError(e instanceof Error ? e.message : 'Could not load the discovery output'))
      .finally(() => active && setLoadingList(false));
    return () => { active = false; };
  }, [projectId, featureId]);

  useEffect(() => {
    if (!engineFile) return;
    let active = true;
    setEngineLoading(true);
    api.getEngineOutput(projectId, featureId, engineFile)
      .then((d) => active && setEngineJson(JSON.stringify(d, null, 2)))
      .catch((e: unknown) => active && setError(e instanceof Error ? e.message : 'Could not load the file'))
      .finally(() => active && setEngineLoading(false));
    return () => { active = false; };
  }, [engineFile, projectId, featureId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const copy = () => {
    void navigator.clipboard.writeText(engineJson);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const download = () => {
    const blob = new Blob([engineJson], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = engineFile || 'discovery-output.json';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Discovery output" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal-container" style={{ maxWidth: '980px' }}>
        <div className="modal-header">
          <div>
            <h3 style={{ fontSize: '1.2rem', fontWeight: 800, margin: 0 }}>Discovery output</h3>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: '0.25rem 0 0' }}>
              The page files exactly as the discovery engine wrote them (schema 1.2: elements, states, transitions, every locator tried).
            </p>
          </div>
          <button type="button" onClick={onClose} className="btn-secondary" style={{ padding: '0.35rem', borderRadius: '6px' }} title="Close (Esc)" aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          {error && (
            <div role="alert" style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', marginBottom: '1rem', color: 'var(--status-deprecated-text)' }}>
              <AlertTriangle size={16} /> {error}
            </div>
          )}
          {loadingList && <p className="hint">Loading…</p>}
          {!loadingList && files.length === 0 && !error && <p className="hint">Nothing has been discovered for this application yet.</p>}
          {files.length > 0 && (
            <>
              <select aria-label="Engine output file" value={engineFile} onChange={(e) => setEngineFile(e.target.value)} style={{ marginBottom: '0.75rem' }}>
                {files.map((f) => (
                  <option key={f.file} value={f.file}>
                    {f.url ?? f.file} · {f.elements} elements, {f.states} states, {f.transitions} transitions
                  </option>
                ))}
              </select>
              <pre
                style={{
                  background: 'var(--bg-subtle)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-md)', padding: '1rem',
                  fontFamily: 'var(--font-mono)', fontSize: '0.8rem', maxHeight: '440px', overflow: 'auto', whiteSpace: 'pre'
                }}
              >
                <code>{engineLoading ? 'Loading…' : engineJson}</code>
              </pre>
            </>
          )}
        </div>

        <div className="modal-footer" style={{ justifyContent: 'flex-end' }}>
          <div style={{ display: 'flex', gap: '0.6rem' }}>
            <button type="button" className="btn-secondary" onClick={copy} disabled={!engineJson}>
              {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? 'Copied' : 'Copy JSON'}
            </button>
            <button type="button" className="btn-primary" onClick={download} disabled={!engineJson}>
              <Download size={14} /> Download .json
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
