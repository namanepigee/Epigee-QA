import { useEffect, useRef, useState } from 'react';
import { Loader2, Paperclip, Trash2 } from 'lucide-react';
import { api } from '../api';
import { TestFileInfo } from '../types';

function sizeOf(bytes: number): string {
  return bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** Files that tests attach in a file dialog (for example the statement an upload screen takes). Kept per project. */
export function TestFilesCard({ projectId, onError }: { projectId: string; onError: (message: string) => void }) {
  const [files, setFiles] = useState<TestFileInfo[]>([]);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const load = () => {
    api.listTestFiles(projectId).then(setFiles).catch(() => setFiles([]));
  };
  useEffect(load, [projectId]);

  const add = async (list: FileList | null) => {
    if (!list || list.length === 0) return;
    setBusy(true);
    try {
      for (const f of Array.from(list)) await api.addTestFile(projectId, f);
      load();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Could not add the file');
    } finally {
      setBusy(false);
      if (input.current) input.current.value = '';
    }
  };

  const remove = async (name: string) => {
    try {
      await api.deleteTestFile(projectId, name);
      load();
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Could not remove the file');
    }
  };

  return (
    <section className="card ingest-section">
      <div className="ingest-head">
        <h2>Files for upload tests</h2>
        <span className="tag-optional">Optional</span>
      </div>
      <p className="hint">
        If the application has an upload screen, add the file the tests should attach (for example a statement .xlsx). A step such as
        “Select file statement.xlsx in the dialog” uses the file with that name. A test whose file is missing is reported as blocked and says which file to add.
      </p>
      <div>
        <input ref={input} type="file" multiple hidden onChange={(e) => add(e.target.files)} aria-label="Add test files" />
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => input.current?.click()}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Paperclip size={14} />} Add files
        </button>
      </div>
      {files.length > 0 && (
        <ul className="plain-list" aria-label="Test files">
          {files.map((f) => (
            <li key={f.name} style={{ display: 'flex', gap: '0.6rem', alignItems: 'center' }}>
              <span>{f.name}</span>
              <span className="hint">{sizeOf(f.size)}</span>
              <button type="button" className="btn btn-ghost" aria-label={`Remove ${f.name}`} onClick={() => remove(f.name)}>
                <Trash2 size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
