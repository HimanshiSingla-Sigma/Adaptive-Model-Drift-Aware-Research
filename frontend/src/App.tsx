import React, { useState, useEffect, useMemo } from 'react';
import { api } from './api/client';
import { HealthStatus, PlatformInfo, AuthSession } from './types';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';
import { OverviewTab } from './components/OverviewTab';
import { AutoMLStudioTab } from './components/AutoMLStudioTab';
import { ProjectsTab } from './components/ProjectsTab';
import { DataStudioTab } from './components/DataStudioTab';
import { ModelsTab } from './components/ModelsTab';
import { MonitoringTab } from './components/MonitoringTab';
import { PolicyTab } from './components/PolicyTab';
import { ApprovalsTab } from './components/ApprovalsTab';
import { OrchestrationTab } from './components/OrchestrationTab';
import { ResearchTab } from './components/ResearchTab';
import { AuthModal } from './components/AuthModal';
import { SettingsModal } from './components/SettingsModal';
import { LandingPage } from './components/landing/LandingPage';
import { AppBackground } from './components/shared/AppBackground';

/** Title and one-line description shown in the header for each screen */
const PAGE_META: Record<string, { title: string; description: string }> = {
  overview: { title: 'Overview', description: 'Current state of the active project' },
  automl: { title: 'AutoML Studio', description: 'Train a champion, evaluate batches and act on decisions' },
  projects: { title: 'Projects', description: 'Projects you own or are a member of' },
  datasets: { title: 'Datasets', description: 'Registered datasets and their profiles' },
  data: { title: 'Datasets', description: 'Registered datasets and their profiles' },
  models: { title: 'Models', description: 'Champion, version lineage and promotion history' },
  monitoring: { title: 'Drift Monitor', description: 'Stored monitoring runs: drift statistics and labelled performance' },
  adaptation: { title: 'Adaptation', description: 'Policy what-if simulator (nothing here is executed)' },
  approvals: { title: 'Decision Center', description: 'Decisions from the deterministic policy and their executions' },
  research: { title: 'Research', description: 'Frozen protocol and benchmark table' },
  orchestration: { title: 'LangGraph & XAI', description: 'Run the LangGraph workflow on an ELEC2 window' },
};

export function App() {
  const [activeTab, setActiveTab] = useState<string>(() => {
    if (typeof window !== 'undefined') {
      const hash = window.location.hash;
      const search = window.location.search;
      if (hash === '#workspace' || search.includes('view=workspace') || search.includes('tab=')) {
        return 'overview';
      }
    }
    return 'landing';
  });
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [champion, setChampion] = useState<any>(null);
  const [userProjects, setUserProjects] = useState<any[]>([]);
  const [activeProjectName, setActiveProjectName] = useState<string>('Default Project');
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Auth Session State
  const [authSession, setAuthSession] = useState<AuthSession | null>(() => {
    try {
      const saved = localStorage.getItem('amda_auth_session');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  // Project every screen works on (the header selector, Projects and AutoML Studio all set it)
  const [activeProjectId, setActiveProjectId] = useState<string | null>(() => {
    try { return localStorage.getItem('amda_active_project'); } catch { return null; }
  });
  const [navOpen, setNavOpen] = useState<boolean>(false);
  const [isAuthOpen, setIsAuthOpen] = useState<boolean>(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState<boolean>(false);

  const handleLogout = () => {
    localStorage.removeItem('amda_auth_session');
    try { localStorage.removeItem('amda_active_project'); } catch { /* storage unavailable */ }
    setActiveProjectId(null);
    setAuthSession(null);
    // Back to the landing page; drop any workspace link so a reload stays there too
    setIsSettingsOpen(false);
    setNavOpen(false);
    setActiveTab('landing');
    if (typeof window !== 'undefined' && (window.location.hash || window.location.search)) {
      window.history.replaceState(null, '', window.location.pathname);
    }
    window.scrollTo?.(0, 0);
  };

  // A remembered project only applies if it belongs to the signed-in user's project list
  const effectiveProjectId =
    activeProjectId && (userProjects.length === 0 || userProjects.some((p) => String(p.id) === activeProjectId))
      ? activeProjectId
      : authSession?.project?.id;
  const scopedSession = useMemo<AuthSession | null>(
    () =>
      authSession && effectiveProjectId
        ? { ...authSession, project: { ...authSession.project, id: effectiveProjectId, name: activeProjectName || authSession.project?.name } }
        : authSession,
    [authSession, effectiveProjectId, activeProjectName],
  );

  const refreshChampion = async (session = authSession) => {
    try {
      const c = await api.getChampionModel(session?.project?.id, session?.project?.name).catch(() => null);
      setChampion(c && (c as any).has_champion ? c : null);
    } catch {
      setChampion(null);
    }
  };

  const loadProjects = async () => {
    try {
      const projs = await api.listProjects();
      setUserProjects(projs || []);
      const current = (projs || []).find((p: any) => String(p.id) === String(activeProjectId || authSession?.project?.id));
      if (current) setActiveProjectName(current.name);
      else if (authSession?.project?.name) setActiveProjectName(authSession.project.name);
    } catch {
      // In local mode without DB, use default
      if (authSession?.project?.name) {
        setActiveProjectName(authSession.project.name);
      }
    }
  };

  useEffect(() => {
    async function initSystem() {
      try {
        const [h, i] = await Promise.all([
          api.getHealth().catch(() => null),
          api.getInfo().catch(() => null),
        ]);
        setHealth(h);
        setInfo(i);
        await loadProjects();
        setError(null);
      } catch (err: any) {
        console.warn('Initial backend ping failed:', err);
        setError('Backend is connecting or currently offline. Showing local platform interface.');
      } finally {
        setLoading(false);
      }
    }
    initSystem();
  }, [authSession]);

  // The champion depends on the active project and can change from AutoML Studio (training, promotion):
  // re-read it when the project changes or a screen that shows it opens
  useEffect(() => {
    if (scopedSession) refreshChampion(scopedSession);
  }, [effectiveProjectId, authSession]);
  useEffect(() => {
    if (scopedSession && (activeTab === 'overview' || activeTab === 'models')) refreshChampion(scopedSession);
  }, [activeTab]);

  /** Switch the active project. Projects' "Open workspace" also opens AutoML Studio (existing behaviour);
   * the header selector and AutoML Studio's own switcher keep the current screen. */
  const selectProject = (projectId: string, projName?: string, openStudio = false) => {
    setActiveProjectId(projectId);
    try { localStorage.setItem('amda_active_project', projectId); } catch { /* storage unavailable */ }
    const name = projName || userProjects.find((p) => String(p.id) === String(projectId))?.name;
    if (name) setActiveProjectName(name);
    if (openStudio) setActiveTab('automl');
  };
  const handleSelectProject = (projectId: string, projName?: string) => selectProject(projectId, projName, true);

  // If public landing page is active, render cinematic light-theme landing page
  if (activeTab === 'landing') {
    return (
      <>
        <LandingPage
          onEnterPlatform={(targetTab = 'overview') => setActiveTab(targetTab)}
          onOpenAuth={() => setIsAuthOpen(true)}
          health={health}
          info={info}
          session={authSession}
        />

        {/* Global Auth Modal */}
        {isAuthOpen && (
          <AuthModal
            isOpen={isAuthOpen}
            onClose={() => setIsAuthOpen(false)}
            onSuccess={(sess) => {
              setAuthSession(sess);
              if (sess?.project?.name) {
                setActiveProjectName(sess.project.name);
              }
              setActiveTab('overview');
            }}
          />
        )}

        {/* Global Settings Modal */}
        {isSettingsOpen && (
          <SettingsModal
            isOpen={isSettingsOpen}
            onClose={() => setIsSettingsOpen(false)}
            health={health}
            info={info}
            session={authSession}
          />
        )}
      </>
    );
  }

  return (
    <div className="amda-app-shell">
      <AppBackground />
      {/* Persistent Left Sidebar */}
      <Sidebar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        health={health}
        session={scopedSession}
        onOpenSettings={() => setIsSettingsOpen(true)}
        isOpen={navOpen}
        onClose={() => setNavOpen(false)}
      />

      {/* Main App Container */}
      <div className="amda-main-wrapper">
        {/* Top Header */}
        <Header
          health={health}
          session={scopedSession}
          activeProjectName={activeProjectName}
          activeProjectId={effectiveProjectId}
          userProjects={userProjects}
          onSelectProject={(id) => selectProject(id)}
          title={PAGE_META[activeTab]?.title}
          description={PAGE_META[activeTab]?.description}
          onOpenNav={() => setNavOpen(true)}
          onOpenAuth={() => setIsAuthOpen(true)}
          onLogout={handleLogout}
          onGoToLanding={() => setActiveTab('landing')}
        />

        {/* Global Warning / Notification Banner if Offline */}
        {error && (
          <div className="bg-amber-500/10 border-b border-amber-500/20 px-6 py-2.5 text-xs text-amber-300 flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <span className="status-dot status-dot-amber" />
              <span>{error}</span>
            </div>
            <button
              onClick={() => window.location.reload()}
              className="text-xs font-semibold text-amber-200 underline hover:text-white transition ml-4"
            >
              Retry Connection
            </button>
          </div>
        )}

        {/* Dynamic Main Workspace Canvas */}
        <main className="amda-main-canvas">
          {activeTab === 'overview' && (
            <OverviewTab
              health={health}
              info={info}
              champion={champion}
              userName={authSession?.user?.display_name}
              projectId={effectiveProjectId}
              onNavigate={(tab) => {
                if (tab === 'datasets') setActiveTab('datasets');
                else if (tab === 'projects') setActiveTab('projects');
                else if (tab === 'automl') setActiveTab('automl');
                else if (tab === 'monitoring') setActiveTab('monitoring');
                else setActiveTab(tab);
              }}
            />
          )}

          {activeTab === 'automl' && (
            <AutoMLStudioTab
              session={scopedSession}
              onOpenAuth={() => setIsAuthOpen(true)}
              onProjectChange={(id, name) => { selectProject(id, name); loadProjects(); }}
            />
          )}

          {activeTab === 'projects' && (
            <ProjectsTab
              session={scopedSession}
              onSelectProject={handleSelectProject}
              onOpenAuth={() => setIsAuthOpen(true)}
            />
          )}

          {(activeTab === 'datasets' || activeTab === 'data') && (
            <DataStudioTab projectId={effectiveProjectId} />
          )}

          {activeTab === 'models' && (
            <ModelsTab
              champion={champion}
              projectId={effectiveProjectId}
            />
          )}

          {activeTab === 'monitoring' && (
            <MonitoringTab projectId={effectiveProjectId} />
          )}

          {activeTab === 'adaptation' && (
            <PolicyTab />
          )}

          {activeTab === 'approvals' && (
            <ApprovalsTab projectId={effectiveProjectId} />
          )}

          {activeTab === 'research' && (
            <ResearchTab />
          )}

          {activeTab === 'orchestration' && (
            <OrchestrationTab projectId={effectiveProjectId} />
          )}
        </main>
      </div>

      {/* Supabase / Local Authentication Dialog */}
      {isAuthOpen && (
        <AuthModal
          isOpen={isAuthOpen}
          onClose={() => setIsAuthOpen(false)}
          onSuccess={(sess) => {
            setAuthSession(sess);
            if (sess?.project?.name) {
              setActiveProjectName(sess.project.name);
            }
          }}
        />
      )}

      {/* Platform Settings Modal */}
      {isSettingsOpen && (
        <SettingsModal
          isOpen={isSettingsOpen}
          onClose={() => setIsSettingsOpen(false)}
          health={health}
          info={info}
          session={scopedSession}
        />
      )}
    </div>
  );
}

export default App;
