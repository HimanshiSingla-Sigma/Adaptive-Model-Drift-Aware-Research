import React from 'react';
import {
  Activity,
  Layers,
  BarChart3,
  GitBranch,
  ShieldCheck,
  Cpu,
  FileSpreadsheet,
  Bot,
  User,
  LogOut,
  Database,
  Lock,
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
    { id: 'overview', label: 'Overview', icon: Activity },
    { id: 'automl', label: 'AutoML Studio', icon: Bot, isNew: true },
    { id: 'data', label: 'Data Studio', icon: Layers },
    { id: 'models', label: 'Champion Model', icon: BarChart3 },
    { id: 'monitoring', label: 'Drift Monitor', icon: ShieldCheck },
    { id: 'policy', label: 'Adaptation Policy', icon: GitBranch },
    { id: 'orchestration', label: 'LangGraph & XAI', icon: Cpu },
    { id: 'research', label: 'Research Exports', icon: FileSpreadsheet },
  ];

  return (
    <header
      style={{
        backgroundColor: 'var(--bg-secondary)',
        borderBottom: '1px solid var(--border-color)',
        position: 'sticky',
        top: 0,
        zIndex: 50,
      }}
    >
      <div
        style={{
          maxWidth: 1440,
          margin: '0 auto',
          padding: '10px 24px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 16,
        }}
      >
        {/* Brand */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div
            style={{
              width: 34,
              height: 34,
              borderRadius: 8,
              background: 'linear-gradient(135deg, #3b82f6, #8b5cf6)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontWeight: 800,
              fontSize: 17,
              color: 'white',
              boxShadow: '0 4px 12px rgba(59, 130, 246, 0.3)',
            }}
          >
            A
          </div>
          <div>
            <div style={{ fontSize: '1.05rem', fontWeight: 700, letterSpacing: 0.5, lineHeight: 1.2 }}>
              AMDA
            </div>
            <div style={{ fontSize: '0.68rem', color: 'var(--text-secondary)' }}>
              Autonomous Adaptive MLOps
            </div>
          </div>
        </div>

        {/* Tab Navigation */}
        <nav style={{ display: 'flex', gap: 4, overflowX: 'auto' }}>
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '7px 12px',
                  borderRadius: 8,
                  backgroundColor: isActive
                    ? tab.id === 'automl'
                      ? 'rgba(139, 92, 246, 0.2)'
                      : 'rgba(59, 130, 246, 0.15)'
                    : 'transparent',
                  color: isActive
                    ? tab.id === 'automl'
                      ? '#a78bfa'
                      : '#60a5fa'
                    : 'var(--text-secondary)',
                  border: isActive
                    ? tab.id === 'automl'
                      ? '1px solid rgba(139, 92, 246, 0.4)'
                      : '1px solid rgba(59, 130, 246, 0.3)'
                    : '1px solid transparent',
                  fontSize: '0.82rem',
                  fontWeight: isActive ? 600 : 500,
                  transition: 'all 0.15s ease',
                  whiteSpace: 'nowrap',
                }}
              >
                <Icon size={15} />
                <span>{tab.label}</span>
                {tab.isNew && (
                  <span
                    style={{
                      fontSize: '0.62rem',
                      background: 'linear-gradient(135deg, #8b5cf6, #3b82f6)',
                      color: 'white',
                      padding: '1px 5px',
                      borderRadius: 6,
                      fontWeight: 700,
                    }}
                  >
                    AI AGENT
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Right Section: Cloud Badge & User Auth */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          {health ? (
            <span
              className="badge badge-green"
              style={{ textTransform: 'none', fontSize: '0.75rem', padding: '4px 8px' }}
            >
              <span
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  backgroundColor: '#10b981',
                  display: 'inline-block',
                }}
              ></span>
              {health.persistence.mode}
            </span>
          ) : (
            <span className="badge badge-rose" style={{ textTransform: 'none', fontSize: '0.75rem' }}>
              Offline
            </span>
          )}

          {session ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '4px 10px',
                  borderRadius: 8,
                  backgroundColor: 'rgba(255, 255, 255, 0.05)',
                  border: '1px solid var(--border-color)',
                  fontSize: '0.78rem',
                }}
              >
                <User size={13} color="#60a5fa" />
                <span style={{ fontWeight: 600, color: 'var(--text-color)' }}>
                  {session.user.display_name}
                </span>
              </div>
              <button
                onClick={onLogout}
                title="Sign Out"
                style={{
                  padding: '5px 8px',
                  borderRadius: 6,
                  background: 'transparent',
                  border: '1px solid var(--border-color)',
                  color: 'var(--text-secondary)',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 4,
                  fontSize: '0.75rem',
                }}
              >
                <LogOut size={13} />
              </button>
            </div>
          ) : (
            <button
              onClick={onOpenAuth}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                padding: '6px 14px',
                borderRadius: 8,
                background: 'linear-gradient(135deg, #2563eb, #4f46e5)',
                color: 'white',
                border: 'none',
                fontWeight: 600,
                fontSize: '0.78rem',
                cursor: 'pointer',
                boxShadow: '0 2px 8px rgba(37, 99, 235, 0.3)',
              }}
            >
              <Lock size={13} />
              <span>Sign In / Register</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
};
