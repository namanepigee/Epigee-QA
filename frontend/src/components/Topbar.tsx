import React from 'react';
import { ChevronRight, RefreshCw } from 'lucide-react';
import { HealthData } from '../types';
import { ThemeToggle } from './ThemeToggle';

export interface Crumb {
  label: string;
  onClick?: () => void;
}

interface TopbarProps {
  crumbs: Crumb[];
  health: HealthData | null;
  onRefresh: () => void;
}

export const Topbar: React.FC<TopbarProps> = ({ crumbs, health, onRefresh }) => {
  const online = !!health && health.database === 'connected';
  return (
    <header className="topbar">
      <nav className="topbar-crumbs" aria-label="Breadcrumb">
        {crumbs.map((c, i) => {
          const last = i === crumbs.length - 1;
          return (
            <React.Fragment key={`${c.label}-${i}`}>
              {i > 0 && <ChevronRight size={14} className="sep" />}
              {c.onClick && !last ? (
                <button type="button" onClick={c.onClick}>
                  {c.label}
                </button>
              ) : (
                <span className={last ? 'current' : ''}>{c.label}</span>
              )}
            </React.Fragment>
          );
        })}
      </nav>
      <div className="topbar-right">
        {!online && (
          <span className="topbar-status bad">
            <span className="status-dot" />
            {!health ? 'API offline' : 'Database offline'}
          </span>
        )}
        <ThemeToggle />
        <button type="button" className="topbar-icon" onClick={onRefresh} title="Refresh" aria-label="Refresh data">
          <RefreshCw size={15} />
        </button>
      </div>
    </header>
  );
};
