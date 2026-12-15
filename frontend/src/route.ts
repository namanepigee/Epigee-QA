import { useEffect, useState } from 'react';

/**
 * Screens:
 *   landing   #/
 *   projects  #/projects
 *   features  #/p/:projectId/features                         (centre: one card per feature)
 *   tests     #/p/:projectId/tests?feature=&version=&tab=     (test cases / version history)
 *   ingest    #/p/:projectId/ingest?feature=                  (upload a BRD or a new version)
 *   connect   #/p/:projectId/connect?feature=                 (one feature's application URL, logins, locator registry)
 *   scripts   #/p/:projectId/scripts?feature=                 (generated Playwright scripts)
 *   results   #/p/:projectId/results?feature=                 (run the tests, dashboard, report)
 *   pipeline  #/p/:projectId/pipeline?feature=                (run the whole chain with the orchestrator)
 */
export type Route =
  | { name: 'landing' }
  | { name: 'projects' }
  | { name: 'features'; projectId: string }
  | { name: 'ingest'; projectId: string; featureId?: string }
  | { name: 'tests'; projectId: string; featureId?: string; documentId?: string; tab?: 'history' | 'trace' | 'scenarios' | 'coverage' | 'conflicts' }
  | { name: 'connect'; projectId: string; featureId?: string }
  | { name: 'scripts'; projectId: string; featureId?: string }
  | { name: 'results'; projectId: string; featureId?: string }
  | { name: 'pipeline'; projectId: string; featureId?: string };

export type ProjectRoute = Exclude<Route, { name: 'landing' } | { name: 'projects' }>;

export function parseHash(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#/, '').split('?');
  const parts = path.split('/').filter(Boolean);
  const params = new URLSearchParams(query);

  if (parts[0] === 'p' && parts[1]) {
    const projectId = parts[1];
    const featureId = params.get('feature') ?? undefined;
    switch (parts[2]) {
      case 'ingest':
        return { name: 'ingest', projectId, featureId };
      case 'connect':
        return { name: 'connect', projectId, featureId };
      case 'scripts':
        return { name: 'scripts', projectId, featureId };
      case 'results':
        return { name: 'results', projectId, featureId };
      case 'pipeline':
        return { name: 'pipeline', projectId, featureId };
      case 'tests':
        return {
          name: 'tests',
          projectId,
          featureId,
          documentId: params.get('version') ?? undefined,
          tab: params.get('tab') === 'history' ? 'history' : params.get('tab') === 'trace' ? 'trace' : params.get('tab') === 'scenarios' ? 'scenarios' : params.get('tab') === 'coverage' ? 'coverage' : params.get('tab') === 'conflicts' ? 'conflicts' : undefined
        };
      default:
        return { name: 'features', projectId };
    }
  }
  if (parts[0] === 'projects') return { name: 'projects' };
  return { name: 'landing' };
}

export function hrefFor(route: Route): string {
  switch (route.name) {
    case 'landing':
      return '#/';
    case 'projects':
      return '#/projects';
    case 'features':
      return `#/p/${route.projectId}/features`;
    case 'connect':
      return `#/p/${route.projectId}/connect${route.featureId ? `?feature=${route.featureId}` : ''}`;
    case 'scripts':
      return `#/p/${route.projectId}/scripts${route.featureId ? `?feature=${route.featureId}` : ''}`;
    case 'results':
      return `#/p/${route.projectId}/results${route.featureId ? `?feature=${route.featureId}` : ''}`;
    case 'pipeline':
      return `#/p/${route.projectId}/pipeline${route.featureId ? `?feature=${route.featureId}` : ''}`;
    case 'ingest':
      return `#/p/${route.projectId}/ingest${route.featureId ? `?feature=${route.featureId}` : ''}`;
    case 'tests': {
      const q = new URLSearchParams();
      if (route.featureId) q.set('feature', route.featureId);
      if (route.documentId) q.set('version', route.documentId);
      if (route.tab) q.set('tab', route.tab);
      const qs = q.toString();
      return `#/p/${route.projectId}/tests${qs ? `?${qs}` : ''}`;
    }
  }
}

export function navigate(route: Route): void {
  window.location.hash = hrefFor(route);
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}
