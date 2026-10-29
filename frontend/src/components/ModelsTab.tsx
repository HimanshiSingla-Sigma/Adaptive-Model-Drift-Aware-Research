import React, { useState, useEffect } from 'react';
import {
  Award,
  CheckCircle2,
  Sliders,
  BarChart,
  ShieldAlert,
  Box,
  GitBranch,
  RefreshCw,
  Loader2,
  History,
  AlertCircle,
  Database,
  ArrowRight,
  TrendingUp,
  Cpu,
} from 'lucide-react';
import { ChampionModel, MLflowModelVersion } from '../types';
import { api } from '../api/client';
import { Panel, StatusBadge, EmptyState, ErrorState, LoadingState } from './shared/States';

interface ModelsTabProps {
  champion: ChampionModel | null;
  projectId?: string;
}

export const ModelsTab: React.FC<ModelsTabProps> = ({ champion, projectId }) => {
  const [modelHistory, setModelHistory] = useState<MLflowModelVersion[]>([]);
  const [versions, setVersions] = useState<any[]>([]);
  const [promotions, setPromotions] = useState<any[] | null>(null);
  const [promotionsError, setPromotionsError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const loadHistory = async () => {
    setLoading(true);
    try {
      setPromotionsError(null);
      const [data, mvs, promos] = await Promise.all([
        api.getModelHistory(undefined, projectId),
        projectId ? api.listModelVersions(projectId).catch(() => []) : Promise.resolve([]),
        projectId
          ? api.getChampionHistory(projectId).catch((e: any) => { setPromotionsError(e.message); return null; })
          : Promise.resolve([]),
      ]);
      setPromotions(promos ? [...promos].sort((a: any, b: any) => String(b.created_at).localeCompare(String(a.created_at))) : null);
      setModelHistory(data || []);
      setVersions([...(mvs || [])].sort((a, b) => String(a.created_at).localeCompare(String(b.created_at))));
    } catch (err) {
      console.error('Failed to load MLflow model history:', err);
      setModelHistory([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, [projectId]);

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Incumbent Champion Card */}
      {champion ? (
        <div className="card bg-[#0e1422] border border-white/[0.08] p-6 rounded-2xl shadow-xl border-l-4 border-l-emerald-500">
          <div className="card-header pb-3 mb-5 border-b border-white/[0.08] flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 flex items-center justify-center font-bold">
                <Award size={20} />
              </div>
              <div>
                <h2 className="card-title text-base font-bold text-white">
                  Active Champion Model: {champion.model_name}
                </h2>
                <span className="text-xs text-text-muted">
                  Current champion: the model monitoring and adaptation decisions are evaluated against
                </span>
              </div>
            </div>
            <span className="badge badge-emerald font-mono text-xs">
              Champion v{champion.version_number ?? '?'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
            <div className="stat-card">
              <div className="stat-label">Model Family</div>
              <div className="stat-value text-indigo-300 text-lg truncate">
                {champion.model_type}
              </div>
              <div className="stat-sub">Supervised Classifier</div>
            </div>

            <div className="stat-card">
              <div className="stat-label">Holdout Macro-F1</div>
              <div className="stat-value text-emerald-400 text-xl font-bold font-mono">
                {champion.metrics?.metrics?.macro_f1 !== undefined
                  ? champion.metrics.metrics.macro_f1.toFixed(4)
                  : <span className="amda-na">Not available</span>}
              </div>
              <div className="stat-sub">Holdout performance at registration</div>
            </div>

            <div className="stat-card">
              <div className="stat-label">Holdout Accuracy</div>
              <div className="stat-value text-sky-400 text-xl font-bold font-mono">
                {champion.metrics?.metrics?.accuracy !== undefined
                  ? (champion.metrics.metrics.accuracy * 100).toFixed(1) + '%'
                  : <span className="amda-na">Not available</span>}
              </div>
              <div className="stat-sub">Holdout split at registration</div>
            </div>

            <div className="stat-card">
              <div className="stat-label">Holdout Precision</div>
              <div className="stat-value text-purple-300 text-xl font-bold font-mono">
                {champion.metrics?.metrics?.precision !== undefined
                  ? champion.metrics.metrics.precision.toFixed(4)
                  : <span className="amda-na">Not available</span>}
              </div>
              <div className="stat-sub">Macro Precision</div>
            </div>
          </div>

          <div className="p-3.5 rounded-xl bg-black/30 border border-white/[0.05] flex flex-wrap items-center justify-between gap-3 text-xs font-mono text-text-muted">
            <div className="flex items-center gap-3">
              <span>Status: <strong className="text-emerald-400">CHAMPION</strong></span>
              <span>•</span>
              <span>Drift reference: its recorded training data</span>
            </div>
            <div className="text-[11px]">
              Replaced only by an explicit, atomic promotion
            </div>
          </div>
        </div>
      ) : (
        <div className="card p-8 rounded-2xl bg-[#0d1220] border border-dashed border-white/10 text-center space-y-3">
          <div className="w-12 h-12 rounded-2xl bg-amber-500/10 text-amber-400 flex items-center justify-center mx-auto">
            <Award size={24} />
          </div>
          <h3 className="text-base font-bold text-white">No Active Champion Model</h3>
          <p className="text-xs text-text-muted max-w-md mx-auto leading-relaxed">
            No production champion model is currently registered. Train an initial model in the AutoML Studio tab to establish your baseline.
          </p>
        </div>
      )}

      {/* Champion promotion history (existing endpoint: /adaptation/projects/{id}/champion/history) */}
      <Panel title="Champion history" actions={<span className="amda-small amda-muted">Promotions and rollbacks recorded by the backend</span>}>
        {promotionsError ? (
          <ErrorState message={promotionsError} onRetry={loadHistory} />
        ) : promotions === null ? (
          <LoadingState label="Loading champion history…" rows={2} />
        ) : promotions.length === 0 ? (
          <EmptyState title="No champion changes yet" description="The first champion and every promotion or rollback will appear here." />
        ) : (
          <div className="amda-table-scroll">
            <table className="amda-table">
              <thead>
                <tr><th scope="col">When</th><th scope="col">Action</th><th scope="col">New champion</th><th scope="col">Previous</th><th scope="col">Status</th><th scope="col">Reason</th></tr>
              </thead>
              <tbody>
                {promotions.map((p) => {
                  const v = (id?: string) => { const mv = versions.find((x) => String(x.id) === String(id)); return mv ? `v${mv.version_number}` : id ? String(id).slice(0, 8) : '—'; };
                  return (
                    <tr key={p.id}>
                      <td className="amda-mono">{p.created_at ? new Date(p.created_at).toLocaleString() : '—'}</td>
                      <td><StatusBadge tone="info">{p.action_type}</StatusBadge></td>
                      <td className="amda-mono">{v(p.candidate_model_version_id)}</td>
                      <td className="amda-mono">{p.prior_champion_version_id ? v(p.prior_champion_version_id) : 'none'}</td>
                      <td><StatusBadge tone={p.status === 'APPLIED' ? 'success' : 'neutral'}>{p.status}</StatusBadge></td>
                      <td className="amda-muted">{p.reason || '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* Model lineage: this project's recorded model versions, oldest first */}
      <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
        <div className="flex items-center justify-between border-b border-white/[0.07] pb-3">
          <div className="flex items-center gap-2">
            <GitBranch size={16} className="text-indigo-400" />
            <span className="text-xs font-bold text-white uppercase tracking-wider">Model Version Lineage</span>
          </div>
          <span className="badge badge-purple text-[10px] font-mono">{versions.length} version{versions.length === 1 ? '' : 's'}</span>
        </div>
        {versions.length === 0 ? (
          <div className="text-xs text-text-muted py-4 text-center">No model versions recorded for this project yet.</div>
        ) : (
          <div className="flex flex-wrap items-stretch gap-3">
            {versions.map((v) => {
              const status = v.is_champion ? 'CHAMPION' : String(v.status || 'candidate').toUpperCase();
              const f1 = v.metrics?.macro_f1;
              return (
                <div
                  key={v.id}
                  className={`p-3.5 rounded-xl border min-w-[180px] ${
                    v.is_champion ? 'border-emerald-500/40 bg-emerald-500/[0.04]' : 'border-white/[0.08] bg-black/20'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-white">v{v.version_number}</span>
                    <span className="text-[10px] font-mono text-text-muted">
                      {v.created_at ? new Date(v.created_at).toLocaleDateString() : ''}
                    </span>
                  </div>
                  <div className="text-[11px] text-text-secondary mt-1">{v.model_type || '—'}</div>
                  <div className="text-[11px] font-mono text-text-muted mt-0.5">
                    Macro-F1: {typeof f1 === 'number' ? f1.toFixed(4) : '—'}
                  </div>
                  <div className={`text-[10px] font-mono mt-1 ${v.is_champion ? 'text-emerald-400' : 'text-text-muted'}`}>{status}</div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* MLflow Model Registry & Lineage Table */}
      <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 border-b border-white/[0.07] pb-3">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
              <Box size={18} />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="card-title text-base font-bold text-white">MLflow Model Registry</span>
                <span className="badge badge-purple text-[10px] font-mono">SQLite 3.17+</span>
              </div>
              <p className="text-xs text-text-muted mt-0.5">
                Versioned Champion & Candidate Model Artifacts with SHA-256 Checksum Provenance
              </p>
            </div>
          </div>
          <button
            onClick={loadHistory}
            disabled={loading}
            className="btn btn-secondary text-xs flex items-center gap-1.5 px-3 py-1.5 self-end sm:self-auto"
            title="Refresh MLflow registry runs"
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} />
            <span>Refresh Lineage</span>
          </button>
        </div>

        {loading && modelHistory.length === 0 ? (
          <div className="py-8 text-center text-text-muted text-xs flex items-center justify-center gap-2">
            <Loader2 size={16} className="animate-spin text-indigo-400" />
            Connecting to MLflow Model Registry...
          </div>
        ) : modelHistory.length === 0 ? (
          <div className="py-8 px-4 text-center rounded-xl border border-dashed border-white/10 bg-white/[0.01]">
            <History size={28} className="mx-auto mb-2 text-text-muted opacity-40" />
            <div className="text-sm font-semibold text-white mb-1">No Model Runs in Registry Yet</div>
            <p className="text-xs text-text-muted max-w-lg mx-auto">
              Trained models from the AutoML Studio tab will automatically appear here with MLflow Run IDs, holdout metrics, and version stage tags.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-[#121728] border-b border-white/[0.08] text-[11px] font-mono text-text-muted">
                  <th className="py-2.5 px-3">Model Name & Version</th>
                  <th className="py-2.5 px-3" title="Tag written when the run was logged, before the bootstrap / candidate gate. The current status is in the lineage above.">Stage at logging</th>
                  <th className="py-2.5 px-3 text-right">Holdout Macro-F1</th>
                  <th className="py-2.5 px-3 text-right">Accuracy</th>
                  <th className="py-2.5 px-3 text-right">Precision</th>
                  <th className="py-2.5 px-3 text-right">Recall</th>
                  <th className="py-2.5 px-3">MLflow Run ID</th>
                  <th className="py-2.5 px-3 text-right">Logged At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.04]">
                {modelHistory.map((m, idx) => (
                  <tr key={m.run_id || idx} className="hover:bg-white/[0.02]">
                    <td className="py-2.5 px-3">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-white font-mono text-xs">{m.model_name}</span>
                        {m.version !== undefined && (
                          <span className="px-1.5 py-0.2 rounded bg-indigo-500/10 text-indigo-300 border border-indigo-500/20 font-mono text-[10px]">
                            v{m.version}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-3">
                      {m.is_champion || m.stage?.includes('Champion') ? (
                        <span className="badge badge-green text-[10px] inline-flex items-center gap-1 font-semibold">
                          <Award size={10} />
                          {m.stage || 'Production Champion'}
                        </span>
                      ) : (
                        <span className="badge badge-purple text-[10px] inline-flex items-center gap-1">
                          <GitBranch size={10} />
                          {m.stage || 'Candidate'}
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono font-bold text-emerald-400">
                      {m.metrics?.macro_f1 !== undefined ? m.metrics.macro_f1.toFixed(4) : '—'}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-indigo-300">
                      {m.metrics?.accuracy !== undefined ? `${(m.metrics.accuracy * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-text-secondary">
                      {m.metrics?.precision !== undefined ? m.metrics.precision.toFixed(4) : '—'}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-text-secondary">
                      {m.metrics?.recall !== undefined ? m.metrics.recall.toFixed(4) : '—'}
                    </td>
                    <td className="py-2.5 px-3">
                      <span className="font-mono text-[11px] text-text-muted bg-black/40 px-2 py-0.5 rounded border border-white/[0.08]" title={m.run_id}>
                        {m.run_id ? m.run_id.slice(0, 8) + '...' : 'local'}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-right text-text-muted font-mono text-[11px]">
                      {m.created_at ? new Date(m.created_at).toLocaleDateString() : 'Active'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
