import React, { useState } from 'react';
import {
  Sparkles,
  PanelLeftClose,
  PanelLeftOpen,
  FolderKanban,
  Layers,
  ListChecks,
  FilePlus2,
  Plug,
  Activity,
  Workflow
} from 'lucide-react';
import { FeatureData, HealthData, ProjectData } from '../types';
import { Route, navigate } from '../route';

interface SidebarProps {
  project: ProjectData | null;
  projects: ProjectData[];
  features: FeatureData[];
  route: Route;
  health: HealthData | null;
  onRefreshHealth: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ project, projects, features, route, health, onRefreshHealth }) => {
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem('epigee.sidebar.collapsed') === '1';
    } catch {
      return false;
    }
  });

  const toggleCollapsed = () =>
    setCollapsed((c) => {
      try {
        localStorage.setItem('epigee.sidebar.collapsed', c ? '0' : '1');
      } catch {
        /* storage unavailable */
      }
      return !c;
    });

  const featureId = 'featureId' in route ? route.featureId : undefined;
  const feature = features.find((f) => f.id === featureId);
  const online = !!health && health.database === 'connected';
  const go = (r: Route) => () => navigate(r);

  const Item = (props: { label: string; icon: React.ReactNode; active: boolean; onClick: () => void; count?: number }) => (
    <button
      type="button"
      className={`sidebar-link ${props.active ? 'active' : ''}`}
      onClick={props.onClick}
      title={props.label}
      aria-current={props.active ? 'page' : undefined}
    >
      {props.icon}
      <span className="text">{props.label}</span>
      {props.count !== undefined && <span className="count">{props.count}</span>}
    </button>
  );

  return (
    <aside className={`app-sidebar ${collapsed ? 'collapsed' : ''}`} aria-label="Project navigation">
      <div className="sidebar-top">
        <button type="button" className="sidebar-brand" onClick={() => navigate({ name: 'projects' })} title="All projects">
          <span className="sidebar-brand-logo">
            <Sparkles size={14} />
          </span>
          <span className="sidebar-brand-text">Epigee QA</span>
        </button>
        <button
          type="button"
          className="sidebar-toggle"
          onClick={toggleCollapsed}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
        </button>
      </div>

      <nav className="sidebar-nav">
        <Item label="Projects" icon={<FolderKanban size={16} />} active={route.name === 'projects'} onClick={() => navigate({ name: 'projects' })} count={projects.length} />

        {!project && projects.length > 0 && (
          <>
            <div className="sidebar-label">Open a project</div>
            {projects.map((p) => (
              <button key={p.id} type="button" className="sidebar-link" title={p.name} onClick={() => navigate({ name: 'features', projectId: p.id })}>
                <Layers size={16} />
                <span className="text">{p.name}</span>
              </button>
            ))}
          </>
        )}

        {project && (
          <>
        <div className="sidebar-project" title={project.name}>
          <span className="label">Project</span>
          <span className="name">{project.name}</span>
        </div>

        <Item
          label="All features"
          icon={<Layers size={16} />}
          active={route.name === 'features'}
          onClick={go({ name: 'features', projectId: project.id })}
          count={features.length}
        />
        <Item
          label="Add feature"
          icon={<FilePlus2 size={16} />}
          active={route.name === 'ingest' && !route.featureId}
          onClick={go({ name: 'ingest', projectId: project.id })}
        />
        <Item
          label="Application"
          icon={<Plug size={16} />}
          active={route.name === 'connect'}
          onClick={go({ name: 'connect', projectId: project.id })}
        />

        {feature && (
          <>
            <div className="sidebar-label">Feature</div>
            <div className="sidebar-project" title={feature.name}>
              <span className="label">Open feature</span>
              <span className="name">{feature.name}</span>
            </div>
            <Item
              label="Pipeline"
              icon={<Workflow size={16} />}
              active={route.name === 'pipeline'}
              onClick={go({ name: 'pipeline', projectId: project.id, featureId: feature.id })}
            />
            <Item
              label="Dashboard"
              icon={<Activity size={16} />}
              active={route.name === 'results'}
              onClick={go({ name: 'results', projectId: project.id, featureId: feature.id })}
            />
            <Item
              label="Test cases"
              icon={<ListChecks size={16} />}
              active={route.name === 'tests'}
              onClick={go({ name: 'tests', projectId: project.id, featureId: feature.id })}
              count={feature._count?.testCases ?? 0}
            />
            <Item
              label="New BRD version"
              icon={<FilePlus2 size={16} />}
              active={route.name === 'ingest' && !!route.featureId}
              onClick={go({ name: 'ingest', projectId: project.id, featureId: feature.id })}
            />
          </>
        )}
          </>
        )}
      </nav>

      <div className="sidebar-footer">
        <span className={`status-dot ${online ? '' : 'offline'}`} />
        <button type="button" className="status-text" onClick={onRefreshHealth} title="Re-check backend">
          {!health ? 'API offline' : online ? 'Connected' : 'Database offline'}
        </button>
      </div>
    </aside>
  );
};
