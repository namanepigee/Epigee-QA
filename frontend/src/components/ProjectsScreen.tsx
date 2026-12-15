import React, { useState } from 'react';
import { Trash2, Plus } from 'lucide-react';
import { HealthData, ProjectData } from '../types';
import { navigate } from '../route';

interface ProjectsScreenProps {
  projects: ProjectData[];
  loading: boolean;
  health: HealthData | null;
  onCreate: (name: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
}

const ago = (iso: string) => {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days <= 0) return 'Updated today';
  if (days === 1) return 'Updated yesterday';
  if (days < 30) return `Updated ${days} days ago`;
  return `Updated ${new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}`;
};

export const ProjectsScreen: React.FC<ProjectsScreenProps> = ({ projects, loading, onCreate, onDelete }) => {
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 2) return;
    setBusy(true);
    try {
      await onCreate(trimmed);
      setName('');
    } catch {
      /* error toast raised by caller */
    } finally {
      setBusy(false);
    }
  };

  const open = (p: ProjectData) =>
    navigate(
      (p._count?.documents ?? 0) > 0
        ? { name: 'features', projectId: p.id }
        : { name: 'ingest', projectId: p.id }
    );

  return (
    <div className="home">
      <main className="page narrow">
        <div className="page-header">
          <div>
            <h1>Projects</h1>
            <p>One project per product. Upload a BRD and the test cases are generated for you.</p>
          </div>
        </div>

        <form className="create-row" onSubmit={submit}>
          <input
            className="text-input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="New project name, e.g. Mobile Banking"
            aria-label="Project name"
            maxLength={120}
          />
          <button type="submit" className="btn-primary" disabled={busy || name.trim().length < 2}>
            <Plus size={15} /> {busy ? 'Creating…' : 'Create project'}
          </button>
        </form>

        {!loading && projects.length === 0 && (
          <div className="empty-state">
            <h3>No projects yet</h3>
            <p>Name your first project above. You’ll upload its BRD on the next screen.</p>
          </div>
        )}

        <div className="project-list">
          {projects.map((p) => (
            <div key={p.id} style={{ position: 'relative' }}>
              <button type="button" className="project-card" onClick={() => open(p)}>
                <h3>{p.name}</h3>
                <div className="stats">
                  <span>
                    <strong>{p._count?.features ?? 0}</strong>features
                  </span>
                  <span>
                    <strong>{p._count?.documents ?? 0}</strong>BRDs
                  </span>
                  <span>
                    <strong>{p._count?.testCases ?? 0}</strong>test cases
                  </span>
                </div>
                <span className="updated">{ago(p.updatedAt)}</span>
              </button>
              <button
                type="button"
                className="btn-ghost btn-sm delete"
                style={{ position: 'absolute', top: 10, right: 10 }}
                aria-label={`Delete ${p.name}`}
                title="Delete project"
                onClick={() => setConfirmId(p.id)}
              >
                <Trash2 size={14} />
              </button>
              {confirmId === p.id && (
                <div className="confirm-strip" role="alertdialog" aria-label={`Delete ${p.name}?`}>
                  <span>
                    Delete <strong>{p.name}</strong> with its BRDs and {p._count?.testCases ?? 0} test cases? This can’t be undone.
                  </span>
                  <div className="row">
                    <button
                      type="button"
                      className="btn-danger btn-sm"
                      disabled={deleting}
                      onClick={async () => {
                        setDeleting(true);
                        try {
                          await onDelete(p.id);
                        } finally {
                          setDeleting(false);
                          setConfirmId(null);
                        }
                      }}
                    >
                      {deleting ? 'Deleting…' : 'Delete project'}
                    </button>
                    <button type="button" className="btn-secondary btn-sm" onClick={() => setConfirmId(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      </main>
    </div>
  );
};
