import React, { useEffect, useMemo, useRef, useState } from 'react';
import { FileText, BookOpen, Database, Image as ImageIcon, Loader2 } from 'lucide-react';
import { api } from '../api';
import { FeatureData, ProjectData } from '../types';
import { LoginCard, LoginDraft } from './LoginCard';
import { TestFilesCard } from './TestFilesCard';

interface IngestScreenProps {
  project: ProjectData;
  features: FeatureData[];
  initialFeatureId?: string;
  /** the pipeline run was started: the app shows it */
  onStarted: (result: { featureId: string | null | undefined; documentId: string; duplicateOfVersion: number | null; message: string }) => void;
  onError: (message: string) => void;
  onUploaded?: () => void;
}

const MAX_SCREENS = 6;
const fmtSize = (n: number) =>
  n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;

/** "Fund_Transfer_BRD_v2.docx" -> "Fund Transfer" */
const featureFromFilename = (filename: string) =>
  filename
    .replace(/\.[^/.]+$/, '')
    .replace(/[_-]+/g, ' ')
    .replace(/\b(brd|business requirements?( document)?|requirements?|user (manual|guide)|manual|ver(sion)?\.?\s*\d+(\.\d+)*|v\d+(\.\d+)*)\b/gi, '')
    .replace(/\s+/g, ' ')
    .trim();

export const IngestScreen: React.FC<IngestScreenProps> = ({ project, features, initialFeatureId, onStarted, onError, onUploaded }) => {
  // the application (URL + saved login) and the confirmation that it is a TEST environment
  const [appReady, setAppReady] = useState(false);
  const [testEnv, setTestEnv] = useState(false);
  // what was typed for a feature that does not exist yet; saved onto the feature as soon as it is created
  const [draft, setDraft] = useState<LoginDraft | null>(null);
  // Set once the BRD is saved, so a failed generation can be retried without uploading again
  const [saved, setSaved] = useState<{ documentId: string; featureId?: string | null; versionNumber: number; duplicateOfVersion: number | null } | null>(null);
  const [featureName, setFeatureName] = useState('');
  const [nameTouched, setNameTouched] = useState(false);
  // at least one of the two; when both are given the AI reads them together and writes one set of test cases
  const [brdFile, setBrdFile] = useState<File | null>(null);
  const [manualFile, setManualFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [schemaMode, setSchemaMode] = useState<'paste' | 'file'>('paste');
  const [schemaFile, setSchemaFile] = useState<File | null>(null);
  const [schemaText, setSchemaText] = useState('');
  const [screens, setScreens] = useState<File[]>([]);
  const [screenNotes, setScreenNotes] = useState('');
  const [changeNote, setChangeNote] = useState('');
  const [useCases, setUseCases] = useState('');
  const [dataNotes, setDataNotes] = useState('');
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'starting'>('idle');
  const brdInput = useRef<HTMLInputElement>(null);
  const manualInput = useRef<HTMLInputElement>(null);
  const screenInput = useRef<HTMLInputElement>(null);
  const schemaInput = useRef<HTMLInputElement>(null);

  // Arriving from "New version" on a feature pre-fills it
  useEffect(() => {
    if (!initialFeatureId) return;
    const f = features.find((x) => x.id === initialFeatureId);
    if (f) {
      setFeatureName(f.name);
      setNameTouched(true);
    }
  }, [initialFeatureId, features]);

  const typed = featureName.trim();
  const existing = useMemo(
    () => features.find((f) => f.name.toLowerCase() === typed.toLowerCase()),
    [features, typed]
  );
  const nextVersion = (existing?.latestVersion?.versionNumber ?? 0) + 1;

  const hasSchema = schemaMode === 'file' ? !!schemaFile : schemaText.trim().length > 0;
  const hasScreens = screens.length > 0;
  const hasDocument = !!brdFile || !!manualFile;
  const docLabel = brdFile && manualFile ? 'BRD + user manual' : manualFile ? 'User manual' : 'BRD';
  const source = [docLabel, hasSchema && 'DB schema', hasScreens && 'UI screens'].filter(Boolean).join(' + ');
  const busy = phase !== 'idle';
  const canSubmit = (!!saved || (hasDocument && typed.length > 0)) && appReady && testEnv && !busy;

  const pickDocument = (file: File, type: 'BRD' | 'USER_MANUAL') => {
    if (type === 'USER_MANUAL') setManualFile(file);
    else setBrdFile(file);
    if (!nameTouched && !typed) setFeatureName(featureFromFilename(file.name));
  };

  const addScreens = (list: FileList | null) => {
    if (!list) return;
    const imgs = Array.from(list).filter((f) => f.type.startsWith('image/'));
    setScreens((prev) => [...prev, ...imgs].slice(0, MAX_SCREENS));
  };

  const thumbs = useMemo(() => screens.map((f) => ({ f, url: URL.createObjectURL(f) })), [screens]);
  useEffect(() => () => thumbs.forEach((t) => URL.revokeObjectURL(t.url)), [thumbs]);

  const submit = async () => {
    if (!canSubmit) return;
    let current = saved;
    try {
      if (!current) {
        if (!hasDocument) return;
        setPhase('uploading');
        const up = await api.uploadVersion(
          existing
            ? { projectId: project.id, featureId: existing.id }
            : { projectId: project.id, featureName: typed },
          { brd: brdFile ?? undefined, manual: manualFile ?? undefined },
          {
            changeNote: changeNote.trim() || undefined,
            dbSchemaFile: schemaMode === 'file' && schemaFile ? schemaFile : undefined,
            dbSchemaText: schemaMode === 'paste' && schemaText.trim() ? schemaText : undefined,
            screenFiles: screens.length ? screens : undefined,
            screenNotes: screens.length && screenNotes.trim() ? screenNotes.trim() : undefined,
            useCasesText: useCases.trim() || undefined,
            testDataRequirementsText: dataNotes.trim() || undefined
          }
        );
        current = {
          documentId: up.document.id,
          featureId: up.document.featureId,
          versionNumber: up.document.versionNumber,
          duplicateOfVersion: up.extraction.duplicateOfVersion
        };
        // a new feature: its URL and login were only typed so far, they are saved onto the feature now
        if (!existing && current.featureId && draft && draft.baseUrl && draft.username && draft.password) {
          await api.saveConnection(project.id, current.featureId, {
            baseUrl: draft.baseUrl,
            environment: 'QA',
            logins: [{ role: 'default', username: draft.username, password: draft.password }]
          });
        }
        setSaved(current);
        onUploaded?.();
      }
      setPhase('starting');
      // one run: discover the application first, then write the test cases with its real elements, then review
      await api.startPipeline(project.id, {
        documentId: current.documentId,
        featureId: current.featureId ?? undefined,
        options: { approval: 'manual', locatorSource: 'discovery', regenerate: false, aiAssertions: false, testEnvironmentConfirmed: true, rediscover: false, skipLocators: false }
      });
      onStarted({
        featureId: current.featureId,
        documentId: current.documentId,
        duplicateOfVersion: current.duplicateOfVersion,
        message: 'Started. The application is explored first, then the test cases are written from it.'
      });
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Could not start the run');
      setPhase('idle');
    }
  };

  return (
    <div className="page narrow">
      <div className="page-header">
        <div>
          <h1>New feature</h1>
          <p>
            Enter the application and a test login, then upload a BRD or a user manual. The application is explored first, so the test cases use its real screens and fields. The schema and screens are optional.
          </p>
        </div>
      </div>

      <div className="ingest-stack">
        {/* Application and test login: saved once, used when the tests are run */}
        <LoginCard projectId={project.id} featureId={existing?.id} onDraft={setDraft} onReady={setAppReady} onToast={(t, m) => { if (t === 'error') onError(m); }} />
        <label className="check-inline" style={{ margin: '4px 0 8px' }}>
          <input type="checkbox" checked={testEnv} onChange={(e) => setTestEnv(e.target.checked)} aria-label="This is a test environment" />{' '}
          This is a test environment, not production. The application is explored by signing in and looking only: nothing is submitted, saved or deleted.
        </label>

        {/* Feature */}
        <section className="card ingest-section">
          <div>
            <label className="input-label" htmlFor="feature-name">
              Which feature is this for?
            </label>
            <input
              id="feature-name"
              className="text-input"
              value={featureName}
              onChange={(e) => {
                setFeatureName(e.target.value);
                setNameTouched(true);
              }}
              placeholder="e.g. Fund transfer"
              maxLength={120}
              disabled={busy}
            />
            {features.length > 0 && (
              <div className="feature-chips" role="group" aria-label="Existing features">
                {features.map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    className={`pick-chip ${existing?.id === f.id ? 'active' : ''}`}
                    onClick={() => {
                      setFeatureName(f.name);
                      setNameTouched(true);
                    }}
                    disabled={busy}
                  >
                    {f.name}
                  </button>
                ))}
              </div>
            )}
            <p className="hint" style={{ marginTop: '0.5rem' }}>
              {existing
                ? `Adds v${nextVersion} to “${existing.name}” and keeps earlier versions.`
                : typed
                  ? `New feature “${typed}” — this will be v1.`
                  : 'Pick an existing feature to add a new version, or type a new name.'}
            </p>
          </div>
          {existing && (
            <div>
              <label className="input-label" htmlFor="change-note">
                What changed in this version?
              </label>
              <input
                id="change-note"
                className="text-input"
                value={changeNote}
                onChange={(e) => setChangeNote(e.target.value)}
                placeholder="e.g. Daily limit raised to 50,000; OTP added"
                maxLength={500}
                disabled={busy}
              />
            </div>
          )}
        </section>

        {/* Source document: a BRD or a user manual */}
        <div className="ingest-split source-split">
          {(['BRD', 'USER_MANUAL'] as const).map((type) => {
            const isManual = type === 'USER_MANUAL';
            const chosen = isManual ? manualFile : brdFile;
            const active = !!chosen;
            const input = isManual ? manualInput : brdInput;
            const Icon = isManual ? BookOpen : FileText;
            return (
              <section key={type} className={`card ingest-section source-card ${active ? 'selected' : ''}`}>
                <div className="ingest-head">
                  <h2>{isManual ? 'User manual' : 'BRD document'}</h2>
                  <span className="tag-required">{isManual ? 'Optional if you add a BRD' : 'Optional if you add a manual'}</span>
                </div>
                {chosen ? (
                  <div className="file-row">
                    <Icon size={16} />
                    <span className="name">{chosen.name}</span>
                    <span className="size">{fmtSize(chosen.size)}</span>
                    <button type="button" className="link-btn danger" onClick={() => (isManual ? setManualFile(null) : setBrdFile(null))} disabled={busy}>
                      Remove
                    </button>
                  </div>
                ) : (
                  <div
                    className={`dropzone big ${dragging ? 'dragging' : ''}`}
                    role="button"
                    tabIndex={0}
                    onClick={() => input.current?.click()}
                    onKeyDown={(e) => e.key === 'Enter' && input.current?.click()}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragging(true);
                    }}
                    onDragLeave={() => setDragging(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragging(false);
                      if (e.dataTransfer.files[0]) pickDocument(e.dataTransfer.files[0], type);
                    }}
                  >
                    <Icon size={24} />
                    <strong>{isManual ? 'Drop your user manual here, or click to choose a file' : 'Drop your BRD here, or click to choose a file'}</strong>
                    PDF, DOCX or TXT
                  </div>
                )}
                <p className="hint">
                  {isManual
                    ? 'All the text is read, then contents pages, legal notices, headers and page numbers are removed. The AI is told to use only the screens, fields, steps, rules and messages.'
                    : 'The requirements document. Add a BRD, a user manual, or both (at least one). With both, the AI reads them together as one specification and writes one set of test cases.'}
                </p>
                <input
                  ref={input}
                  type="file"
                  accept=".pdf,.docx,.txt,.md"
                  hidden
                  data-testid={isManual ? 'manual-input' : 'brd-input'}
                  onChange={(e) => e.target.files?.[0] && pickDocument(e.target.files[0], type)}
                />
              </section>
            );
          })}
        </div>

        <div className="ingest-split">
          {/* DB schema */}
          <section className="card ingest-section">
            <div className="ingest-head">
              <h2>Database schema</h2>
              <span className="tag-optional">Optional</span>
            </div>
            <div className="seg">
              <button type="button" className={schemaMode === 'paste' ? 'active' : ''} onClick={() => setSchemaMode('paste')}>
                Paste
              </button>
              <button type="button" className={schemaMode === 'file' ? 'active' : ''} onClick={() => setSchemaMode('file')}>
                Upload
              </button>
            </div>
            {schemaMode === 'paste' ? (
              <textarea
                className="textarea-input"
                rows={6}
                placeholder="CREATE TABLE accounts (…) — or a Prisma / JSON schema"
                value={schemaText}
                onChange={(e) => setSchemaText(e.target.value)}
                aria-label="Database schema text"
                disabled={busy}
              />
            ) : schemaFile ? (
              <div className="file-row">
                <Database size={15} />
                <span className="name">{schemaFile.name}</span>
                <button type="button" className="link-btn danger" onClick={() => setSchemaFile(null)}>
                  Remove
                </button>
              </div>
            ) : (
              <div className="dropzone" role="button" tabIndex={0} onClick={() => schemaInput.current?.click()}>
                <Database size={20} />
                <strong>Choose a schema file</strong>
                .sql, .prisma, .json or .txt
              </div>
            )}
            <input
              ref={schemaInput}
              type="file"
              accept=".sql,.prisma,.json,.txt,.ddl"
              hidden
              onChange={(e) => e.target.files?.[0] && setSchemaFile(e.target.files[0])}
            />
            <p className="hint">Adds field limits, constraints and data-integrity checks.</p>
          </section>

          {/* UI screens */}
          <section className="card ingest-section">
            <div className="ingest-head">
              <h2>UI screens</h2>
              <span className="tag-optional">Optional</span>
            </div>
            {hasScreens && (
              <div className="thumbs">
                {thumbs.map(({ f, url }, i) => (
                  <div className="thumb" key={`${f.name}-${i}`}>
                    <img src={url} alt={f.name} />
                    <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setScreens((p) => p.filter((_, j) => j !== i))}>
                      ×
                    </button>
                  </div>
                ))}
              </div>
            )}
            {screens.length < MAX_SCREENS && (
              <div className="dropzone" role="button" tabIndex={0} onClick={() => screenInput.current?.click()}>
                <ImageIcon size={20} />
                <strong>{hasScreens ? 'Add more screens' : 'Add screenshots or mockups'}</strong>
                PNG, JPG or WebP, up to {MAX_SCREENS}
              </div>
            )}
            <input
              ref={screenInput}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              multiple
              hidden
              onChange={(e) => {
                addScreens(e.target.files);
                e.target.value = '';
              }}
            />
            {hasScreens && (
              <textarea
                className="textarea-input"
                rows={2}
                placeholder="Anything to know about these screens? (optional)"
                value={screenNotes}
                onChange={(e) => setScreenNotes(e.target.value)}
                aria-label="Screen notes"
                style={{ fontFamily: 'inherit' }}
              />
            )}
            <p className="hint">Grounds the steps in real buttons, labels and flows.</p>
          </section>

          {/* Use cases and test data */}
          <section className="card ingest-section">
            <div className="ingest-head">
              <h2>Use cases and test data</h2>
              <span className="tag-optional">Optional</span>
            </div>
            <textarea
              className="textarea-input"
              rows={3}
              placeholder="Paste use cases (who does what, main and alternate flows)"
              value={useCases}
              onChange={(e) => setUseCases(e.target.value)}
              aria-label="Use cases"
              style={{ fontFamily: 'inherit' }}
            />
            <textarea
              className="textarea-input"
              rows={3}
              placeholder="Test data rules, for example policy numbers look like POL-1001; roles: Handler, Lead"
              value={dataNotes}
              onChange={(e) => setDataNotes(e.target.value)}
              aria-label="Test data requirements"
              style={{ fontFamily: 'inherit' }}
            />
            <p className="hint">Used together with the BRD. Once the application has been discovered, steps also name its real elements.</p>
          </section>

          <TestFilesCard projectId={project.id} onError={onError} />
        </div>
      </div>

      <div className="submit-bar">
        <div className="submit-summary">
          {busy ? (
            <span className="progress-line">
              <Loader2 size={16} className="animate-spin" />
              {phase === 'uploading'
                ? 'Reading your documents…'
                : 'Starting the run…'}
            </span>
          ) : (
            <>
              {saved ? (
                <>
                  <strong>{typed || docLabel} · v{saved.versionNumber} saved</strong>
                  <span>The run did not start. Your upload is kept — retry when ready.</span>
                </>
              ) : (
                <>
                  <strong>{typed ? `${typed} · v${nextVersion}` : 'Choose a feature and a BRD or a user manual (or both)'}</strong>
                  <span>{appReady && testEnv ? `Explore the application, then write test cases from ${source}` : 'Add the application login and confirm it is a test environment to start'}</span>
                </>
              )}
            </>
          )}
        </div>
        <button type="button" className="btn-primary btn-lg" disabled={!canSubmit} onClick={submit}>
          {busy ? 'Working…' : saved ? 'Retry start' : 'Start'}
        </button>
      </div>
    </div>
  );
};
