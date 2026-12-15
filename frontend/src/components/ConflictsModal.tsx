import React, { useEffect, useState } from 'react';
import { AlertTriangle, Loader2, Undo2, X } from 'lucide-react';
import { api } from '../api';
import { ConflictCaseData, ConflictData, ConflictDecision } from '../types';
import { SourceChips } from './SourceChips';

interface ConflictsModalProps {
  projectId: string;
  featureId?: string;
  documentId?: string;
  onClose: () => void;
  /** called after a decision so the lists behind the popup can reload */
  onChanged: () => void;
}

type Filter = 'OPEN' | 'RESOLVED' | 'ALL';

function Side({ title, text, cases, kept, recommended }: { title: string; text: string; cases: ConflictCaseData[]; kept: boolean | null; recommended?: boolean }) {
  return (
    <div className={`cf-side${kept === true ? ' kept' : ''}${kept === false ? ' dropped' : ''}`}>
      <div className="cf-side-head">
        <h4>{title}</h4>
        {recommended && kept === null && <span className="cf-tag" title="The BRD / user manual has priority over screenshots">Recommended</span>}
        {kept === true && <span className="cf-tag">Kept</span>}
        {kept === false && <span className="cf-tag out">Dropped</span>}
      </div>
      <p className="cf-quote">{text || 'Nothing stated.'}</p>
      {cases.length === 0 ? (
        <p className="hint">No test case on this side.</p>
      ) : (
        cases.map((c) => (
          <div key={c.id} className={`cf-case${c.dropped ? ' is-dropped' : ''}`}>
            <div className="cf-case-top">
              <span className="tc-code">{c.stableCode}</span>
              <SourceChips sources={c.sources} />
            </div>
            <div className="cf-case-title">{c.title}</div>
            {c.expectedResult && <div className="cf-case-exp"><span className="pre-label">Expected</span> {c.expectedResult}</div>}
          </div>
        ))
      )}
    </div>
  );
}

/** Pop-up: every conflict between the uploaded inputs, the two versions side by side, and the person's decision. */
export const ConflictsModal: React.FC<ConflictsModalProps> = ({ projectId, featureId, documentId, onClose, onChanged }) => {
  const [items, setItems] = useState<ConflictData[] | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>('OPEN');

  useEffect(() => {
    let alive = true;
    api
      .getConflicts(projectId, { featureId, documentId })
      .then((d) => {
        if (!alive) return;
        setItems(d.conflicts);
        if (d.open === 0 && d.resolved > 0) setFilter('ALL');
      })
      .catch((e) => alive && setError(e instanceof Error ? e.message : 'Could not load the conflicts'));
    return () => {
      alive = false;
    };
  }, [projectId, featureId, documentId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const decide = async (c: ConflictData, decision: ConflictDecision) => {
    const key = `${c.documentId}:${c.id}`;
    setBusy(key);
    setError('');
    try {
      const updated = await api.resolveConflict(c.documentId, c.id, decision);
      setItems((all) => (all ?? []).map((x) => (x.documentId === c.documentId && x.id === c.id ? updated : x)));
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the decision');
    } finally {
      setBusy(null);
    }
  };

  const all = items ?? [];
  const open = all.filter((c) => c.status !== 'RESOLVED').length;
  const shown = all.filter((c) => filter === 'ALL' || (filter === 'OPEN' ? c.status !== 'RESOLVED' : c.status === 'RESOLVED'));

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="conflicts-title"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="modal-container cf-modal">
        <div className="modal-header">
          <div>
            <h3 id="conflicts-title" className="cf-title">
              <AlertTriangle size={18} /> Conflicts between your inputs
            </h3>
            <p className="hint">Two inputs say different things about the same item, so both versions were written as test cases. The BRD / user manual has priority over screenshots, so that version is marked Recommended. Choose the one to carry forward.</p>
          </div>
          <button type="button" className="btn-secondary" onClick={onClose} aria-label="Close conflicts" title="Close (Esc)">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          {error && <div className="alert-error" role="alert">{error}</div>}
          {!items && !error && <p className="progress-line"><Loader2 size={16} className="animate-spin" /> Loading conflicts…</p>}
          {items && (
            <>
              <div className="seg" role="group" aria-label="Show conflicts">
                {(['OPEN', 'RESOLVED', 'ALL'] as Filter[]).map((f) => (
                  <button key={f} type="button" className={filter === f ? 'active' : ''} aria-pressed={filter === f} onClick={() => setFilter(f)}>
                    {f === 'OPEN' ? `Open (${open})` : f === 'RESOLVED' ? `Decided (${all.length - open})` : `All (${all.length})`}
                  </button>
                ))}
              </div>
              {shown.length === 0 ? (
                <div className="empty-state">
                  <h3>{all.length === 0 ? 'No conflicts' : filter === 'OPEN' ? 'No open conflicts' : 'Nothing here'}</h3>
                  <p>{all.length === 0 ? 'Your inputs agree with each other.' : 'Every conflict has been decided.'}</p>
                </div>
              ) : (
                shown.map((c) => {
                  const key = `${c.documentId}:${c.id}`;
                  const working = busy === key;
                  const decided = c.status === 'RESOLVED';
                  const docCases = c.cases.filter((x) => x.side === 'document');
                  const otherCases = c.cases.filter((x) => x.side === 'other');
                  return (
                    <section key={key} className="cf-card" aria-label={`Conflict ${c.id}`}>
                      <div className="cf-card-head">
                        <span className="tc-code">{c.id}</span>
                        <strong>{c.item}</strong>
                        <span className="ver-chip" title="BRD version">v{c.versionNumber}</span>
                        <span className={`res-pill ${decided ? 'passed' : 'blocked'}`}>{decided ? 'Decided' : 'Open'}</span>
                      </div>
                      <div className="cf-grid">
                        <Side
                          title={`${c.documentSource} says`}
                          text={c.documentSays}
                          cases={docCases}
                          recommended
                          kept={decided && c.decision ? c.decision === 'DOCUMENT' : null}
                        />
                        <Side
                          title={`${c.otherSource} ${c.otherSource === 'Screenshot' ? 'shows' : 'says'}`}
                          text={c.otherSays}
                          cases={otherCases}
                          kept={decided && c.decision ? c.decision === 'OTHER' : null}
                        />
                      </div>
                      <div className="cf-actions">
                        {working && <Loader2 size={16} className="animate-spin" aria-label="Saving" />}
                        <button type="button" className="btn-secondary btn-sm" disabled={working} onClick={() => decide(c, 'DOCUMENT')}>
                          Keep the {c.documentSource} version
                        </button>
                        <button type="button" className="btn-secondary btn-sm" disabled={working} onClick={() => decide(c, 'OTHER')}>
                          Keep the {c.otherSource} version
                        </button>
                        {decided && (
                          <button type="button" className="link-btn" disabled={working} onClick={() => decide(c, 'REOPEN')}>
                            <Undo2 size={14} /> Undo decision
                          </button>
                        )}
                      </div>
                      {decided && (
                        <p className="hint">
                          Kept the {c.decision === 'DOCUMENT' ? c.documentSource : c.otherSource} version. The other test case is dropped (shown under the Deprecated status) and can be brought back.
                        </p>
                      )}
                    </section>
                  );
                })
              )}
            </>
          )}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn-primary" onClick={onClose}>Done</button>
        </div>
      </div>
    </div>
  );
};
