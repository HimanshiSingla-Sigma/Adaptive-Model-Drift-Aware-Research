/**
 * Decision Center: the adaptation decisions recorded for the active project, exactly as the deterministic
 * policy engine stored them, with the existing approve / reject / run / promote actions.
 * The frontend never computes or overrides an action; every action button calls the existing API,
 * and the view re-reads from the server afterwards instead of assuming success.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import { LifecycleView, useLifecycleData } from './LifecycleView';
import {
  ConfirmDialog, EmptyState, ErrorState, LoadingState, Panel, StatusBadge, Value, actionTone, executionTone,
} from './shared/States';

const fmtTime = (t?: string) => (t ? new Date(t).toLocaleString() : undefined);
const num = (v: unknown, digits = 4) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : undefined);

const Chips: React.FC<{ items?: string[] }> = ({ items }) =>
  items && items.length ? (
    <span className="amda-chips">{items.map((x) => <StatusBadge key={x} tone="info">{x}</StatusBadge>)}</span>
  ) : <span className="amda-na">Not available</span>;

export const DecisionCenter: React.FC<{ projectId?: string }> = ({ projectId }) => {
  const { data, error, loading, reload } = useLifecycleData(projectId);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [plan, setPlan] = useState<any>(null);
  const [run, setRun] = useState<any>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [explanation, setExplanation] = useState<string | null>(null);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [promoteReason, setPromoteReason] = useState('');
  const [needsPolicyApproval, setNeedsPolicyApproval] = useState(false);

  const decisions = data?.decisions || [];
  const decision = decisions.find((d) => String(d.id) === selectedId) || decisions[0];
  const decisionId = decision ? String(decision.id) : undefined;

  // Plan (feasibility, fingerprint, latest attempt) and the linked monitoring run, both from the server
  const loadDetail = useCallback(async () => {
    if (!decision) return;
    setDetailError(null);
    try {
      const [p, r] = await Promise.all([
        api.getExecutionPlan(String(decision.id)),
        decision.monitoring_run_id ? api.getMonitoringRun(String(decision.monitoring_run_id)).catch(() => null) : Promise.resolve(null),
      ]);
      setPlan(p);
      setRun(r);
    } catch (err: any) {
      setDetailError(err?.message || 'Failed to load the execution plan.');
    }
  }, [decision]);

  useEffect(() => { setPlan(null); setRun(null); setExplanation(null); setActionError(null); setNeedsPolicyApproval(false); loadDetail(); }, [decisionId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSelectedId(null); }, [projectId]);

  const refreshAll = async () => { await reload(); await loadDetail(); };

  // A started run moves APPROVED -> QUEUED -> RUNNING -> SUCCEEDED/FAILED on the server. Re-read every 3 s while
  // an attempt is queued or running, and for 20 s after "Run" (the status may still read APPROVED right then).
  const [watchUntil, setWatchUntil] = useState(0);
  const inFlight = (data?.executions || []).some((e) => e.status === 'QUEUED' || e.status === 'RUNNING');
  useEffect(() => {
    if (!inFlight && Date.now() > watchUntil) return;
    const timer = window.setTimeout(() => { refreshAll(); }, 3000);
    return () => window.clearTimeout(timer);
  }, [data, inFlight, watchUntil]); // eslint-disable-line react-hooks/exhaustive-deps

  // Every action: call the existing endpoint, then re-read; errors are shown verbatim
  const act = async (name: string, fn: () => Promise<unknown>) => {
    setBusy(name);
    setActionError(null);
    try {
      await fn();
    } catch (err: any) {
      setActionError(`${name} failed: ${err?.message || 'unknown error'}`);
    } finally {
      await refreshAll();
      setBusy(null);
    }
  };

  if (!projectId) return <EmptyState title="No project selected" description="Sign in and select a project to see its decisions." />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data) return <LoadingState label="Loading decisions…" />;

  const snap = decision?.evidence_snapshot || {};
  const attempts = decision ? data.executions.filter((e) => String(e.decision_id) === decisionId) : [];
  const latest = attempts[0];
  const metrics = latest?.execution_metrics || {};
  // Candidates validated before the gate version was recorded used multi_metric_v1
  const gateVersion: string = metrics.evaluation_policy_version || 'multi_metric_v1';
  const promoted = latest?.candidate_model_version_id
    ? data.promotions.find((p) => String(p.candidate_model_version_id) === String(latest.candidate_model_version_id) && p.status === 'APPLIED')
    : undefined;
  const status: string | undefined = plan?.job_status;
  const isSkip = decision?.selected_action === 'SKIP';
  const canApprove = !isSkip && plan && (!latest || ['FAILED', 'CANCELLED'].includes(latest.status));
  const canReject = !isSkip && plan && !latest;
  const canRun = latest?.status === 'APPROVED';
  const canPromote = latest?.status === 'SUCCEEDED' && metrics.passed_validation === true && !promoted;
  const cfg = run?.calculation_config || {};
  const drift = run?.drift_summary || {};
  const utilities: Record<string, number> = snap.utility_scores || decision?.utility_scores || {};
  const confByAction: Record<string, number> = snap.confidence_by_action || {};
  const lowerBounds: Record<string, number> = snap.benefit_lower_bounds || {};
  const recovery: Record<string, number> = snap.recovery_fractions || {};
  const rejected: Record<string, string> = snap.rejected_reasons || {};
  const actions = Object.keys({ ...utilities, ...lowerBounds, ...rejected });

  const promote = () => act('Promotion', async () => {
    const approved = await api.getApprovedEvaluationPolicies(projectId);
    if (!approved.includes(gateVersion)) {
      setNeedsPolicyApproval(true);
      throw new Error(`the evaluation policy "${gateVersion}" must be approved for this project (owner/admin) before promotion.`);
    }
    await api.promoteCandidate({
      project_id: projectId,
      candidate_model_version_id: latest.candidate_model_version_id,
      expected_current_champion_version_id: latest.source_champion_version_id,
      expected_evidence_fingerprint: latest.evidence_fingerprint,
      promotion_reason: promoteReason.trim(),
    });
    setPromoteReason('');
  });

  return (
    <div className="amda-page">
      <div className="amda-toolbar">
        <p className="amda-muted amda-small">
          Decisions are made by the deterministic policy engine and stored with their evidence. Approving authorises the
          recorded action; promotion is a separate step.
        </p>
        <button type="button" className="amda-button" onClick={refreshAll} disabled={loading}>
          <RefreshCw size={13} className={loading ? 'amda-spin' : ''} aria-hidden="true" /> Refresh
        </button>
      </div>

      {decisions.length === 0 ? (
        <EmptyState title="No adaptation decisions yet" description="Run a drift evaluation on a labelled batch (AutoML Studio › Continuous Drift) to produce one." />
      ) : (
        <div className="amda-decision-layout">
          <Panel title="Decisions" className="amda-decision-list">
            <ul role="listbox" aria-label="Adaptation decisions">
              {decisions.map((d) => {
                const ex = data.executions.find((e) => String(e.decision_id) === String(d.id));
                const sel = String(d.id) === decisionId;
                return (
                  <li key={d.id}>
                    <button type="button" role="option" aria-selected={sel} className={`amda-decision-item${sel ? ' is-active' : ''}`} onClick={() => setSelectedId(String(d.id))}>
                      <StatusBadge tone={actionTone(d.selected_action)}>{d.selected_action}</StatusBadge>
                      <span className="amda-small amda-muted">{fmtTime(d.created_at)}</span>
                      <span className="amda-small">
                        {d.selected_action === 'SKIP' ? 'Nothing to approve' : ex ? ex.status : 'Awaiting approval'}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </Panel>

          {decision && (
            <div className="amda-stack">
              <Panel
                title={<>Decision <StatusBadge tone={actionTone(decision.selected_action)}>{decision.selected_action}</StatusBadge></>}
                actions={status && <StatusBadge tone={executionTone(status)} title="Latest execution status from the server">{status}</StatusBadge>}
              >
                <dl className="amda-kv">
                  <dt>Decided</dt><dd><Value value={fmtTime(decision.created_at)} /></dd>
                  <dt>Policy engine</dt><dd className="amda-mono"><Value value={snap.policy_engine_version} /></dd>
                  <dt>Evidence fingerprint</dt><dd className="amda-mono"><Value value={decision.evidence_fingerprint ? `${String(decision.evidence_fingerprint).slice(0, 16)}…` : undefined} /></dd>
                  <dt>Monitoring run</dt><dd className="amda-mono"><Value value={decision.monitoring_run_id} /></dd>
                </dl>
              </Panel>

              <Panel title="Lifecycle">
                <LifecycleView data={data} focusDecisionId={decisionId} />
              </Panel>

              {detailError && <ErrorState message={detailError} onRetry={loadDetail} />}

              <div className="amda-grid amda-grid--2">
                <Panel title="Measurements">
                  <dl className="amda-kv">
                    <dt>Severity</dt><dd><Value value={snap.overall_severity_category ?? drift.severity_category} /></dd>
                    <dt>D_t (distribution)</dt><dd className="amda-mono"><Value value={num(drift.distribution_severity)} /></dd>
                    <dt>Labels available</dt><dd><Value value={typeof snap.labels_available === 'boolean' ? (snap.labels_available ? 'Yes' : 'No') : undefined} /></dd>
                    <dt>Labelled rows</dt><dd className="amda-mono"><Value value={snap.labelled_count} /></dd>
                    <dt>Labelled classes</dt><dd className="amda-mono"><Value value={snap.labelled_class_count} /></dd>
                    <dt>Macro-F1 degradation</dt><dd className="amda-mono"><Value value={num(snap.macro_f1_degradation)} /></dd>
                    <dt>Retrain budget</dt><dd><Value value={typeof snap.decision_state?.retrain_budget_available === 'boolean' ? (snap.decision_state.retrain_budget_available ? 'Available' : 'Exhausted') : undefined} /></dd>
                    <dt>Batch source</dt><dd><Value value={snap.batch_source_status ?? cfg.batch_source} /></dd>
                  </dl>
                </Panel>
                <Panel title="Thresholds used">
                  <dl className="amda-kv">
                    <dt>θ₁ (moderate)</dt><dd className="amda-mono"><Value value={num(cfg.theta_1)} /></dd>
                    <dt>θ₂ (high)</dt><dd className="amda-mono"><Value value={num(cfg.theta_2)} /></dd>
                    <dt>Threshold method</dt><dd><Value value={cfg.threshold_method} /></dd>
                    <dt>Weights α/β/γ</dt><dd className="amda-mono"><Value value={cfg.alpha_ks !== undefined ? `${cfg.alpha_ks} / ${cfg.beta_w1} / ${cfg.gamma_js}` : undefined} /></dd>
                    <dt>Min. retrain samples</dt><dd className="amda-mono"><Value value={snap.min_retrain_samples} /></dd>
                    <dt>Acceptance gate</dt><dd><Value value={plan?.acceptance_policy?.description} /></dd>
                  </dl>
                </Panel>
              </div>

              <Panel title="Policy engine output">
                <dl className="amda-kv">
                  <dt>Reason codes</dt><dd><Chips items={snap.reason_codes} /></dd>
                  <dt>Evidence label</dt><dd><Value value={snap.evidence_label} /></dd>
                  <dt>Confidence</dt><dd className="amda-mono"><Value value={num(snap.confidence, 3)} />{snap.confidence_level ? ` (${snap.confidence_level})` : ''}</dd>
                  <dt>Not modelled</dt><dd><Chips items={snap.not_modelled} /></dd>
                </dl>
                {actions.length > 0 && (
                  <div className="amda-table-scroll">
                    <table className="amda-table">
                      <thead><tr><th>Action</th><th>Utility</th><th>Benefit lower bound</th><th title="Share of the predicted benefit that earlier runs of this action achieved on the next batch (1 = no history yet)">Past recovery</th><th>Confidence</th><th>Rejected because</th></tr></thead>
                      <tbody>
                        {actions.map((a) => (
                          <tr key={a} className={a === decision.selected_action ? 'is-selected' : undefined}>
                            <td className="amda-mono">{a}{a === decision.selected_action ? ' (selected)' : ''}</td>
                            <td className="amda-mono"><Value value={num(utilities[a])} /></td>
                            <td className="amda-mono"><Value value={num(lowerBounds[a])} /></td>
                            <td className="amda-mono"><Value value={num(recovery[a], 2)} /></td>
                            <td className="amda-mono"><Value value={num(confByAction[a], 3)} /></td>
                            <td>{rejected[a] || '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>

              <Panel
                title="Rationale"
                actions={
                  <button type="button" className="amda-button" disabled={busy === 'explain'} onClick={async () => {
                    setBusy('explain');
                    try { setExplanation((await api.explainAdaptationDecision(decisionId!)).explanation); }
                    catch (err: any) { setExplanation(`Explanation failed: ${err?.message}`); }
                    finally { setBusy(null); }
                  }}>
                    <Sparkles size={13} aria-hidden="true" /> {busy === 'explain' ? 'Explaining…' : 'Explain'}
                  </button>
                }
              >
                <p className="amda-rationale"><Value value={decision.decision_reason} /></p>
                {explanation && (
                  <div className="amda-explanation">
                    <div className="amda-small amda-muted">LLM explanation of the stored decision. It is not binding and cannot change the action.</div>
                    <p>{explanation}</p>
                  </div>
                )}
              </Panel>

              <Panel title="Actions">
                {plan?.feasibility_notes?.length > 0 && (
                  <ul className="amda-notes">{plan.feasibility_notes.map((n: string) => <li key={n}>{n}</li>)}</ul>
                )}
                {actionError && (
                  <div className="amda-state amda-state--error" role="alert"><div className="amda-state-desc">{actionError}</div></div>
                )}
                {isSkip && <p className="amda-muted amda-small">SKIP keeps the current champion. Nothing to approve.</p>}
                {(latest?.status === 'QUEUED' || latest?.status === 'RUNNING') && (
                  <p className="amda-small" role="status"><StatusBadge tone="info">{latest.status}</StatusBadge> The server is running this attempt; this view refreshes until it finishes.</p>
                )}
                {!plan && !isSkip && !detailError && <LoadingState label="Loading execution plan…" rows={1} />}
                <div className="amda-action-row">
                  {canApprove && (
                    <button type="button" className="amda-button amda-button--primary" disabled={!!busy}
                      onClick={() => act('Approval', () => api.approveRecommendation(decisionId!, { expected_fingerprint: plan.evidence_fingerprint }))}>
                      {busy === 'Approval' ? 'Approving…' : latest ? 'Approve a new attempt' : 'Approve'}
                    </button>
                  )}
                  {canReject && (
                    <button type="button" className="amda-button amda-button--danger" disabled={!!busy} onClick={() => setRejectOpen(true)}>Reject</button>
                  )}
                  {canRun && (
                    <button type="button" className="amda-button amda-button--primary" disabled={!!busy}
                      onClick={() => { setWatchUntil(Date.now() + 20000); act('Execution', () => api.startExecutionJob(String(latest.id))); }}>
                      {busy === 'Execution' ? 'Running…' : `Run ${decision.selected_action}`}
                    </button>
                  )}
                </div>
                {canPromote && (
                  <div className="amda-promote">
                    <label className="amda-small" htmlFor="amda-promote-reason">Promotion reason (stored in the audit trail)</label>
                    <input id="amda-promote-reason" className="amda-search" value={promoteReason} onChange={(e) => setPromoteReason(e.target.value)} placeholder="Why this candidate should become champion" />
                    <div className="amda-action-row">
                      <button type="button" className="amda-button amda-button--primary" disabled={!!busy || !promoteReason.trim()} onClick={promote}>
                        {busy === 'Promotion' ? 'Promoting…' : 'Promote candidate'}
                      </button>
                      {needsPolicyApproval && (
                        <button type="button" className="amda-button" disabled={!!busy}
                          onClick={() => act('Policy approval', async () => { await api.approveEvaluationPolicy(projectId, gateVersion); setNeedsPolicyApproval(false); })}>
                          Approve evaluation policy {gateVersion}
                        </button>
                      )}
                    </div>
                  </div>
                )}
                {promoted && <p className="amda-small"><StatusBadge tone="success">PROMOTED</StatusBadge> Candidate became champion {fmtTime(promoted.created_at)}.</p>}
              </Panel>

              <Panel title={`Execution attempts (${attempts.length})`}>
                {attempts.length === 0 ? (
                  <p className="amda-muted amda-small">No execution attempts for this decision.</p>
                ) : (
                  <div className="amda-table-scroll">
                    <table className="amda-table">
                      <thead><tr><th>Started</th><th>Status</th><th>Candidate gate</th><th>Macro-F1 gain</th><th>Notes</th></tr></thead>
                      <tbody>
                        {attempts.map((e) => {
                          const m = e.execution_metrics || {};
                          return (
                            <tr key={e.id}>
                              <td className="amda-mono">{fmtTime(e.created_at)}</td>
                              <td><StatusBadge tone={executionTone(e.status)}>{e.status}</StatusBadge></td>
                              <td>{typeof m.passed_validation === 'boolean' ? (m.passed_validation ? 'Passed' : 'Rejected') : '—'}</td>
                              <td className="amda-mono"><Value value={num(m.gain)} /></td>
                              <td>{e.rejection_reason || e.error_details || (m.rejection_reasons || [])[0] || '—'}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>
            </div>
          )}
        </div>
      )}

      <ConfirmDialog
        open={rejectOpen}
        title="Reject this decision?"
        danger
        confirmLabel="Reject"
        busy={busy === 'Rejection'}
        body={
          <>
            <p className="amda-small">The decision stays recorded; no adaptation runs. A reason is required for the audit trail.</p>
            <label className="amda-small" htmlFor="amda-reject-reason">Reason</label>
            <input id="amda-reject-reason" className="amda-search" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} />
          </>
        }
        onCancel={() => setRejectOpen(false)}
        onConfirm={() => {
          if (!rejectReason.trim()) { setActionError('Rejection failed: a reason is required.'); setRejectOpen(false); return; }
          act('Rejection', () => api.rejectRecommendation(decisionId!, { rejection_reason: rejectReason.trim(), expected_fingerprint: plan?.evidence_fingerprint }))
            .then(() => { setRejectOpen(false); setRejectReason(''); });
        }}
      />
    </div>
  );
};
