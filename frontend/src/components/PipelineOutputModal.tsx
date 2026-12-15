import React, { useEffect, useState } from 'react';
import { X, Download, Copy, Check, Loader2 } from 'lucide-react';
import { api } from '../api';

interface Props {
  projectId: string;
  featureId: string;
  onClose: () => void;
}

type Tab = 'locators' | 'testCases' | 'scripts' | 'all';
type Out = Awaited<ReturnType<typeof api.getPipelineOutput>>;

const TITLES: Record<Tab, string> = { locators: 'Locators', testCases: 'Test cases', scripts: 'Scripts', all: 'All three' };

/** What each stage produced for this feature, as plain text: read it here or copy it and paste it into a chat. */
export const PipelineOutputModal: React.FC<Props> = ({ projectId, featureId, onClose }) => {
  const [out, setOut] = useState<Out | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('locators');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    api.getPipelineOutput(projectId, featureId)
      .then((o) => active && setOut(o))
      .catch((e: unknown) => active && setError(e instanceof Error ? e.message : 'Could not load the pipeline output'));
    return () => { active = false; };
  }, [projectId, featureId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const text = !out ? '' : tab === 'all'
    ? `##### LOCATORS #####\n${out.locators}\n\n##### TEST CASES #####\n${out.testCases}\n\n##### SCRIPTS #####\n${out.scripts}`
    : out[tab];

  const copy = () => {
    void navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `pipeline-${tab}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Pipeline output" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal-container" style={{ maxWidth: '1100px' }}>
        <div className="modal-header">
          <div>
            <h3 style={{ fontSize: '1.2rem', fontWeight: 800, margin: 0 }}>Pipeline output (raw){out ? `: ${out.featureName}` : ''}</h3>
            {out && (
              <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: '0.25rem 0 0' }}>
                {out.counts.screens} screens, {out.counts.elements} elements found · {out.counts.testCases} approved test cases · {out.counts.ready} of {out.counts.scripts} scripts fully resolved
              </p>
            )}
          </div>
          <button type="button" onClick={onClose} className="btn-secondary" style={{ padding: '0.35rem', borderRadius: '6px' }} title="Close (Esc)" aria-label="Close">
            <X size={16} />
          </button>
        </div>
        <div className="res-chips" role="tablist" style={{ margin: '0.75rem 0' }}>
          {(Object.keys(TITLES) as Tab[]).map((t) => (
            <button key={t} type="button" role="tab" aria-selected={tab === t} className={`res-chip ${tab === t ? 'on' : ''}`} onClick={() => setTab(t)}>{TITLES[t]}</button>
          ))}
          <span style={{ flex: 1 }} />
          <button type="button" className="btn-secondary" onClick={copy} disabled={!out}>{copied ? <Check size={14} /> : <Copy size={14} />} {copied ? 'Copied' : 'Copy'}</button>
          <button type="button" className="btn-secondary" onClick={download} disabled={!out}><Download size={14} /> Download</button>
        </div>
        {error ? <p className="hint">{error}</p> : !out ? (
          <p className="hint"><Loader2 size={14} className="animate-spin" /> Loading…</p>
        ) : (
          <pre style={{ maxHeight: '65vh', overflow: 'auto', whiteSpace: 'pre-wrap', fontSize: '0.75rem', lineHeight: 1.5, margin: 0, padding: '0.75rem', background: 'var(--surface-2, rgba(127,127,127,0.08))', borderRadius: '8px' }}>{text}</pre>
        )}
      </div>
    </div>
  );
}
