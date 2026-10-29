import React, { useState, useEffect } from 'react';
import {
  FolderGit2,
  Plus,
  Database,
  Calendar,
  CheckCircle2,
  Award,
  Layers,
  ArrowRight,
  ShieldCheck,
  Search,
} from 'lucide-react';
import { api } from '../api/client';
import { AuthSession } from '../types';

interface ProjectsTabProps {
  session: AuthSession | null;
  onSelectProject: (projectId: string, projectName: string) => void;
  onOpenAuth: () => void;
}

export const ProjectsTab: React.FC<ProjectsTabProps> = ({
  session,
  onSelectProject,
  onOpenAuth,
}) => {
  const [projects, setProjects] = useState<any[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [showCreateModal, setShowCreateModal] = useState<boolean>(false);
  const [newProjectName, setNewProjectName] = useState<string>('');
  const [newProjectDesc, setNewProjectDesc] = useState<string>('');
  const [creating, setCreating] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadProjects = async () => {
    setLoading(true);
    setError(null);
    try {
      const projs = await api.listProjects();
      setProjects(projs || []);
    } catch (err: any) {
      // No invented placeholder projects: show the failure instead
      setProjects([]);
      setError(`Could not load projects: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, [session]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newProjectName.trim()) return;

    setCreating(true);
    try {
      const created = await api.createProject({
        name: newProjectName.trim(),
        description: newProjectDesc.trim(),
      });
      setShowCreateModal(false);
      setNewProjectName('');
      setNewProjectDesc('');
      await loadProjects();
      if (created?.id) {
        onSelectProject(created.id, created.name);
      }
    } catch (err: any) {
      setError(`Failed to create project: ${err.message}`);
    } finally {
      setCreating(false);
    }
  };

  const filteredProjects = projects.filter((p) =>
    p.name?.toLowerCase().includes(searchQuery.toLowerCase()) ||
    p.description?.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div className="amda-page">
      {/* Toolbar (the page title is in the app header) */}
      <div className="amda-toolbar">
        <label className="amda-search">
          <Search size={14} aria-hidden="true" />
          <span className="sr-only">Filter projects</span>
          <input
            type="text"
            placeholder="Filter projects"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </label>
        <button type="button" onClick={() => setShowCreateModal(true)} className="amda-button amda-button--primary">
          <Plus size={14} aria-hidden="true" />
          <span>New project</span>
        </button>
      </div>

      {error && !showCreateModal && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/20 text-xs text-rose-300">{error}</div>
      )}

      {/* Projects Grid */}
      {loading ? (
        <div className="p-12 text-center text-text-muted text-xs">
          <div className="animate-spin w-6 h-6 border-2 border-indigo-500 border-t-transparent rounded-full mx-auto mb-3" />
          Loading isolated project workspaces...
        </div>
      ) : filteredProjects.length === 0 ? (
        <div className="card p-12 text-center">
          <FolderGit2 size={36} className="mx-auto text-text-muted mb-3" />
          <h3 className="text-sm font-semibold text-white mb-1">No Projects Found</h3>
          <p className="text-xs text-text-muted mb-4">
            {searchQuery ? 'No projects match your search query.' : 'Create your first project to begin training models.'}
          </p>
          <button
            onClick={() => setShowCreateModal(true)}
            className="btn btn-primary text-xs inline-flex items-center gap-1.5"
          >
            <Plus size={14} />
            <span>Create Project</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {filteredProjects.map((p) => {
            const isCurrent = session?.project?.id === p.id;
            return (
              <div
                key={p.id}
                className={`card p-5 rounded-2xl flex flex-col justify-between transition border ${
                  isCurrent
                    ? 'border-indigo-500 bg-[#10162a] shadow-lg shadow-indigo-500/10'
                    : 'border-white/[0.07] bg-[#0c101c] hover:border-white/20'
                }`}
              >
                <div>
                  <div className="flex items-start justify-between gap-2 mb-3">
                    <span className="badge badge-purple text-[10px] font-mono font-semibold">
                      ID: {p.id.slice(0, 8)}...
                    </span>
                    {isCurrent && (
                      <span className="badge badge-green text-[10px] font-semibold flex items-center gap-1">
                        <CheckCircle2 size={10} /> Active
                      </span>
                    )}
                  </div>

                  <h3 className="font-semibold text-white text-sm mb-1.5 line-clamp-1">{p.name}</h3>
                  <p className="text-xs text-text-muted line-clamp-2 mb-4 leading-relaxed">
                    {p.description || 'Production MLOps workspace for supervised baseline training and drift adaptation.'}
                  </p>

                  <div className="space-y-2 pt-3 border-t border-white/[0.05] text-[11px] text-text-secondary">
                    <div className="flex items-center justify-between">
                      <span className="text-text-muted flex items-center gap-1.5">
                        <Award size={12} className="text-amber-400" /> Champion
                      </span>
                      <span className="font-mono text-white">
                        {p.champion_version != null ? `v${p.champion_version}` : 'None'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-text-muted flex items-center gap-1.5">
                        <Layers size={12} className="text-indigo-400" /> Champion trained on
                      </span>
                      <span className="font-mono text-white">
                        {p.champion_training_data || '—'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-text-muted flex items-center gap-1.5">
                        <Database size={12} className="text-emerald-400" /> Your access
                      </span>
                      <span className="text-emerald-400 font-medium">
                        {p.owner_id && p.owner_id === session?.user?.id ? 'Owner' : 'Member'}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="pt-4 mt-4 border-t border-white/[0.05] flex items-center justify-between">
                  <span className="text-[10px] text-text-muted flex items-center gap-1">
                    <Calendar size={10} />
                    {p.created_at ? new Date(p.created_at).toLocaleDateString() : 'Active'}
                  </span>

                  <button
                    onClick={() => onSelectProject(p.id, p.name)}
                    className={`btn text-xs px-3 py-1.5 flex items-center gap-1.5 ${
                      isCurrent
                        ? 'btn-secondary text-indigo-300'
                        : 'btn-primary'
                    }`}
                  >
                    <span>{isCurrent ? 'Current Workspace' : 'Open Workspace'}</span>
                    <ArrowRight size={12} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Create Project Modal */}
      {showCreateModal && (
        <div className="amda-modal-backdrop" onClick={() => setShowCreateModal(false)}>
          <div
            className="relative max-w-md w-full p-6 rounded-2xl bg-[#0e1424] border border-white/10 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <FolderGit2 className="text-indigo-400" size={18} />
                <h3 className="font-bold text-white text-base">Create New Project</h3>
              </div>
              <button
                onClick={() => setShowCreateModal(false)}
                className="text-text-muted hover:text-white text-sm"
              >
                ✕
              </button>
            </div>

            {error && (
              <div className="p-3 mb-4 rounded-xl bg-rose-500/10 border border-rose-500/20 text-xs text-rose-300">
                {error}
              </div>
            )}

            <form onSubmit={handleCreate} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                  Project Name *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Supply Chain Demand Forecasting"
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  className="w-full bg-[#111728] border border-white/10 rounded-xl px-3.5 py-2 text-xs text-white placeholder:text-text-muted outline-none focus:border-indigo-500 transition"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                  Description
                </label>
                <textarea
                  rows={3}
                  placeholder="Briefly describe the domain, target column, and adaptation goals..."
                  value={newProjectDesc}
                  onChange={(e) => setNewProjectDesc(e.target.value)}
                  className="w-full bg-[#111728] border border-white/10 rounded-xl px-3.5 py-2 text-xs text-white placeholder:text-text-muted outline-none focus:border-indigo-500 transition resize-none"
                />
              </div>

              <div className="p-3 rounded-xl bg-white/[0.02] border border-white/[0.06] text-[11px] text-text-muted flex items-start gap-2">
                <ShieldCheck size={14} className="text-emerald-400 mt-0.5 shrink-0" />
                <span>
                  All models, datasets, MLflow runs, drift logs, and adaptation approvals will be isolated to this workspace.
                </span>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="btn btn-secondary text-xs px-4 py-2"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating || !newProjectName.trim()}
                  className="btn btn-primary text-xs px-4 py-2 flex items-center gap-2"
                >
                  {creating ? 'Creating...' : 'Create Project'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
