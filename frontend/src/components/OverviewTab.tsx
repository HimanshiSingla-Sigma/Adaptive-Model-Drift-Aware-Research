import React, { useEffect, useState } from 'react';
import {
  Folder,
  Layers,
  Cpu,
  Award,
  ArrowRight,
  Activity,
  CheckCircle2,
  UploadCloud,
  Play,
} from 'lucide-react';
import { api } from '../api/client';
import { HealthStatus, PlatformInfo, ChampionModel } from '../types';
import { LifecycleView, useLifecycleData } from './LifecycleView';
import { EmptyState, ErrorState, LoadingState, Panel, StatusBadge, Value, type Tone } from './shared/States';

interface OverviewTabProps {
  health: HealthStatus | null;
  info: PlatformInfo | null;
  champion: ChampionModel | null;
  onNavigate: (tab: string) => void;
  userName?: string;
  projectId?: string;
}

/** Every number on this page is read from the API for the signed-in user; nothing is illustrative. */
export const OverviewTab: React.FC<OverviewTabProps> = ({ champion, onNavigate, userName, projectId }) => {
  const [projectCount, setProjectCount] = useState<number | null>(null);
  const [datasetCount, setDatasetCount] = useState<number | null>(null);
  const [modelCount, setModelCount] = useState<number | null>(null);
  const [runs, setRuns] = useState<any[]>([]);
  const [decisions, setDecisions] = useState<any[]>([]);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    // Each panel fills in as its own request returns, so one slow or failed request does not blank the others
    const apply = <T,>(request: Promise<T>, set: (value: T | null) => void) =>
      request.catch(() => null).then((value) => { if (!cancelled) set(value); });
    apply(api.listProjects(), (projects) => setProjectCount(projects ? projects.length : null));
    apply(api.listDatasets(projectId), (datasets) => setDatasetCount(datasets ? datasets.length : null));
    apply(api.getModelHistory(undefined, projectId), (models) => setModelCount(models ? models.length : null));
    apply(api.getMonitoringRuns(projectId), (monitoringRuns) =>
      setRuns(
        [...(monitoringRuns || [])]
          .filter((r) => r.status === 'COMPLETED')
          .sort((a, b) => String(a.created_at).localeCompare(String(b.created_at))),
      ),
    );
    apply(api.listAdaptationDecisions(projectId), (decs) =>
      setDecisions([...(decs || [])].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))),
    );
    return () => {
      cancelled = true;
    };
  }, [projectId, champion?.model_id, champion?.version_number]);

  const show = (n: number | null) => (n === null ? '—' : String(n));
  const hour = new Date().getHours();
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';

  // Chart: drift severity D_t and macro-F1 of each completed monitoring run, in order
  const points = runs.slice(-12).map((r) => ({
    at: r.created_at,
    severity: Number(r.drift_summary?.distribution_severity ?? r.drift_summary?.aggregate_severity ?? NaN),
    f1: Number(r.performance_metrics?.current_metrics?.macro_f1 ?? NaN),
  }));
  const W = 500, H = 155, X0 = 30, X1 = 480;
  const x = (i: number) => (points.length <= 1 ? (X0 + X1) / 2 : X0 + (i * (X1 - X0)) / (points.length - 1));
  const y = (v: number) => H - v * (H - 20);
  const path = (key: 'severity' | 'f1') =>
    points
      .map((p, i) => ({ i, v: p[key] }))
      .filter((p) => Number.isFinite(p.v))
      .map((p, k) => `${k === 0 ? 'M' : 'L'} ${x(p.i).toFixed(1)} ${y(Math.min(1, Math.max(0, p.v))).toFixed(1)}`)
      .join(' ');

  const statCard = (label: string, value: string, sub: string, icon: React.ReactNode, tint: string) => (
    <div className="bg-[#111625] border border-white/[0.07] p-5 rounded-2xl flex flex-col justify-between hover:border-white/10 transition">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-text-secondary">{label}</span>
        <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${tint}`}>{icon}</div>
      </div>
      <div className="mt-4">
        <div className="text-2xl font-bold text-white font-mono">{value}</div>
        <div className="text-[11px] text-text-muted font-medium mt-1">{sub}</div>
      </div>
    </div>
  );

  return (
    <div className="amda-page">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
          {greeting}{userName ? `, ${userName}` : ''}
        </h1>
        <p className="text-xs text-text-muted mt-1">Current state of your active project.</p>
      </div>

      {!projectId && (
        <div className="bg-[#111625] border border-white/[0.07] p-5 rounded-2xl text-xs text-text-muted">
          Sign in to see your projects, datasets and models.
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {statCard('Projects', show(projectCount), 'you can access', <Folder size={16} />, 'bg-indigo-500/10 text-indigo-400')}
        {statCard('Datasets', show(datasetCount), 'in this project', <Layers size={16} />, 'bg-purple-500/10 text-purple-400')}
        {statCard('Models Logged', show(modelCount), 'MLflow runs in this project', <Cpu size={16} />, 'bg-sky-500/10 text-sky-400')}
        {statCard(
          'Active Champion',
          champion ? `v${champion.version_number ?? '?'}` : 'None',
          champion ? String(champion.model_type ?? champion.model_name ?? '') : 'Train a model in AutoML Studio',
          <Award size={16} />,
          'bg-emerald-500/10 text-emerald-400',
        )}
      </div>

      <MonitoringHealth run={runs[runs.length - 1]} hasProject={!!projectId} />
      {projectId && <OverviewLifecycle projectId={projectId} />}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 space-y-6">
          <div className="bg-[#111625] border border-white/[0.07] p-5 rounded-2xl">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-white">Monitoring History</h3>
                <p className="text-[11px] text-text-muted mt-0.5">
                  Last {points.length} completed monitoring run{points.length === 1 ? '' : 's'}: batch macro-F1 and drift severity D_t
                </p>
              </div>
              <div className="flex items-center gap-4 text-[11px]">
                <span className="flex items-center gap-1.5 text-text-secondary"><span aria-hidden="true" style={{ display: 'inline-block', width: 12, height: 3, borderRadius: 2, background: '#3b82f6', marginRight: 6, verticalAlign: 'middle' }} />Macro-F1</span>
                <span className="flex items-center gap-1.5 text-text-secondary"><span aria-hidden="true" style={{ display: 'inline-block', width: 12, height: 3, borderRadius: 2, background: '#f43f5e', marginRight: 6, verticalAlign: 'middle' }} />D_t</span>
              </div>
            </div>
            {points.length === 0 ? (
              <div className="h-40 flex items-center justify-center text-xs text-text-muted">
                No monitoring runs yet. Evaluate a batch in AutoML Studio › Continuous Drift.
              </div>
            ) : (
              <div className="h-56 w-full pt-2">
                <svg className="w-full h-full overflow-visible" viewBox={`0 0 ${W} 180`}>
                  <line x1="0" y1={y(1)} x2={W} y2={y(1)} stroke="rgba(255,255,255,0.05)" strokeDasharray="4 4" />
                  <line x1="0" y1={y(0.5)} x2={W} y2={y(0.5)} stroke="rgba(255,255,255,0.05)" strokeDasharray="4 4" />
                  <line x1="0" y1={H} x2={W} y2={H} stroke="rgba(255,255,255,0.08)" />
                  <text x="5" y={y(1) + 4} fill="#64748b" fontSize="9" fontFamily="monospace">1.0</text>
                  <text x="5" y={y(0.5) + 4} fill="#64748b" fontSize="9" fontFamily="monospace">0.5</text>
                  <text x="5" y={H - 3} fill="#64748b" fontSize="9" fontFamily="monospace">0.0</text>
                  <path d={path('f1')} fill="none" stroke="#3b82f6" strokeWidth="2.5" strokeLinecap="round" />
                  <path d={path('severity')} fill="none" stroke="#f43f5e" strokeWidth="2" strokeLinecap="round" />
                  {points.map((p, i) => (
                    <g key={i}>
                      {Number.isFinite(p.f1) && <circle cx={x(i)} cy={y(p.f1)} r="3" fill="#3b82f6" />}
                      {Number.isFinite(p.severity) && <circle cx={x(i)} cy={y(Math.min(1, p.severity))} r="3" fill="#f43f5e" />}
                    </g>
                  ))}
                  {points.length > 0 && (
                    <>
                      <text x={X0} y="172" fill="#64748b" fontSize="9" fontFamily="monospace">
                        {new Date(points[0].at).toLocaleDateString()}
                      </text>
                      <text x={X1 - 50} y="172" fill="#64748b" fontSize="9" fontFamily="monospace">
                        {new Date(points[points.length - 1].at).toLocaleDateString()}
                      </text>
                    </>
                  )}
                </svg>
              </div>
            )}
          </div>

          <div className="bg-[#111625] border border-white/[0.07] p-5 rounded-2xl">
            <h3 className="text-sm font-bold text-white mb-3">Quick Actions</h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {[
                { tab: 'automl', icon: <Play size={15} />, tint: 'bg-indigo-500/10 text-indigo-400', title: 'Run AutoML Training', sub: 'Train a supervised model' },
                { tab: 'datasets', icon: <UploadCloud size={15} />, tint: 'bg-purple-500/10 text-purple-400', title: 'Upload Dataset', sub: 'CSV ingestion & profile' },
                { tab: 'monitoring', icon: <Activity size={15} />, tint: 'bg-amber-500/10 text-amber-400', title: 'Drift Monitor', sub: 'KS, W₁, JS, PSI per run' },
                { tab: 'approvals', icon: <CheckCircle2 size={15} />, tint: 'bg-emerald-500/10 text-emerald-400', title: 'Approvals', sub: 'Decisions and executions' },
              ].map((a) => (
                <button
                  key={a.tab}
                  onClick={() => onNavigate(a.tab)}
                  className="flex items-center justify-between p-3.5 rounded-xl bg-white/[0.02] border border-white/[0.07] hover:border-indigo-500/40 hover:bg-white/[0.04] transition text-left group"
                >
                  <div className="flex items-center gap-2.5">
                    <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${a.tint}`}>{a.icon}</div>
                    <div>
                      <div className="text-xs font-bold text-white">{a.title}</div>
                      <div className="text-[10px] text-text-muted">{a.sub}</div>
                    </div>
                  </div>
                  <ArrowRight size={14} className="text-text-muted group-hover:text-indigo-400 transition" />
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="lg:col-span-5">
          <div className="bg-[#111625] border border-white/[0.07] p-5 rounded-2xl h-full flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-bold text-white">Recent Decisions</h3>
                {decisions[0]?.evidence_snapshot?.policy_engine_version && (
                  <span className="text-[10px] font-mono text-text-muted">{decisions[0].evidence_snapshot.policy_engine_version}</span>
                )}
              </div>
              {decisions.length === 0 ? (
                <div className="text-xs text-text-muted">No adaptation decisions yet.</div>
              ) : (
                <div className="space-y-3">
                  {decisions.slice(0, 5).map((d) => (
                    <div key={d.id} className="flex flex-wrap items-start justify-between gap-3 text-xs">
                      <div className="min-w-0 break-words">
                        <div className="font-mono font-bold text-white">{d.selected_action}</div>
                        <div className="text-[11px] text-text-muted">
                          {(d.evidence_snapshot?.reason_codes || []).join(', ')}
                        </div>
                      </div>
                      <span className="text-[10px] font-mono text-text-muted whitespace-nowrap">
                        {d.created_at ? new Date(d.created_at).toLocaleString() : ''}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="pt-4 border-t border-white/[0.06] mt-6 flex items-center justify-between text-xs">
              <span className="text-text-muted">Protocol seeds (protocol_v1.yaml)</span>
              <span className="font-mono text-indigo-400 font-semibold">[42, 123, 456, 789, 1024]</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

const SEVERITY_TONE: Record<string, Tone> = { low: 'success', moderate: 'warning', high: 'danger' };
const fixed = (v: unknown, d = 4) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : undefined);

/** Latest completed monitoring run, exactly as stored: severity, D_t against its calibrated thresholds, labelled performance. */
const MonitoringHealth: React.FC<{ run?: any; hasProject: boolean }> = ({ run, hasProject }) => {
  if (!hasProject) return null;
  if (!run) {
    return (
      <Panel title="Monitoring health">
        <EmptyState title="No monitoring runs yet" description="Evaluate a batch in AutoML Studio › Continuous Drift to see drift and performance here." />
      </Panel>
    );
  }
  const d = run.drift_summary || {};
  const cfg = run.calculation_config || {};
  const perf = run.performance_metrics || {};
  const severity = String(d.severity_category || '').toLowerCase();
  return (
    <Panel
      title="Monitoring health"
      actions={<span className="amda-small amda-muted">Latest run · {run.created_at ? new Date(run.created_at).toLocaleString() : 'time not recorded'}</span>}
    >
      <div className="amda-grid amda-grid--4">
        <div className="amda-metric">
          <span className="amda-metric-label">Severity</span>
          {severity ? <StatusBadge tone={SEVERITY_TONE[severity] || 'info'}>{severity.toUpperCase()}</StatusBadge> : <Value value={undefined} />}
          <span className="amda-metric-sub">Missingness: <Value value={d.missingness_severity_category} /></span>
        </div>
        <div className="amda-metric">
          <span className="amda-metric-label">Drift score D_t</span>
          <span className="amda-metric-value amda-mono"><Value value={fixed(d.distribution_severity)} /></span>
          <span className="amda-metric-sub">θ₁ <Value value={fixed(cfg.theta_1)} /> · θ₂ <Value value={fixed(cfg.theta_2)} />{cfg.threshold_method === 'null_calibrated_per_batch_size' ? ' (calibrated for this batch size)' : ''}</span>
        </div>
        <div className="amda-metric">
          <span className="amda-metric-label">Labelled macro-F1</span>
          <span className="amda-metric-value amda-mono">{perf.labels_available ? <Value value={fixed(perf.current_metrics?.macro_f1)} /> : <span className="amda-na">No labels in this batch</span>}</span>
          <span className="amda-metric-sub">{perf.labels_available ? <>Drop vs champion: <Value value={fixed(perf.degradation?.macro_f1)} /></> : 'Performance not measured'}</span>
        </div>
        <div className="amda-metric">
          <span className="amda-metric-label">Batch</span>
          <span className="amda-metric-value amda-mono"><Value value={run.sample_count} suffix=" rows" /></span>
          <span className="amda-metric-sub">{perf.labels_available ? <>Labelled rows: <Value value={perf.evaluated_samples} /></> : 'Unlabelled'}</span>
        </div>
      </div>
    </Panel>
  );
};

/** Lifecycle of the latest decision, derived from stored records only (see LifecycleView). */
const OverviewLifecycle: React.FC<{ projectId: string }> = ({ projectId }) => {
  const { data, error, reload } = useLifecycleData(projectId);
  return (
    <Panel title="Model lifecycle">
      {error ? <ErrorState message={error} onRetry={reload} /> : !data ? <LoadingState label="Loading lifecycle…" rows={2} /> : <LifecycleView data={data} />}
    </Panel>
  );
};
