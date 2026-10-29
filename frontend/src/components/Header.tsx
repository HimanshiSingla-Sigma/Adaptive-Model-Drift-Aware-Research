import React from 'react';
import { LogOut, ChevronDown, Lock, Sparkles, Menu } from 'lucide-react';
import { HealthStatus, AuthSession } from '../types';

interface HeaderProps {
  health: HealthStatus | null;
  session: AuthSession | null;
  activeProjectName?: string;
  activeProjectId?: string;
  userProjects?: any[];
  onSelectProject?: (id: string) => void;
  onOpenAuth: () => void;
  onLogout: () => void;
  onGoToLanding?: () => void;
  /** Page title and one-line description for the current screen */
  title?: string;
  description?: string;
  /** Opens the navigation drawer below 1024px */
  onOpenNav?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  health,
  session,
  activeProjectName = 'Default Project',
  activeProjectId,
  userProjects = [],
  onSelectProject,
  onOpenAuth,
  onLogout,
  onGoToLanding,
  title,
  description,
  onOpenNav,
}) => {
  const persistenceMode = health?.persistence?.mode || 'Local Memory';
  const isSupabase = health?.persistence?.supabase_connected || persistenceMode.toLowerCase().includes('supabase');

  const displayName = session?.user?.display_name || 'Account';
  const initial = displayName.charAt(0).toUpperCase();

  return (
    <header className="amda-header">
      <div className="amda-header-left">
        <button type="button" className="amda-nav-toggle" onClick={onOpenNav} aria-label="Open navigation">
          <Menu size={16} />
        </button>
        {title && (
          <div className="amda-page-heading">
            <h1 className="amda-page-title">{title}</h1>
            {description && <p className="amda-page-desc">{description}</p>}
          </div>
        )}
      </div>

      <div className="amda-header-right">
        {/* Project selector: switches the project every screen works on */}
        {userProjects.length > 0 ? (
          <label className="amda-select-wrap">
            <span className="sr-only">Active project</span>
            <select
              value={activeProjectId || session?.project?.id || ''}
              onChange={(e) => onSelectProject && onSelectProject(e.target.value)}
              className="amda-select"
            >
              {userProjects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <ChevronDown size={12} className="amda-select-caret" aria-hidden="true" />
          </label>
        ) : (
          <div className="amda-chip">{activeProjectName}</div>
        )}

        <div className="amda-chip amda-hide-md" title={`Persistence: ${persistenceMode}`}>
          <span className={`status-dot ${isSupabase ? 'status-dot-emerald' : 'status-dot-blue'}`} />
          <span>{isSupabase ? 'Supabase' : 'Local memory'}</span>
        </div>

        {onGoToLanding && (
          <button type="button" onClick={onGoToLanding} className="amda-chip amda-chip-button amda-hide-md" title="Return to public landing page">
            <Sparkles size={12} aria-hidden="true" />
            <span>Landing page</span>
          </button>
        )}

        {session ? (
          <div className="amda-account">
            <button type="button" onClick={onOpenAuth} className="amda-account-button" aria-label={`Account: ${displayName}`}>
              <span className="amda-avatar" aria-hidden="true">{initial}</span>
              <span className="amda-account-name">{displayName}</span>
            </button>
            <button type="button" onClick={onLogout} title="Sign out" aria-label="Sign out" className="amda-icon-button amda-icon-button--danger">
              <LogOut size={14} />
            </button>
          </div>
        ) : (
          <button type="button" onClick={onOpenAuth} className="btn btn-primary amda-signin">
            <Lock size={12} aria-hidden="true" />
            <span>Sign in</span>
          </button>
        )}
      </div>
    </header>
  );
};
