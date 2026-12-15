import React from 'react';
import { FeatureData, ProjectData } from '../types';
import { navigate } from '../route';

export type FeatureTab = 'dashboard' | 'pipeline' | 'cases' | 'scenarios' | 'history' | 'trace' | 'coverage' | 'conflicts';

/** The one tab bar every screen of a feature shares, so a feature always reads as a single workspace. */
export const FeatureTabs: React.FC<{ project: ProjectData; feature: FeatureData; active: FeatureTab }> = ({ project, feature, active }) => {
  const id = feature.id;
  const items: { key: FeatureTab; label: string; count?: number; go: () => void }[] = [
    { key: 'pipeline', label: 'Pipeline', go: () => navigate({ name: 'pipeline', projectId: project.id, featureId: id }) },
    { key: 'dashboard', label: 'Dashboard', go: () => navigate({ name: 'results', projectId: project.id, featureId: id }) },
    { key: 'cases', label: 'Test cases', count: feature._count?.testCases ?? 0, go: () => navigate({ name: 'tests', projectId: project.id, featureId: id }) },
    { key: 'scenarios', label: 'Test scenarios', go: () => navigate({ name: 'tests', projectId: project.id, featureId: id, tab: 'scenarios' }) },
    { key: 'history', label: 'Version history', count: feature.versions?.length ?? 0, go: () => navigate({ name: 'tests', projectId: project.id, featureId: id, tab: 'history' }) },
    { key: 'coverage', label: 'Coverage matrix', go: () => navigate({ name: 'tests', projectId: project.id, featureId: id, tab: 'coverage' }) },
    { key: 'conflicts', label: 'Conflicts', go: () => navigate({ name: 'tests', projectId: project.id, featureId: id, tab: 'conflicts' }) },
    { key: 'trace', label: 'Traceability & gaps', go: () => navigate({ name: 'tests', projectId: project.id, featureId: id, tab: 'trace' }) }
  ];
  return (
    <div className="tabs" role="tablist" aria-label={`${feature.name} sections`}>
      {items.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={active === t.key} className={`tab-btn ${active === t.key ? 'active' : ''}`} onClick={t.go}>
          {t.label}
          {t.count !== undefined && <span className="tab-count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
};
