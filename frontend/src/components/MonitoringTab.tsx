import React, { useState, useEffect, useCallback } from 'react';
import {
  Activity,
  AlertTriangle,
  Loader2,
  Clock,
  Layers,
  Sliders,
  RefreshCw,
  Target, ChevronDown } from 'lucide-react';
import { api } from '../api/client';

interface MonitoringTabProps {
  projectId?: string;
}

type FeatureMetric = {
  feature_name?: string;
  feature_type?: string;
  status?: string;
  ks_statistic?: number;
  ks_p_value?: number;
  wasserstein_distance?: number;
  jensen_shannon_divergence?: number;
  population_stability_index?: number;
  severity?: number;
  is_ks_drift?: boolean;
  is_psi_drift?: boolean;
  is_missingness_drift?: boolean;
  missingness_delta?: number;
  unseen_categories?: string[];
};

const fmt = (v: unknown, digits = 3) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : '—');

const severityBadge = (category?: string) =>
  category === 'high' ? 'badge-rose' : category === 'moderate' ? 'badge-amber' : 'badge-green';

/** Displays persisted, project-scoped monitoring runs from the backend. No values are generated in the browser. */
export const MonitoringTab: React.FC<MonitoringTabProps> = ({ projectId }) => {
  const [runs, setRuns] = useState<any[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getMonitoringRuns(projectId);
      const sorted = [...(data || [])].sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
      setRuns(sorted);
      const latestCompleted = sorted.find((r) => r.status === 'COMPLETED');
      setSelectedRunId((prev) => (prev && sorted.some((r) => r.id === prev) ? prev : latestCompleted?.id ?? null));
    } catch (err: any) {
      setError(err?.message || 'Failed to load monitoring runs.');
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    loadRuns();
  }, [loadRuns]);

  if (!projectId) {
    return (
      <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] text-sm text-text-muted max-w-7xl mx-auto">
        Sign in and select a project to view its monitoring runs.
      </div>
    );
  }

  const run = runs.find((r) => r.id === selectedRunId);
  const summary = run?.drift_summary || {};
  const featureMetrics: Record<string, FeatureMetric> = run?.feature_metrics || {};
  const featureRows = Object.entries(featureMetrics).map(([name, m]) => ({ name, ...m }));
  const driftedCount = featureRows.filter((f) => f.is_ks_drift || f.is_psi_drift || f.is_missingness_drift).length;
  const perf = run?.performance_metrics || {};
  const config = run?.calculation_config || {};

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      <div className="card bg-[#0e1422] border border-white/[0.08] p-6 rounded-2xl flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center font-bold">
            <Activity size={20} />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white tracking-tight">Drift Monitor</h1>
            <p className="text-xs text-text-muted mt-0.5">
              Persisted monitoring runs for this project (KS, Wasserstein-1, Jensen–Shannon, PSI, missingness).
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2.5 flex-wrap w-full md:w-auto">
          <label className="amda-select-wrap">
          <span className="sr-only">Monitoring run</span>
          <select
            value={selectedRunId ?? ''}
            onChange={(e) => setSelectedRunId(e.target.value || null)}
            className="amda-select"
            disabled={runs.length === 0}
          >
            {runs.length === 0 && <option value="">No runs</option>}
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.created_at ? new Date(r.created_at).toLocaleString() : r.id} · {r.status}
              </option>
            ))}
          </select>
          <ChevronDown size={12} className="amda-select-caret" aria-hidden="true" />
          </label>
          <button className="btn btn-primary text-xs flex items-center gap-2 px-4 py-2" onClick={loadRuns} disabled={loading}>
            {loading ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="card p-4 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
          <AlertTriangle size={14} /> {error}
        </div>
      )}

      {!loading && !error && runs.length === 0 && (
        <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] text-sm text-text-muted">
          No monitoring runs yet. Run drift monitoring on a batch from the AutoML Studio to populate this view.
        </div>
      )}

      {run && run.status !== 'COMPLETED' && (
        <div className="card p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200">
          Run status {run.status}: {run.error_message || 'no drift evidence was produced.'}
        </div>
      )}

      {run && run.status === 'COMPLETED' && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07]">
              <div className="flex items-center justify-between text-xs text-text-muted">
                <span>Overall Severity</span>
                <Activity size={15} className="text-amber-400" />
              </div>
              <div className="mt-4">
                <span className={`badge text-xs font-bold uppercase tracking-wider py-1 px-3 ${severityBadge(summary.severity_category)}`}>
                  {summary.severity_category ?? 'unknown'}
                </span>
                <div className="text-[11px] text-text-muted mt-2">
                  Distribution: {summary.distribution_severity_category ?? '—'} · Missingness: {summary.missingness_severity_category ?? '—'}
                </div>
              </div>
            </div>

            <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07]">
              <div className="flex items-center justify-between text-xs text-text-muted">
                <span>Aggregate Score D_t</span>
                <span className="font-mono text-[11px]">
                  θ {fmt(summary.thresholds_used?.theta_1, 3)} / {fmt(summary.thresholds_used?.theta_2, 3)}
                </span>
              </div>
              <div className="mt-4">
                <div className="text-2xl font-bold text-amber-400 font-mono">{fmt(summary.distribution_severity ?? summary.aggregate_severity, 4)}</div>
                <div className="text-[11px] text-text-muted mt-1">
                  Weights KS/W₁/JS: {fmt(config.alpha_ks, 2)}/{fmt(config.beta_w1, 2)}/{fmt(config.gamma_js, 2)} · KS α {fmt(config.ks_significance, 2)}
                </div>
              </div>
            </div>

            <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07]">
              <div className="flex items-center justify-between text-xs text-text-muted">
                <span>Features Flagged</span>
                <Layers size={15} className="text-indigo-400" />
              </div>
              <div className="mt-4">
                <div className="text-2xl font-bold text-white font-mono">
                  {driftedCount} / {featureRows.length}
                </div>
                <div className="text-[11px] text-text-muted mt-1">KS (p &lt; α), PSI ≥ 0.10 or missingness Δ ≥ 0.15</div>
              </div>
            </div>

            <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07]">
              <div className="flex items-center justify-between text-xs text-text-muted">
                <span>Batch</span>
                <Clock size={15} className="text-text-muted" />
              </div>
              <div className="mt-4">
                <div className="text-2xl font-bold text-white font-mono">{run.sample_count ?? '—'} rows</div>
                <div className="text-[11px] text-text-muted mt-1">{run.created_at ? new Date(run.created_at).toLocaleString() : '—'}</div>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-8 card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
              <div className="flex items-center gap-2 border-b border-white/[0.07] pb-3">
                <Sliders size={16} className="text-indigo-400" />
                <span className="text-xs font-bold text-white uppercase tracking-wider">Feature Drift Details</span>
              </div>
              <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="bg-[#121728] border-b border-white/[0.08] text-[11px] font-mono text-text-muted">
                      <th className="py-2.5 px-3">Feature</th>
                      <th className="py-2.5 px-3">Type</th>
                      <th className="py-2.5 px-3">KS (p)</th>
                      <th className="py-2.5 px-3">W₁</th>
                      <th className="py-2.5 px-3">JS</th>
                      <th className="py-2.5 px-3">PSI</th>
                      <th className="py-2.5 px-3">s_j</th>
                      <th className="py-2.5 px-3">Missing Δ</th>
                      <th className="py-2.5 px-3 text-right">Flags</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.04]">
                    {featureRows.map((row) => {
                      const flags = [
                        row.is_ks_drift ? 'KS' : null,
                        row.is_psi_drift ? 'PSI' : null,
                        row.is_missingness_drift ? 'MISSING' : null,
                        row.unseen_categories && row.unseen_categories.length ? 'UNSEEN' : null,
                      ].filter(Boolean);
                      return (
                        <tr key={row.name} className="hover:bg-white/[0.02]">
                          <td className="py-2.5 px-3 font-semibold text-white font-mono">{row.name}</td>
                          <td className="py-2.5 px-3 text-text-muted">{row.feature_type ?? '—'}</td>
                          <td className="py-2.5 px-3 font-mono text-text-secondary">
                            {row.feature_type === 'categorical' ? 'n/a' : `${fmt(row.ks_statistic)} (${fmt(row.ks_p_value, 3)})`}
                          </td>
                          <td className="py-2.5 px-3 font-mono text-text-secondary">{row.feature_type === 'categorical' ? 'n/a' : fmt(row.wasserstein_distance)}</td>
                          <td className="py-2.5 px-3 font-mono text-text-secondary">{fmt(row.jensen_shannon_divergence)}</td>
                          <td className="py-2.5 px-3 font-mono text-text-secondary">{fmt(row.population_stability_index)}</td>
                          <td className="py-2.5 px-3 font-mono font-bold text-white">{row.status && row.status !== 'CALCULATED' ? row.status : fmt(row.severity)}</td>
                          <td className="py-2.5 px-3 font-mono text-text-secondary">{fmt(row.missingness_delta)}</td>
                          <td className="py-2.5 px-3 text-right">
                            <span className={`badge ${flags.length ? 'badge-rose' : 'badge-green'} text-[10px] font-mono`}>
                              {flags.length ? flags.join(' · ') : 'STABLE'}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="lg:col-span-4 card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
              <div className="flex items-center gap-2 border-b border-white/[0.07] pb-3">
                <Target size={16} className="text-purple-400" />
                <span className="text-xs font-bold text-white uppercase tracking-wider">Performance Evidence</span>
              </div>
              {perf.labels_available && perf.current_metrics ? (
                <div className="space-y-2 text-xs">
                  {Object.entries(perf.current_metrics as Record<string, number>).map(([k, v]) => (
                    <div key={k} className="flex justify-between font-mono">
                      <span className="text-text-muted">{k}</span>
                      <span className="text-white">
                        {fmt(v, 4)}
                        {perf.degradation && typeof perf.degradation[k] === 'number' && (
                          <span className={perf.degradation[k] > 0 ? 'text-rose-400' : 'text-emerald-400'} style={{ marginLeft: 10 }}>
                            Δ {fmt(perf.degradation[k], 4)}
                          </span>
                        )}
                      </span>
                    </div>
                  ))}
                  <div className="text-[11px] text-text-muted pt-2">
                    Evaluated on {perf.evaluated_samples ?? '—'} labelled rows. Δ is the absolute drop vs the champion's baseline (metric points).
                  </div>
                </div>
              ) : (
                <div className="text-xs text-text-muted">
                  Performance not evaluated ({perf.status ?? 'no labels'}). Feature drift alone is not evidence of degraded performance.
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
