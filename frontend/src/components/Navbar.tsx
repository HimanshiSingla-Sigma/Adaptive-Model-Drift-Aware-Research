import React from 'react';
import {
  Activity,
  Layers,
  Award,
  ShieldCheck,
  Cpu,
  FileSpreadsheet,
  Bot,
  GitBranch,
  User,
  LogOut,
  Lock,
  Database,
  Sparkles,
} from 'lucide-react';
import { HealthStatus, AuthSession } from '../types';

interface NavbarProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  health: HealthStatus | null;
  session: AuthSession | null;
  onOpenAuth: () => void;
  onLogout: () => void;
}

export const Navbar: React.FC<NavbarProps> = ({
  activeTab,
  setActiveTab,
  health,
  session,
  onOpenAuth,
  onLogout,
}) => {
  const tabs = [
    { id: 'automl', label: 'AutoML Studio', icon: Bot, isNew: true },
    { id: 'models', label: 'Champion & Lineage', icon: Award },
    { id: 'monitoring', label: 'Drift Monitor', icon: ShieldCheck },
    { id: 'policy', label: 'Policy Decider', icon: GitBranch },
    { id: 'orchestration', label: 'LangGraph & XAI', icon: Cpu },
    { id: 'data', label: 'Data Studio', icon: Layers },
    { id: 'research', label: 'Research Benchmarks', icon: FileSpreadsheet },
    { id: 'overview', label: 'Overview', icon: Activity },
  ];

  const persistenceMode = health?.persistence?.mode || 'LOCAL_MEMORY';
  const isSupabase = health?.persistence?.supabase_connected || persistenceMode.toLowerCase().includes('supabase');

  return (
    <header className="sticky top-0 z-50 bg-[#0a0f1d]/90 backdrop-blur-md border-b border-[rgba(255,255,255,0.08)]">
      <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
        
        {/* Brand Identity */}
        <div 
          onClick={() => setActiveTab('overview')}
          className="flex items-center gap-3 cursor-pointer select-none flex-shrink-0 group"
          title="AMDA Autonomous Adaptive MLOps Platform"
        >
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center font-bold text-white text-base shadow-sm group-hover:shadow-[0_0_12px_rgba(99,102,241,0.5)] transition">
            A
          </div>
          <div className="hidden sm:block">
            <div className="text-sm font-bold text-white tracking-tight flex items-center gap-1.5">
              <span>AMDA</span>
              <span className="text-[10px] font-mono font-medium px-1.5 py-0.2 rounded bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                v1.0
              </span>
            </div>
            <div className="text-[10px] text-text-muted font-normal -mt-0.5 tracking-normal">
              Autonomous Adaptive MLOps
            </div>
          </div>
        </div>

        {/* Tab Navigation Menu */}
        <nav className="flex items-center gap-1 overflow-x-auto py-1 scrollbar-none flex-1 max-w-4xl px-2">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition whitespace-nowrap ${
                  isActive
                    ? 'bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 font-semibold shadow-sm'
                    : 'text-text-secondary hover:text-text hover:bg-white/5 border border-transparent'
                }`}
              >
                <Icon size={14} className={isActive ? 'text-indigo-400' : 'text-text-muted'} />
                <span>{tab.label}</span>
                {tab.isNew && (
                  <span className="text-[9px] font-bold font-mono px-1 py-0.2 rounded bg-gradient-to-r from-violet-600 to-indigo-600 text-white">
                    AGENT
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Right Section: Persistence Badge & User Authentication */}
        <div className="flex items-center gap-2.5 flex-shrink-0">
          {/* Persistence Mode Pill */}
          <div 
            className="hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono font-medium border bg-white/[0.03] border-white/10"
            title={`Database Persistence: ${persistenceMode} (${isSupabase ? 'Hosted Supabase RLS' : 'Direct PostgreSQL / In-Memory Isolation'})`}
          >
            <span className={`status-dot ${isSupabase ? 'status-dot-emerald' : 'status-dot-blue'}`} />
            <span className="text-text-secondary">{persistenceMode.toUpperCase()}</span>
          </div>

          {/* User Session */}
          {session ? (
            <div className="flex items-center gap-1.5">
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/[0.04] border border-white/10 text-xs text-text">
                <User size={13} className="text-indigo-400" />
                <span className="font-medium max-w-[110px] truncate">
                  {session.user.display_name || session.user.email}
                </span>
              </div>
              <button
                onClick={onLogout}
                title="Sign Out"
                className="p-1.5 rounded-lg text-text-muted hover:text-rose-400 hover:bg-rose-500/10 border border-transparent hover:border-rose-500/20 transition"
              >
                <LogOut size={14} />
              </button>
            </div>
          ) : (
            <button
              onClick={onOpenAuth}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white bg-indigo-600 hover:bg-indigo-500 border border-indigo-400/30 shadow-sm transition"
            >
              <Lock size={12} />
              <span>Sign In</span>
            </button>
          )}
        </div>

      </div>
    </header>
  );
};
