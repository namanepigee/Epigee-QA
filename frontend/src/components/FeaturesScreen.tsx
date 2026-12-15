import React, { useState } from 'react';
import { FilePlus2, History, Layers, ListChecks, Trash2 } from 'lucide-react';
import { FeatureData, ProjectData } from '../types';
import { navigate } from '../route';

interface Props {
  project: ProjectData;
  features: FeatureData[];
  loading: boolean;
  onDelete: (featureId: string) => Promise<void>;
}

const day = (iso?: string) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '');

export const FeaturesScreen: React.FC<Props> = ({ project, features, loading, onDelete }) => {
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  return (
  <div className="page">
    <div className="page-header">
      <div>
        <h1>Features</h1>
        <p>Each feature has its own BRD versions and test cases. Open one to review its tests.</p>
      </div>
      <div className="page-actions">
        <button type="button" className="btn-primary" onClick={() => navigate({ name: 'ingest', projectId: project.id })}>
          <FilePlus2 size={15} /> Upload BRD
        </button>
      </div>
    </div>

    {features.length === 0 ? (
      <div className="empty-state">
        <h3>{loading ? 'Loading…' : 'No features yet'}</h3>
        {!loading && (
          <>
            <p>Upload a BRD and it becomes a feature, with its test cases. New versions of the same BRD are compared, so only changes are tested again.</p>
            <button type="button" className="btn-primary" onClick={() => navigate({ name: 'ingest', projectId: project.id })}>
              <FilePlus2 size={15} /> Upload your first BRD
            </button>
          </>
        )}
      </div>
    ) : (
      <div className="feature-grid">
        {features.map((f) => {
          const c = f.statusCounts;
          const total = f._count?.testCases ?? 0;
          const approved = c?.APPROVED ?? 0;
          const pct = total ? Math.round((approved / total) * 100) : 0;
          const versions = f.versions?.length ?? 0;
          return (
            <article className="feature-card" key={f.id}>
              <button
                type="button"
                className="feature-card-main"
                onClick={() => navigate({ name: 'pipeline', projectId: project.id, featureId: f.id })}
                aria-label={`Open ${f.name}`}
              >
                <span className="feature-card-icon">
                  <Layers size={16} />
                </span>
                <span className="feature-card-title">{f.name}</span>
                {total === 0 && <span className="chip review">Test cases not generated yet</span>}
                <span className="feature-card-sub">
                  {f.latestVersion ? `v${f.latestVersion.versionNumber} · ${day(f.latestVersion.createdAt)}` : 'No BRD yet'}
                  {versions > 1 ? ` · ${versions} versions` : ''}
                </span>
                <span className="feature-card-stats">
                  <span>
                    <strong>{total}</strong> test cases
                  </span>
                  <span className="ok">
                    <strong>{approved}</strong> approved
                  </span>
                  <span>
                    <strong>{(c?.DRAFT ?? 0) + (c?.REVIEWED ?? 0)}</strong> to review
                  </span>
                </span>
                <span className="feature-progress" aria-hidden>
                  <span style={{ width: `${pct}%` }} />
                </span>
              </button>
              <div className="feature-card-actions">
                <button type="button" className="link-btn" onClick={() => navigate({ name: 'tests', projectId: project.id, featureId: f.id })}>
                  <ListChecks size={13} /> {total === 0 ? 'Generate test cases' : 'Test cases'}
                </button>
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => navigate({ name: 'tests', projectId: project.id, featureId: f.id, tab: 'history' })}
                >
                  <History size={13} /> Versions
                </button>
                <button type="button" className="link-btn" onClick={() => navigate({ name: 'ingest', projectId: project.id, featureId: f.id })}>
                  <FilePlus2 size={13} /> New version
                </button>
                <button type="button" className="link-btn danger" onClick={() => setConfirmId(f.id)} aria-label={`Delete ${f.name}`}>
                  <Trash2 size={13} /> Delete
                </button>
              </div>
              {confirmId === f.id && (
                <div className="confirm-strip" role="alertdialog" aria-label={`Delete ${f.name}?`}>
                  <span>
                    Delete <strong>{f.name}</strong> with {versions || 'its'} BRD version{versions === 1 ? '' : 's'} and {total} test case{total === 1 ? '' : 's'}
                    {approved > 0 ? `, including ${approved} approved` : ''}? This can’t be undone.
                  </span>
                  <div className="row">
                    <button
                      type="button"
                      className="btn-danger btn-sm"
                      disabled={deleting}
                      onClick={async () => {
                        setDeleting(true);
                        try {
                          await onDelete(f.id);
                        } finally {
                          setDeleting(false);
                          setConfirmId(null);
                        }
                      }}
                    >
                      {deleting ? 'Deleting…' : 'Delete feature'}
                    </button>
                    <button type="button" className="btn-secondary btn-sm" onClick={() => setConfirmId(null)} disabled={deleting}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </article>
          );
        })}
      </div>
    )}
  </div>
  );
};
