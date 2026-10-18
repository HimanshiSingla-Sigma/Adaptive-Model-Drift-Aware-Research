import React from 'react';
import {
  Activity,
  Layers,
  BarChart3,
  GitBranch,
  ShieldCheck,
  Cpu,
  FileSpreadsheet,
} from 'lucide-react';
import { HealthStatus } from '../types';

interface NavbarProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  health: HealthStatus | null;
}

export const Navbar: React.FC<NavbarProps> = ({ activeTab, setActiveTab, health }) => {
  const tabs = [
    { id: 'overview', label: 'Overview', icon: Activity },
    { id: 'data', label: 'Data Studio', icon: Layers },
    { id: 'models', label: 'Champion Model', icon: BarChart3 },
    { id: 'monitoring', label: 'Drift Monitor', icon: ShieldCheck },
    { id: 'policy', label: 'Adaptation Policy', icon: GitBranch },
    { id: 'orchestration', label: 'LangGraph & XAI', icon: Cpu },
    { id: 'research', label: 'Research Exports', icon: FileSpreadsheet },
  ];

  return (
    <header style={{ backgroundColor: 'var(--bg-secondary)', borderBottom: '1px solid var(--border-color)', position: 'sticky', top: 0, zIndex: 50 }}>
      <div style={{ maxWidth: 1400, margin: '0 auto', padding: '12px 32px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ width: 36, height: 36, borderRadius: 8, background: 'linear-gradient(135deg, #3b82f6, #06b6d4)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 800, fontSize: 18, color: 'white' }}>
            A
          </div>
          <div>
            <div style={{ fontSize: '1.1rem', fontWeight: 700, letterSpacing: 0.5 }}>AMDA</div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>Adaptive Model Drift-Aware Autonomous MLOps</div>
          </div>
        </div>

        <nav style={{ display: 'flex', gap: 4 }}>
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
                  padding: '8px 14px',
                  backgroundColor: isActive ? 'rgba(59, 130, 246, 0.15)' : 'transparent',
                  color: isActive ? '#60a5fa' : 'var(--text-secondary)',
                  border: isActive ? '1px solid rgba(59, 130, 246, 0.3)' : '1px solid transparent',
                  fontSize: '0.85rem',
                }}
              >
                <Icon size={16} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          {health ? (
            <span className="badge badge-green" style={{ textTransform: 'none' }}>
              <span style={{ width: 6, height: 6, borderRadius: '50%', backgroundColor: '#10b981', display: 'inline-block' }}></span>
              Backend: {health.status} ({health.persistence.mode})
            </span>
          ) : (
            <span className="badge badge-rose" style={{ textTransform: 'none' }}>
              Backend Offline
            </span>
          )}
        </div>
      </div>
    </header>
  );
};
