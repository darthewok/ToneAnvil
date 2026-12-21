import { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import type {
  AppSettings,
  EnginesHealth,
  ProjectDetail,
  ProjectSummary,
} from './api/types';
import { useJobStream } from './api/useJobStream';
import { SettingsDrawer } from './components/SettingsDrawer';
import { TopBar } from './components/TopBar';
import { ProjectsPage } from './pages/ProjectsPage';
import { ProjectStudioPage } from './pages/ProjectStudioPage';

function getHashProjectId(): string | null {
  const m = window.location.hash.match(/^#\/projects\/([^/]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export function App() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [currentProjectId, setCurrentProjectId] = useState<string | null>(() =>
    getHashProjectId()
  );
  const [currentProject, setCurrentProject] = useState<ProjectDetail | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [parseWarnings, setParseWarnings] = useState<string[]>([]);

  const [engines, setEngines] = useState<EnginesHealth | null>(null);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [manifestLocked, setManifestLocked] = useState(false);

  const refreshProjects = useCallback(async (q = '') => {
    try {
      const list = await api.listProjects(q);
      setProjects(list);
    } finally {
      setLoadingProjects(false);
    }
  }, []);

  const refreshHealth = useCallback(async () => {
    try {
      const health = await api.getHealth();
      setEngines(health.engines);
    } catch {
      // Backend unreachable
    }
  }, []);

  const refreshCurrentProject = useCallback(async () => {
    if (!currentProjectId) return;
    try {
      const detail = await api.getProject(currentProjectId);
      setCurrentProject(detail);
      setProjectError(null);
      // Keep summary counts in sync
      setProjects((prev) =>
        prev.map((p) => (p.id === detail.id ? { ...p, ...detail } : p))
      );
    } catch (err) {
      setProjectError(err instanceof Error ? err.message : 'Unable to load project');
    }
  }, [currentProjectId]);

  useEffect(() => {
    refreshProjects().catch(() => {});
    refreshHealth().catch(() => {});
    api
      .getSettings()
      .then(setSettings)
      .catch(() => {});

    const interval = window.setInterval(() => {
      refreshHealth().catch(() => {});
    }, 20000);
    return () => window.clearInterval(interval);
  }, [refreshProjects, refreshHealth]);

  useEffect(() => {
    const onHashChange = () => {
      setCurrentProjectId(getHashProjectId());
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  useEffect(() => {
    if (!currentProjectId) {
      setCurrentProject(null);
      setProjectError(null);
      return;
    }
    refreshCurrentProject().catch(() => {});
  }, [currentProjectId, refreshCurrentProject]);

  const { jobs, activeJobs } = useJobStream({
    projectId: currentProjectId ?? undefined,
    onJobTerminal: () => {
      refreshCurrentProject().catch(() => {});
      refreshProjects().catch(() => {});
    },
  });

  const openProject = (projectId: string, warnings: string[] = []) => {
    setParseWarnings(warnings);
    setCurrentProjectId(projectId);
    window.location.hash = `#/projects/${encodeURIComponent(projectId)}`;
  };

  const goHome = () => {
    setCurrentProjectId(null);
    setCurrentProject(null);
    setParseWarnings([]);
    setManifestLocked(false);
    window.location.hash = '#/';
    refreshProjects().catch(() => {});
  };

  return (
    <div className={`app-shell ${currentProject && manifestLocked ? 'manifest-locked' : ''}`}>
      <TopBar
        projects={projects}
        currentProject={currentProject}
        activeJobs={activeJobs}
        engines={engines}
        onGoHome={goHome}
        onSelectProject={(id) => openProject(id)}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      {currentProjectId ? (
        projectError ? (
          <main className="page-container">
            <div className="banner banner-block">
              <span>{projectError}</span>
              <button type="button" className="btn btn-sm" onClick={goHome}>
                Back to Projects
              </button>
            </div>
          </main>
        ) : currentProject ? (
          <ProjectStudioPage
            project={currentProject}
            jobs={jobs}
            activeJobs={activeJobs}
            engines={engines}
            parseWarnings={parseWarnings}
            onDismissWarnings={() => setParseWarnings([])}
            onBack={goHome}
            onProjectUpdated={(updated) => {
              setCurrentProject(updated);
              setProjects((prev) =>
                prev.map((p) => (p.id === updated.id ? { ...p, ...updated } : p))
              );
            }}
            onRefreshProject={refreshCurrentProject}
            onOpenSettings={() => setSettingsOpen(true)}
            onManifestModeChange={setManifestLocked}
          />
        ) : (
          <main className="page-container">
            <div className="card muted">Loading project studio…</div>
          </main>
        )
      ) : (
        <ProjectsPage
          projects={projects}
          loading={loadingProjects}
          engines={engines}
          settings={settings}
          onOpenProject={openProject}
          onRefreshProjects={refreshProjects}
          onOpenSettings={() => setSettingsOpen(true)}
        />
      )}

      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        engines={engines}
        onRefreshHealth={refreshHealth}
        onSettingsChanged={setSettings}
      />
    </div>
  );
}

export default App;
