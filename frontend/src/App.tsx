import React, { useState, useEffect } from 'react';
import { api } from './api/client';
import { HealthStatus, PlatformInfo, AuthSession } from './types';
import { Navbar } from './components/Navbar';
import { OverviewTab } from './components/OverviewTab';
import { AutoMLStudioTab } from './components/AutoMLStudioTab';
import { DataStudioTab } from './components/DataStudioTab';
import { ModelsTab } from './components/ModelsTab';
import { MonitoringTab } from './components/MonitoringTab';
import { PolicyTab } from './components/PolicyTab';
import { OrchestrationTab } from './components/OrchestrationTab';
import { ResearchTab } from './components/ResearchTab';
import { AuthModal } from './components/AuthModal';

export function App() {
  const [activeTab, setActiveTab] = useState<string>('automl'); // default to AutoML studio for immediate user experience
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [info, setInfo] = useState<PlatformInfo | null>(null);
  const [champion, setChampion] = useState<any>(null);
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
  const [isAuthOpen, setIsAuthOpen] = useState<boolean>(false);

  const handleLogout = () => {
    localStorage.removeItem('amda_auth_session');
    setAuthSession(null);
  };

  useEffect(() => {
    async function initSystem() {
      try {
        const [h, i, c] = await Promise.all([
          api.getHealth(),
          api.getInfo(),
          api.getChampionModel().catch(() => null),
        ]);
        setHealth(h);
        setInfo(i);
        setChampion(c);
        setError(null);
      } catch (err: any) {
        console.warn('Initial backend ping failed:', err);
        setError('Backend is connecting or currently offline. Showing local platform interface.');
      } finally {
        setLoading(false);
      }
    }
    initSystem();
  }, []);

  return (
    <div className="min-h-screen flex flex-col bg-background text-text">
      <Navbar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        health={health}
        session={authSession}
        onOpenAuth={() => setIsAuthOpen(true)}
        onLogout={handleLogout}
      />

      {error && (
        <div className="bg-warning/10 border-b border-warning/30 px-6 py-2 text-xs text-warning flex items-center justify-between">
          <span>{error}</span>
          <button
            onClick={() => window.location.reload()}
            className="underline hover:text-text font-semibold ml-4"
          >
            Retry Connection
          </button>
        </div>
      )}

      <main className="flex-1 max-w-[1440px] w-full mx-auto p-6 md:p-8">
        {activeTab === 'overview' && (
          <OverviewTab
            health={health}
            info={info}
            champion={champion}
            onNavigate={setActiveTab}
          />
        )}
        {activeTab === 'automl' && (
          <AutoMLStudioTab
            session={authSession}
            onOpenAuth={() => setIsAuthOpen(true)}
          />
        )}
        {activeTab === 'data' && <DataStudioTab />}
        {activeTab === 'models' && <ModelsTab champion={champion} />}
        {activeTab === 'monitoring' && <MonitoringTab />}
        {activeTab === 'policy' && <PolicyTab />}
        {activeTab === 'orchestration' && <OrchestrationTab />}
        {activeTab === 'research' && <ResearchTab />}
      </main>

      <footer className="border-t border-border/80 bg-surface/50 py-4 px-6 text-xs text-text-muted">
        <div className="max-w-[1440px] mx-auto flex flex-col sm:flex-row justify-between items-center gap-2">
          <div className="flex items-center gap-4">
            <span className="font-semibold text-text">AMDA v1.0.0</span>
            <span>•</span>
            <span>Dataset-Agnostic Adaptive MLOps Platform</span>
            <span>•</span>
            <span className="font-mono">
              Seeds: {info?.protocol?.seeds ? `[${info.protocol.seeds.join(', ')}]` : '[42, 123, 456, 789, 1024]'}
            </span>
          </div>
          <div className="flex items-center gap-4 font-mono text-[11px]">
            <span>Algorithm 1 Deterministic Engine</span>
            <span>•</span>
            <span>Multi-Agent Tool-Calling Engine</span>
            <span>•</span>
            <span>Supabase Cloud / LocalMemoryStore</span>
          </div>
        </div>
      </footer>

      {/* Supabase Authentication Modal */}
      <AuthModal
        isOpen={isAuthOpen}
        onClose={() => setIsAuthOpen(false)}
        onSuccess={(sess) => setAuthSession(sess)}
      />
    </div>
  );
}

export default App;
