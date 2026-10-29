import React, { useEffect, useRef } from 'react';
import {
  Home,
  Bot,
  FolderGit2,
  Layers,
  Award,
  Activity,
  GitBranch,
  CheckCircle2,
  FileSpreadsheet,
  Cpu,
  Settings,
  Database,
  Sparkles,
  X,
} from 'lucide-react';
import { HealthStatus, AuthSession } from '../types';

interface SidebarProps {
  activeTab: string;
  setActiveTab: (tab: string) => void;
  health: HealthStatus | null;
  session: AuthSession | null;
  onOpenSettings: () => void;
  /** Drawer state below 1024px (ignored on desktop, where the sidebar is always shown) */
  isOpen?: boolean;
  onClose?: () => void;
}

type NavItem = { id: string; label: string; icon: React.ComponentType<{ size?: number; className?: string }>; badge?: string };

// Same items, order and destinations as before; only grouped visually.
const NAV_GROUPS: { label?: string; items: NavItem[] }[] = [
  { items: [{ id: 'landing', label: '← Landing Page', icon: Sparkles }] },
  {
    label: 'Workspace',
    items: [
      { id: 'overview', label: 'Overview', icon: Home },
      { id: 'automl', label: 'AutoML Studio', icon: Bot, badge: 'AI' },
      { id: 'projects', label: 'Projects', icon: FolderGit2 },
      { id: 'datasets', label: 'Datasets', icon: Layers },
      { id: 'models', label: 'Models', icon: Award },
    ],
  },
  {
    label: 'Lifecycle',
    items: [
      { id: 'monitoring', label: 'Drift Monitor', icon: Activity },
      { id: 'adaptation', label: 'Adaptation', icon: GitBranch },
      { id: 'approvals', label: 'Approvals', icon: CheckCircle2 },
    ],
  },
  {
    label: 'Research',
    items: [
      { id: 'research', label: 'Research', icon: FileSpreadsheet },
      { id: 'orchestration', label: 'LangGraph & XAI', icon: Cpu },
    ],
  },
];

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  setActiveTab,
  health,
  onOpenSettings,
  isOpen = false,
  onClose,
}) => {
  const closeRef = useRef<HTMLButtonElement>(null);
  const persistenceMode = health?.persistence?.mode || 'Local Memory';
  const isSupabase = health?.persistence?.supabase_connected || persistenceMode.toLowerCase().includes('supabase');

  // Drawer: Escape closes it; focus moves into it when it opens
  useEffect(() => {
    if (!isOpen) return;
    // Next frame: the drawer must be visible before it can take focus
    const raf = requestAnimationFrame(() => closeRef.current?.focus());
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose?.(); };
    window.addEventListener('keydown', onKey);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('keydown', onKey);
    };
  }, [isOpen, onClose]);

  const go = (id: string) => {
    setActiveTab(id);
    onClose?.();
  };

  return (
    <>
      <div className={`amda-nav-backdrop${isOpen ? ' is-open' : ''}`} onClick={onClose} aria-hidden="true" />
      <aside className={`amda-sidebar${isOpen ? ' is-open' : ''}`} aria-label="Main navigation">
        <div className="amda-brand">
          <button type="button" className="amda-brand-link" onClick={() => go('overview')} aria-label="AMDA overview">
            <span className="amda-brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <polygon points="12 2 2 22 22 22" />
                <line x1="12" y1="2" x2="12" y2="22" strokeWidth="1.6" opacity="0.7" />
                <line x1="7" y1="12" x2="17" y2="12" strokeWidth="1.8" opacity="0.8" />
              </svg>
            </span>
            <span className="amda-brand-name">AMDA</span>
          </button>
          <button ref={closeRef} type="button" className="amda-nav-toggle amda-drawer-close" onClick={onClose} aria-label="Close navigation">
            <X size={16} />
          </button>
        </div>

        <nav className="amda-nav">
          {NAV_GROUPS.map((group, gi) => (
            <div key={gi} className="amda-nav-group">
              {group.label && <div className="amda-nav-group-label">{group.label}</div>}
              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => go(item.id)}
                    className={`amda-nav-item${isActive ? ' is-active' : ''}`}
                    aria-current={isActive ? 'page' : undefined}
                  >
                    <Icon size={16} className="amda-nav-icon" />
                    <span className="amda-nav-label">{item.label}</span>
                    {item.badge && !isActive && <span className="amda-nav-badge">{item.badge}</span>}
                  </button>
                );
              })}
            </div>
          ))}

          <div className="amda-nav-group amda-nav-group--footer">
            <button
              type="button"
              onClick={() => { onOpenSettings(); onClose?.(); }}
              className={`amda-nav-item${activeTab === 'settings' ? ' is-active' : ''}`}
            >
              <Settings size={16} className="amda-nav-icon" />
              <span className="amda-nav-label">Settings</span>
            </button>
          </div>
        </nav>

        <div className="amda-persistence-card">
          <div className="amda-persistence-head">
            <span>Persistence</span>
            <span className={`status-dot ${isSupabase ? 'status-dot-emerald' : 'status-dot-blue'}`} />
          </div>
          <div className="amda-persistence-mode">
            <Database size={11} />
            <span>{isSupabase ? 'Supabase PostgreSQL' : 'Local memory'}</span>
          </div>
          <p>
            {isSupabase
              ? 'Project access is checked by the API on every request.'
              : 'In-memory store; data is lost when the backend restarts.'}
          </p>
        </div>
      </aside>
    </>
  );
};
