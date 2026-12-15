import React, { useState } from 'react';
import { FilePlus2, Loader2 } from 'lucide-react';
import { FeatureData, FeatureVersion } from '../types';
import { navigate } from '../route';

interface Props {
  projectId: string;
  feature: FeatureData;
  generatingId: string | null;
  onGenerate: (documentId: string, mode: 'auto' | 'full') => void;
}

const when = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

const Entry: React.FC<Props & { v: FeatureVersion; isFirst: boolean }> = ({ projectId, feature, v, isFirst, generatingId, onGenerate }) => {
  const [showDiff, setShowDiff] = useState(false);
  const s = v.changeSummary;
  const generated = (v._count?.requirements ?? 0) > 0 || !!s;
  const busy = generatingId === v.id;
  const diffTotal = s?.diff ? s.diff.addedCount + s.diff.removedCount + s.diff.unchangedCount : 0;

  return (
    <li className="audit-item">
      <span className={`audit-dot ${generated ? '' : 'pending'}`} aria-hidden />
      <div className="audit-body">
        <div className="audit-head">
          <span className="v">v{v.versionNumber}</span>
          <span className="audit-title">{v.changeNote || v.filename || v.title}</span>
          <span className="audit-when">{when(v.createdAt)}</span>
        </div>

        {!generated && (
          <div className="audit-line">
            <span>Saved, but test cases haven’t been generated yet.</span>
            <button type="button" className="btn-primary btn-sm" disabled={busy} onClick={() => onGenerate(v.id, 'auto')}>
              {busy ? 'Generating…' : 'Generate test cases'}
            </button>
          </div>
        )}

        {s && (
          <>
            <div className="audit-chips">
              {s.mode === 'full' && !s.comparedWithVersion && (
                <span className="chip">First version · {s.newCases.count} test cases written</span>
              )}
              {s.mode === 'full' && !!s.comparedWithVersion && (
                <span className="chip">Full rewrite · {s.newCases.count} test cases</span>
              )}
              {s.mode === 'incremental' && (
                <>
                  <span className="chip new">+{s.newCases.count} new</span>
                  {s.retired.length > 0 && <span className="chip retired">{s.retired.length} retired</span>}
                  {s.review.length > 0 && <span className="chip review">{s.review.length} to review</span>}
                  <span className="chip">{s.unchangedCases} unchanged</span>
                </>
              )}
            </div>
            <p className="audit-note">
              {s.mode === 'incremental' && s.diff
                ? `Compared with v${s.comparedWithVersion}: ${s.diff.addedCount} lines added, ${s.diff.removedCount} removed, ${s.diff.unchangedCount} unchanged${
                    diffTotal ? ` (${Math.round(((s.diff.addedCount + s.diff.removedCount) / diffTotal) * 100)}% of the BRD changed)` : ''
                  }. Only the changes were sent to the AI.`
                : s.reason || ''}
            </p>
            {s.mode === 'incremental' && s.diff && (s.diff.added.length > 0 || s.diff.removed.length > 0) && (
              <>
                <button type="button" className="link-btn" onClick={() => setShowDiff((x) => !x)}>
                  {showDiff ? 'Hide BRD changes' : 'Show BRD changes'}
                </button>
                {showDiff && (
                  <ul className="diff-list">
                    {s.diff.added.map((l, i) => (
                      <li key={`a${i}`} className="add">+ {l}</li>
                    ))}
                    {s.diff.removed.map((l, i) => (
                      <li key={`r${i}`} className="del">− {l}</li>
                    ))}
                  </ul>
                )}
              </>
            )}
            {[...s.retired.map((r) => ({ ...r, k: 'Retired' })), ...s.review.map((r) => ({ ...r, k: 'Review' }))].length > 0 && (
              <ul className="impact-list">
                {s.retired.map((r) => (
                  <li key={r.stableCode}><b>{r.stableCode}</b> retired — {r.reason}</li>
                ))}
                {s.review.map((r) => (
                  <li key={r.stableCode}><b>{r.stableCode}</b> needs review — {r.reason}</li>
                ))}
              </ul>
            )}
          </>
        )}

        {generated && !s && (
          <p className="audit-note">{isFirst ? 'First version.' : 'Generated before change tracking was added.'} {v._count?.requirements ?? 0} requirements.</p>
        )}

        <div className="audit-actions">
          {generated && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => navigate({ name: 'tests', projectId, featureId: feature.id, documentId: v.id })}
            >
              View cases from v{v.versionNumber}
            </button>
          )}
          {generated && (
            <button type="button" className="link-btn" disabled={busy} onClick={() => onGenerate(v.id, 'full')}>
              {busy ? <Loader2 size={13} className="animate-spin" /> : 'Regenerate everything'}
            </button>
          )}
        </div>
      </div>
    </li>
  );
};

export const VersionHistory: React.FC<Props> = (props) => {
  const versions = [...(props.feature.versions ?? [])].sort((a, b) => b.versionNumber - a.versionNumber);
  return (
    <div className="audit">
      <div className="audit-intro">
        <div>
          <h2>Version history</h2>
          <p>Every BRD upload for this feature. When a new version arrives, only what changed is sent to the AI — saving time and cost.</p>
        </div>
        <button type="button" className="btn-primary" onClick={() => navigate({ name: 'ingest', projectId: props.projectId, featureId: props.feature.id })}>
          <FilePlus2 size={15} /> Upload new BRD version
        </button>
      </div>
      <ol className="audit-list">
        {versions.map((v, i) => (
          <Entry key={v.id} v={v} isFirst={i === versions.length - 1} {...props} />
        ))}
      </ol>
    </div>
  );
};
