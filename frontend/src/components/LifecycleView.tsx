/**
 * Model lifecycle for the active project, derived only from stored records:
 * model versions, monitoring runs, policy decisions, adaptation executions and champion promotions.
 * Nothing is shown as done unless a record says so; stages without records say "Not started" or "Unknown".
 */
import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import ElectricBorder from './landing/reactbits/ElectricBorder/ElectricBorder.jsx';
import { StatusBadge, type Tone } from './shared/States';

export interface LifecycleData {
  versions: any[];
  runs: any[];
  decisions: any[];
  executions: any[];
  promotions: any[];
}

const byNewest = (a: any, b: any) => String(b.created_at || '').localeCompare(String(a.created_at || ''));

/** Loads the five record types the lifecycle and the Decision Center read (all existing endpoints). */
export const useLifecycleData = (projectId?: string) => {
  const [data, setData] = useState<LifecycleData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const [versions, runs, decisions, executions, promotions] = await Promise.all([
        api.listModelVersions(projectId),
        api.getMonitoringRuns(projectId),
        api.listAdaptationDecisions(projectId),
        api.listProjectExecutions(projectId),
        api.getChampionHistory(projectId),
      ]);
      setData({
        versions: [...(versions || [])].sort(byNewest),
        runs: [...(runs || [])].sort(byNewest),
        decisions: [...(decisions || [])].sort(byNewest),
        executions: [...(executions || [])].sort(byNewest),
        promotions: [...(promotions || [])].sort(byNewest),
      });
    } catch (err: any) {
      setError(err?.message || 'Failed to load lifecycle records.');
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { setData(null); load(); }, [load]);
  return { data, error, loading, reload: load };
};

type StageState = { label: string; tone: Tone; detail: string; needsAction?: boolean };

/** Derives each stage from records; `focusDecisionId` selects which decision the adaptation stages describe. */
export const deriveStages = (d: LifecycleData, focusDecisionId?: string): { name: string; state: StageState }[] => {
  const champion = d.versions.find((v) => v.is_champion);
  const run = d.runs[0];
  const decision = focusDecisionId ? d.decisions.find((x) => String(x.id) === String(focusDecisionId)) : d.decisions[0];
  const attempts = decision ? d.executions.filter((e) => String(e.decision_id) === String(decision.id)) : [];
  const exec = attempts[0];
  const candidateId = exec?.candidate_model_version_id;
  const promotion = candidateId ? d.promotions.find((p) => String(p.candidate_model_version_id) === String(candidateId) && p.status === 'APPLIED') : undefined;
  const metrics = exec?.execution_metrics || {};

  const trained: StageState = champion
    ? { label: 'Done', tone: 'success', detail: `Champion v${champion.version_number} recorded ${new Date(champion.created_at).toLocaleString()}` }
    : { label: 'Not started', tone: 'neutral', detail: 'No champion model in this project yet' };

  const stages: { name: string; state: StageState }[] = [
    { name: 'Data & preprocessing', state: { ...trained, detail: champion ? 'Recorded with the champion (no separate timestamp is stored)' : trained.detail } },
    { name: 'Training & evaluation', state: trained },
    { name: 'Registration', state: trained },
    {
      name: 'Monitoring',
      state: run
        ? { label: run.status === 'COMPLETED' ? 'Done' : run.status, tone: run.status === 'COMPLETED' ? 'success' : 'danger', detail: `Latest run ${new Date(run.created_at).toLocaleString()} · ${run.sample_count ?? '?'} rows` }
        : { label: 'Not started', tone: 'neutral', detail: 'No monitoring runs yet' },
    },
    {
      name: 'Drift assessment',
      state: run?.drift_summary
        ? { label: String(run.drift_summary.severity_category || run.drift_summary.overall_severity_category || 'recorded').toUpperCase(), tone: 'info', detail: `D_t ${Number(run.drift_summary.distribution_severity ?? run.drift_summary.aggregate_severity ?? NaN).toFixed(4)}` }
        : { label: 'Not started', tone: 'neutral', detail: 'Needs a monitoring run' },
    },
    {
      name: 'Decision',
      state: decision
        ? { label: decision.selected_action, tone: 'info', detail: (decision.evidence_snapshot?.reason_codes || []).join(', ') || 'No reason codes recorded' }
        : { label: 'Not started', tone: 'neutral', detail: 'No decision yet' },
    },
    {
      name: 'Adaptation',
      state: !decision
        ? { label: 'Not started', tone: 'neutral', detail: 'No decision yet' }
        : decision.selected_action === 'SKIP'
          ? { label: 'Not needed', tone: 'neutral', detail: 'SKIP keeps the champion' }
          : !exec
            ? { label: 'Awaiting approval', tone: 'warning', detail: 'Approve or reject this decision', needsAction: true }
            : exec.status === 'APPROVED'
              ? { label: 'Approved, not run', tone: 'warning', detail: 'Run the approved action', needsAction: true }
              : { label: exec.status, tone: exec.status === 'SUCCEEDED' ? 'success' : exec.status === 'FAILED' || exec.status === 'REJECTED' ? 'danger' : 'info', detail: `Attempt ${attempts.length}${exec.error_details ? ` · ${String(exec.error_details).slice(0, 80)}` : ''}` },
    },
    {
      name: 'Candidate evaluation',
      state: exec?.status === 'SUCCEEDED' && typeof metrics.passed_validation === 'boolean'
        ? metrics.passed_validation
          ? { label: 'Passed', tone: 'success', detail: `Macro-F1 gain ${Number(metrics.gain ?? NaN).toFixed(4)}` }
          : { label: 'Rejected', tone: 'danger', detail: (metrics.rejection_reasons || [])[0] || 'Gate rejected the candidate' }
        : { label: 'Not run', tone: 'neutral', detail: 'Runs after an adaptation executes' },
    },
    {
      name: 'Promotion',
      state: promotion
        ? { label: 'Promoted', tone: 'success', detail: `Applied ${new Date(promotion.created_at).toLocaleString()}` }
        : exec?.status === 'SUCCEEDED' && metrics.passed_validation
          ? { label: 'Awaiting promotion', tone: 'warning', detail: 'Promote explicitly with a reason', needsAction: true }
          : { label: 'Not applicable', tone: 'neutral', detail: 'Needs a candidate that passed the gate' },
    },
  ];
  return stages;
};

export const LifecycleView: React.FC<{ data: LifecycleData; focusDecisionId?: string }> = ({ data, focusDecisionId }) => {
  const stages = deriveStages(data, focusDecisionId);
  const actionIndex = stages.findIndex((s) => s.state.needsAction);
  return (
    <ol className="amda-lifecycle" aria-label="Model lifecycle">
      {stages.map((s, i) => {
        const card = (
          <div className={`amda-stage${s.state.needsAction ? ' is-action' : ''}`} title={s.state.detail}>
            <span className="amda-stage-index amda-mono">{String(i + 1).padStart(2, '0')}</span>
            <span className="amda-stage-name">{s.name}</span>
            <StatusBadge tone={s.state.tone}>{s.state.label}</StatusBadge>
            <span className="amda-stage-detail">{s.state.detail}</span>
          </div>
        );
        return (
          <li key={s.name}>
            {i === actionIndex ? (
              <ElectricBorder color="#9BC4DD" glowColor="#3B9BD3" intensity={0.4} glow={0.3} flicker={0} chaos={0.25} speed={0.5} interactive={false} borderRadius={12}>
                {card}
              </ElectricBorder>
            ) : card}
          </li>
        );
      })}
    </ol>
  );
};
