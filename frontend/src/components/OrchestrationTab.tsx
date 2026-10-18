import React, { useState } from 'react';
import { Cpu, Play, CheckCircle2, XCircle, Clock, FileText, ArrowRight, Zap } from 'lucide-react';
import { api } from '../api/client';
import { WorkflowRunResult } from '../types';

export const OrchestrationTab: React.FC = () => {
  const [windowStart, setWindowStart] = useState(25000);
  const [delayedLabels, setDelayedLabels] = useState(false);
  const [variant, setVariant] = useState('A0');
  const [runResult, setRunResult] = useState<WorkflowRunResult | null>(null);
  const [loading, setLoading] = useState(false);

  const executeWorkflow = async () => {
    setLoading(true);
    try {
      const res = await api.triggerWorkflowRun({
        project_id: 'amda_dashboard_run',
        policy_variant: variant,
        window_start: windowStart,
        window_size: 500,
        delayed_labels: delayedLabels,
      });
      setRunResult(res);
    } catch (err) {
      console.error('Failed to trigger workflow:', err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      {/* Workflow Controls */}
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <Cpu size={18} color="#06b6d4" /> LangGraph 9-Node Agentic Orchestrator & Explainable AI (XAI)
          </span>
          <span className="badge badge-blue">Compiled StateGraph</span>
        </div>

        <div style={{ display: 'flex', gap: 16, alignItems: 'center', marginBottom: 16 }}>
          <div>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>Monitoring Window Regime</label>
            <select
              value={windowStart}
              onChange={(e) => setWindowStart(parseInt(e.target.value))}
              style={{ padding: '8px 12px', background: 'var(--bg-secondary)', color: 'white', border: '1px solid var(--border-color)', borderRadius: 6, fontSize: '0.85rem' }}
            >
              <option value="2000">Window Index 2,000: Stationary Regime (Low Drift)</option>
              <option value="15000">Window Index 15,000: Natural Covariate Shift</option>
              <option value="25000">Window Index 25,000: Severe Price/Transfer Shock (Regime Shift)</option>
            </select>
          </div>

          <div>
            <label style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>Policy Variant</label>
            <select
              value={variant}
              onChange={(e) => setVariant(e.target.value)}
              style={{ padding: '8px 12px', background: 'var(--bg-secondary)', color: 'white', border: '1px solid var(--border-color)', borderRadius: 6, fontSize: '0.85rem' }}
            >
              <option value="A0">A0: Full AMDA Adaptive Policy</option>
              <option value="B0">B0: Static Incumbent (No Adaptation)</option>
              <option value="B2">B2: Baseline Naive Drift Retraining</option>
            </select>
          </div>

          <div style={{ paddingTop: 20 }}>
            <label style={{ fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: 6 }}>
              <input
                type="checkbox"
                checked={delayedLabels}
                onChange={(e) => setDelayedLabels(e.target.checked)}
              />
              Delayed Feedback (Unsupervised Window)
            </label>
          </div>

          <div style={{ paddingTop: 20, marginLeft: 'auto' }}>
            <button className="btn-primary" onClick={executeWorkflow} disabled={loading} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '9px 20px' }}>
              <Play size={16} /> {loading ? 'Running LangGraph...' : 'Trigger LangGraph Workflow'}
            </button>
          </div>
        </div>

        {runResult && (
          <div>
            {/* Quick Status Bar */}
            <div className="grid-4" style={{ marginBottom: 16 }}>
              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
                <div className="stat-label">Execution Status</div>
                <div className="stat-value" style={{ fontSize: '1.2rem', color: runResult.completed ? '#34d399' : '#f43f5e' }}>
                  {runResult.completed ? 'COMPLETED' : 'FAILED'}
                </div>
              </div>

              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
                <div className="stat-label">Authoritative Action</div>
                <div className="stat-value" style={{ fontSize: '1.2rem', color: runResult.selected_action === 'RETRAIN' ? '#f43f5e' : '#34d399' }}>
                  {runResult.selected_action}
                </div>
              </div>

              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
                <div className="stat-label">Candidate Validation</div>
                <div className="stat-value" style={{ fontSize: '1.1rem', color: runResult.candidate_accepted ? '#34d399' : '#fbbf24' }}>
                  {runResult.candidate_accepted ? 'PROMOTED (+gain)' : runResult.candidate_validation ? 'REJECTED (low gain)' : 'N/A (Skipped)'}
                </div>
              </div>

              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
                <div className="stat-label">Evidence Synthesizer</div>
                <div className="stat-value" style={{ fontSize: '1.0rem', color: '#a78bfa' }}>
                  {runResult.explanation?.model_name || 'Rule Engine'}
                </div>
              </div>
            </div>

            {/* Candidate Validation Details */}
            {runResult.candidate_validation && (
              <div style={{ background: 'rgba(59, 130, 246, 0.05)', border: '1px solid rgba(59, 130, 246, 0.2)', padding: 14, borderRadius: 8, marginBottom: 16 }}>
                <h4 style={{ fontSize: '0.88rem', color: '#60a5fa', marginBottom: 6 }}>Holdout Promotion Gate Audit</h4>
                <div style={{ fontSize: '0.84rem' }}>
                  Candidate Macro-F1: <strong>{runResult.candidate_validation.candidate_score.toFixed(4)}</strong> vs
                  Incumbent: <strong>{runResult.candidate_validation.baseline_score.toFixed(4)}</strong> |
                  Holdout Gain: <strong>{runResult.candidate_validation.gain > 0 ? `+${runResult.candidate_validation.gain.toFixed(4)}` : runResult.candidate_validation.gain.toFixed(4)}</strong> (Required ≥ +0.0100)
                </div>
              </div>
            )}

            {/* XAI: SHAP values & Error slices */}
            <div className="grid-2" style={{ marginBottom: 16 }}>
              <div>
                <h4 style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginBottom: 8 }}>
                  TreeSHAP Feature Attributions ({runResult.xai_summary?.shap?.explainer_type || 'TreeExplainer'})
                </h4>
                {runResult.xai_summary?.shap?.top_features_by_shap ? (
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Rank</th>
                        <th>Feature</th>
                        <th>Mean |SHAP Value|</th>
                      </tr>
                    </thead>
                    <tbody>
                      {runResult.xai_summary.shap.top_features_by_shap.slice(0, 5).map((f) => (
                        <tr key={f.feature}>
                          <td>#{f.rank}</td>
                          <td><strong>{f.feature}</strong></td>
                          <td>{f.mean_abs_shap.toFixed(4)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>No SHAP values recorded.</div>
                )}
              </div>

              <div>
                <h4 style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginBottom: 8 }}>
                  Evidence Interpretation & Audit Summary
                </h4>
                <div className="code-block" style={{ maxHeight: 200, fontSize: '0.8rem' }}>
                  {runResult.explanation?.summary_markdown || 'No explanation generated'}
                </div>
              </div>
            </div>

            {/* Execution Trace */}
            <div>
              <h4 style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginBottom: 8 }}>LangGraph Execution Trace (9 Nodes)</h4>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {runResult.audit_trace.map((step, idx) => (
                  <div key={idx} style={{ background: 'var(--bg-secondary)', border: '1px solid var(--border-color)', borderRadius: 6, padding: '6px 12px', fontSize: '0.78rem' }}>
                    <span style={{ color: 'var(--text-muted)' }}>{idx + 1}.</span> <strong>{step.step}</strong>: {step.status || step.action || 'DONE'}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
