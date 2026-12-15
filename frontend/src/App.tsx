import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { FeatureData, HealthData, ProjectData, TestCaseData } from './types';
import { navigate, useRoute, ProjectRoute } from './route';
import { Sidebar } from './components/Sidebar';
import { Topbar, Crumb } from './components/Topbar';
import { LandingPage } from './components/LandingPage';
import { ProjectsScreen } from './components/ProjectsScreen';
import { IngestScreen } from './components/IngestScreen';
import { TestsScreen } from './components/TestsScreen';
import { FeaturesScreen } from './components/FeaturesScreen';
import { ApplicationScreen } from './components/ApplicationScreen';
import { ScriptsScreen } from './components/ScriptsScreen';
import { ResultsScreen } from './components/ResultsScreen';
import { PipelineScreen } from './components/PipelineScreen';
import { TestCaseDetailModal } from './components/TestCaseDetailModal';
import { TestCaseEditModal } from './components/TestCaseEditModal';
import { ContractExportModal } from './components/ContractExportModal';
import { ToastContainer, ToastMessage } from './components/Toast';

import { describeGeneration, generationError } from './describeGeneration';

type ToastType = ToastMessage['type'];

export function App() {
  const route = useRoute();
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const [health, setHealth] = useState<HealthData | null>(null);
  const [loadingHealth, setLoadingHealth] = useState(true);

  const [projects, setProjects] = useState<ProjectData[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [features, setFeatures] = useState<FeatureData[]>([]);

  const [refreshKey, setRefreshKey] = useState(0);
  const [detailCase, setDetailCase] = useState<TestCaseData | null>(null);
  const [editCase, setEditCase] = useState<TestCaseData | null>(null);
  const [actionLoading, setActionLoading] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [exportScope, setExportScope] = useState<{ featureId?: string; documentId?: string } | null>(null);

  const addToast = useCallback((type: ToastType, message: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev, { id, type, message }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 5000);
  }, []);
  const removeToast = (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id));

  // ---- loaders ----
  const loadHealth = useCallback(async () => {
    setLoadingHealth(true);
    try {
      setHealth(await api.getHealth());
    } catch {
      setHealth(null);
    } finally {
      setLoadingHealth(false);
    }
  }, []);

  const loadProjects = useCallback(async () => {
    try {
      setProjects(await api.getProjects());
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Failed to load projects');
    } finally {
      setLoadingProjects(false);
    }
  }, []);

  const projectId = route.name === 'landing' || route.name === 'projects' ? undefined : route.projectId;

  const loadFeatures = useCallback(
    async (id: string) => {
      try {
        setFeatures(await api.getFeatures(id));
      } catch (err) {
        setFeatures([]);
        addToast('error', err instanceof Error ? err.message : 'Failed to load features');
      }
    },
    [addToast]
  );

  useEffect(() => {
    loadHealth();
    loadProjects();
  }, [loadHealth, loadProjects]);

  useEffect(() => {
    if (projectId) loadFeatures(projectId);
    else setFeatures([]);
  }, [projectId, loadFeatures]);

  useEffect(() => {
    if ((route.name === 'results' || route.name === 'pipeline') && !route.featureId) navigate({ name: 'features', projectId: route.projectId });
  }, [route]);

  const reloadAll = useCallback(() => {
    loadProjects();
    if (projectId) loadFeatures(projectId);
    setRefreshKey((k) => k + 1);
  }, [projectId, loadFeatures, loadProjects]);

  // ---- project actions ----
  const createProject = async (name: string) => {
    try {
      const p = await api.createProject(name);
      await loadProjects();
      navigate({ name: 'ingest', projectId: p.id });
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not create the project');
      throw err;
    }
  };

  const deleteProject = async (id: string) => {
    try {
      await api.deleteProject(id);
      await loadProjects();
      addToast('success', 'Project deleted.');
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not delete the project');
    }
  };

  const deleteFeature = async (id: string) => {
    try {
      const r = await api.deleteFeature(id);
      reloadAll();
      addToast('success', `Feature deleted${r.deletedTestCases ? ` with ${r.deletedTestCases} test cases` : ''}.`);
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not delete the feature');
    }
  };

  // ---- test case actions ----
  const applyStatus = async (id: string, status: string, summary: string, okMessage: string, type: ToastType = 'success') => {
    setActionLoading(true);
    try {
      const updated = await api.updateStatus(id, status, summary);
      setDetailCase((cur) => (cur?.id === id ? updated : cur));
      reloadAll();
      addToast(type, `${updated.stableCode} ${okMessage}`);
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not update the status');
    } finally {
      setActionLoading(false);
    }
  };

  const approveAll = async (scope: { featureId?: string; documentId?: string }) => {
    if (!projectId) return;
    try {
      const res = await api.bulkApprove({ projectId, ...scope });
      reloadAll();
      addToast('success', `${res.approved} test cases approved.`);
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not approve the test cases');
    }
  };

  const generateVersion = async (documentId: string, mode: 'auto' | 'full' = 'auto') => {
    try {
      const r = await api.generateTestCases(documentId, mode);
      reloadAll();
      addToast('success', describeGeneration(r));
    } catch (err) {
      addToast('error', generationError(err));
    }
  };

  const regenerate = async (id: string) => {
    setActionLoading(true);
    try {
      const res = await api.regenerateTestCase(id);
      const updated = await api.getTestCase(id);
      setDetailCase((cur) => (cur?.id === id ? updated : cur));
      reloadAll();
      addToast(
        'success',
        res.preservedApprovedVersion
          ? `Re-generated. Approved version v${res.preservedApprovedVersion} was kept.`
          : 'Re-generated.'
      );
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not re-generate the test case');
    } finally {
      setActionLoading(false);
    }
  };

  const saveEdit = async (id: string, payload: Partial<TestCaseData> & { changeSummary: string }) => {
    setSavingEdit(true);
    try {
      const updated = await api.updateTestCase(id, payload);
      setDetailCase((cur) => (cur?.id === id ? updated : cur));
      setEditCase(null);
      reloadAll();
      addToast('success', `${updated.stableCode} saved as version ${updated.currentVersion}.`);
    } catch (err) {
      addToast('error', err instanceof Error ? err.message : 'Could not save the test case');
      throw err;
    } finally {
      setSavingEdit(false);
    }
  };

  // ---- screens ----
  const retry = () => {
    loadHealth();
    loadProjects();
  };

  const errorPanel = () => {
    const schemaOutOfDate = /Unknown field|findMany|prisma|does not exist|column/i.test(loadError ?? '');
    return (
      <div className="page">
        <div className="error-panel">
          <h2>Can’t load your workspace</h2>
          <p className="msg">{loadError}</p>
          {schemaOutOfDate ? (
            <>
              <p>The backend’s database layer is out of date. In the backend folder, run this and restart it:</p>
              <pre>npm run dev</pre>
              <p className="hint">It applies pending migrations and regenerates the Prisma client before starting.</p>
            </>
          ) : (
            <p>Check that the backend is running on port 4000 and that the database is reachable.</p>
          )}
          <button type="button" className="btn-primary" onClick={retry}>
            Try again
          </button>
        </div>
      </div>
    );
  };

  if (route.name === 'landing') {
    return (
      <>
        <ToastContainer toasts={toasts} onDismiss={removeToast} />
        <LandingPage
          onStart={() => navigate({ name: 'projects' })}
          health={health}
          loadingHealth={loadingHealth}
          onRefreshHealth={loadHealth}
        />
      </>
    );
  }

  if (route.name === 'projects') {
    return (
      <>
        <ToastContainer toasts={toasts} onDismiss={removeToast} />
        <div className="app-layout">
          <Sidebar project={null} projects={projects} features={[]} route={route} health={health} onRefreshHealth={loadHealth} />
          <div className="app-main">
            <Topbar crumbs={[{ label: 'Projects' }]} health={health} onRefresh={reloadAll} />
            <main>
              {loadError && projects.length === 0 ? (
                errorPanel()
              ) : (
                <ProjectsScreen
                  projects={projects}
                  loading={loadingProjects}
                  health={health}
                  onCreate={createProject}
                  onDelete={deleteProject}
                />
              )}
            </main>
          </div>
        </div>
      </>
    );
  }

  // everything else lives inside a project
  const projectRoute: ProjectRoute = route;
  const project = projects.find((p) => p.id === projectRoute.projectId);
  const featureIdOfRoute = 'featureId' in projectRoute ? projectRoute.featureId : undefined;
  const feature = features.find((f) => f.id === featureIdOfRoute);

  const crumbs: Crumb[] = [
    { label: 'Projects', onClick: () => navigate({ name: 'projects' }) },
    { label: project?.name ?? 'Project', onClick: () => navigate({ name: 'features', projectId: projectRoute.projectId }) }
  ];
  const lastCrumb: Record<string, string> = {
    features: 'Features',
    ingest: 'New feature',
    connect: 'Application',
    scripts: 'Playwright scripts',
    results: 'Dashboard',
    pipeline: 'Pipeline'
  };
  if (projectRoute.name === 'tests') {
    if (feature) {
      crumbs.push({ label: 'Features', onClick: () => navigate({ name: 'features', projectId: projectRoute.projectId }) });
      crumbs.push({ label: feature.name });
    } else {
      crumbs.push({ label: 'Test cases' });
    }
  } else if ((projectRoute.name === 'results' || projectRoute.name === 'pipeline' || projectRoute.name === 'connect') && feature) {
    crumbs.push({ label: 'Features', onClick: () => navigate({ name: 'features', projectId: projectRoute.projectId }) });
    crumbs.push({ label: feature.name });
  } else {
    crumbs.push({ label: lastCrumb[projectRoute.name] });
  }

  const body = () => {
    if (loadError && projects.length === 0) return errorPanel();
    if (!project) {
      return (
        <div className="page">
          <div className="empty-state">
            <h3>{loadingProjects ? 'Loading…' : 'Project not found'}</h3>
            {!loadingProjects && (
              <>
                <p>It may have been deleted.</p>
                <button type="button" className="btn-secondary" onClick={() => navigate({ name: 'projects' })}>
                  Back to projects
                </button>
              </>
            )}
          </div>
        </div>
      );
    }
    if (projectRoute.name === 'features') {
      return <FeaturesScreen project={project} features={features} loading={false} onDelete={deleteFeature} />;
    }
    if (projectRoute.name === 'connect') {
      return <ApplicationScreen key={`${project.id}:${projectRoute.featureId ?? ''}`} project={project} feature={feature ?? null} onToast={addToast} />;
    }
    if (projectRoute.name === 'scripts') {
      return <ScriptsScreen project={project} features={features} featureId={projectRoute.featureId} refreshKey={refreshKey} onToast={addToast} />;
    }
    if (projectRoute.name === 'results') {
      return <ResultsScreen project={project} features={features} featureId={projectRoute.featureId} onToast={addToast} onOpenCase={setDetailCase} />;
    }
    if (projectRoute.name === 'pipeline') {
      return <PipelineScreen project={project} features={features} featureId={projectRoute.featureId} onToast={addToast} />;
    }
    if (projectRoute.name === 'ingest') {
      return (
        <IngestScreen
          key={`${project.id}:${projectRoute.featureId ?? ''}`}
          project={project}
          features={features}
          initialFeatureId={projectRoute.featureId}
          onError={(m) => addToast('error', m)}
          onUploaded={reloadAll}
          onStarted={(r) => {
            addToast('success', r.duplicateOfVersion ? `Saved. This file is identical to v${r.duplicateOfVersion}. ${r.message}` : r.message);
            reloadAll();
            navigate({ name: 'pipeline', projectId: project.id, featureId: r.featureId ?? undefined });
          }}
        />
      );
    }
    return (
      <TestsScreen
        project={project}
        features={features}
        featureId={projectRoute.name === 'tests' ? projectRoute.featureId : undefined}
        documentId={projectRoute.name === 'tests' ? projectRoute.documentId : undefined}
        tab={projectRoute.name === 'tests' ? projectRoute.tab : undefined}
        refreshKey={refreshKey}
        onOpen={setDetailCase}
        onEdit={setEditCase}
        onApprove={(id) => applyStatus(id, 'APPROVED', 'Approved', 'approved.')}
        onApproveAll={approveAll}
        onExport={setExportScope}
        onGenerate={generateVersion}
      />
    );
  };

  return (
    <>
      <ToastContainer toasts={toasts} onDismiss={removeToast} />

      <div className="app-layout">
        {project && <Sidebar project={project ?? null} projects={projects} features={features} route={route} health={health} onRefreshHealth={loadHealth} />}
        <div className="app-main">
          <Topbar crumbs={crumbs} health={health} onRefresh={reloadAll} />
          <main>{body()}</main>
        </div>
      </div>

      {detailCase && (
        <TestCaseDetailModal
          testCase={detailCase}
          onClose={() => setDetailCase(null)}
          onApprove={(id) => applyStatus(id, 'APPROVED', 'Approved', 'approved.')}
          onMarkReviewed={(id) => applyStatus(id, 'REVIEWED', 'Marked as reviewed', 'marked as reviewed.', 'info')}
          onDeprecate={(id) => applyStatus(id, 'DEPRECATED', 'Deprecated', 'deprecated.', 'warning')}
          onRegenerate={regenerate}
          onOpenEdit={(tc) => setEditCase(tc)}
          actionLoading={actionLoading}
        />
      )}

      {editCase && (
        <TestCaseEditModal testCase={editCase} onClose={() => setEditCase(null)} onSave={saveEdit} saving={savingEdit} />
      )}

      {exportScope && project && (
        <ContractExportModal
          projectId={project.id}
          projectName={project.name}
          featureId={exportScope.featureId}
          documentId={exportScope.documentId}
          onClose={() => setExportScope(null)}
        />
      )}
    </>
  );
}
