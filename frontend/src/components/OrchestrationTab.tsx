import React, { useState } from 'react';
import { Cpu, Play, CheckCircle2, XCircle, Clock, FileText, ArrowRight, Zap, Loader2, GitBranch, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { SimpleMarkdown } from './SimpleMarkdown';
import { WorkflowRunResult } from '../types';

interface OrchestrationTabProps {
  projectId?: string;
}

export const OrchestrationTab: React.FC<OrchestrationTabProps> = ({ projectId }) => {
  const [windowStart, setWindowStart] = useState(25000);
  const [delayedLabels, setDelayedLabels] = useState(false);
  const [variant, setVariant] = useState('A0');
  const [runResult, setRunResult] = useState<WorkflowRunResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const executeWorkflow = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.triggerWorkflowRun({
        project_id: projectId || 'default_project',
        policy_variant: variant,
        window_start: windowStart,
        window_size: 500,
        delayed_labels: delayedLabels,
      });
      setRunResult(res);
    } catch (err: any) {
      setRunResult(null);
      setError(`Workflow run failed: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Workflow Controls */}
      <div className="card bg-[#0e1422] border border-[rgba(255,255,255,0.08)] p-6 rounded-2xl shadow-xl">
        <div className="card-header pb-3 mb-5 border-b border-white/[0.08] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center font-bold">
              <Cpu size={20} />
            </div>
            <div>
              <span className="card-title text-base font-bold text-white">
                LangGraph Orchestrator & Explainable AI (XAI)
              </span>
              <p className="text-xs text-text-muted mt-0.5">
                Cyclic StateGraph orchestration with TreeSHAP and LLM evidence interpretation
              </p>
            </div>
          </div>
          <span className="badge badge-indigo font-mono text-xs">Compiled StateGraph</span>
        </div>

        <div className="flex flex-col lg:flex-row gap-4 items-start lg:items-end justify-between mb-6 pb-6 border-b border-white/[0.06]">
          <div className="flex flex-col sm:flex-row gap-4 items-start sm:items-center flex-wrap flex-1">
            <div>
              <label className="block text-xs font-semibold text-text-secondary mb-1">
                Monitoring Window Regime
              </label>
              <select
                value={windowStart}
                onChange={(e) => setWindowStart(parseInt(e.target.value))}
                className="bg-[#080c14] border border-white/10 text-xs text-text rounded-xl px-3.5 py-2.5 outline-none focus:border-indigo-500"
              >
                <option value="2000">ELEC2 rows 2,000–2,499</option>
                <option value="15000">ELEC2 rows 15,000–15,499</option>
                <option value="25000">ELEC2 rows 25,000–25,499</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-text-secondary mb-1">
                Policy Variant
              </label>
              <select
                value={variant}
                onChange={(e) => setVariant(e.target.value)}
                className="bg-[#080c14] border border-white/10 text-xs text-text rounded-xl px-3.5 py-2.5 outline-none focus:border-indigo-500"
              >
                <option value="A0">A0: Full AMDA Adaptive Policy</option>
                <option value="B0">B0: Static Incumbent (No Adaptation)</option>
                <option value="B2">B2: Baseline Naive Retraining</option>
              </select>
            </div>

            <div className="pt-5">
              <label className="text-xs text-text flex items-center gap-2 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={delayedLabels}
                  onChange={(e) => setDelayedLabels(e.target.checked)}
                />
                Delayed Feedback (Unsupervised)
              </label>
            </div>
          </div>

          <button
            className="btn btn-primary text-xs py-2.5 px-5 flex-shrink-0"
            onClick={executeWorkflow}
            disabled={loading}
          >
            {loading ? (
              <>
                <Loader2 size={15} className="animate-spin" />
                <span>Running StateGraph...</span>
              </>
            ) : (
              <>
                <Play size={14} fill="currentColor" />
                <span>Trigger LangGraph Run</span>
              </>
            )}
          </button>
        </div>

        {runResult ? (
          <div className="space-y-6">
            {/* Quick Status Bar */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="stat-card">
                <div className="stat-label">Execution Status</div>
                <div className={`stat-value text-lg ${runResult.completed ? 'text-emerald-400' : 'text-rose-400'}`}>
                  {runResult.completed ? 'COMPLETED' : 'FAILED'}
                </div>
              </div>

              <div className="stat-card">
                <div className="stat-label">Authoritative Action</div>
                <div className={`stat-value text-lg font-mono ${runResult.selected_action === 'RETRAIN' ? 'text-rose-400' : 'text-emerald-400'}`}>
                  {runResult.selected_action}
                </div>
              </div>

              <div className="stat-card">
                <div className="stat-label">Candidate Validation</div>
                <div className={`stat-value text-base font-mono ${runResult.candidate_accepted ? 'text-emerald-400' : 'text-amber-300'}`}>
                  {runResult.candidate_accepted ? 'PROMOTED' : runResult.candidate_validation ? 'REJECTED' : 'SKIPPED'}
                </div>
              </div>

              <div className="stat-card">
                <div className="stat-label">Evidence Synthesizer</div>
                <div className="stat-value text-indigo-300 text-base truncate">
                  {runResult.explanation?.model_name || 'Rule Engine'}
                </div>
              </div>
            </div>

            {/* Candidate Validation Details */}
            {runResult.candidate_validation && (
              <div className="p-4 rounded-xl bg-indigo-500/10 border border-indigo-500/20 text-xs space-y-1 text-indigo-200">
                <div className="font-bold flex items-center gap-1.5 text-indigo-300">
                  <ShieldCheck size={14} />
                  Holdout Promotion Gate Audit
                </div>
                <div className="font-mono text-[11px] text-text-secondary">
                  Candidate Macro-F1: <strong className="text-white font-bold">{runResult.candidate_validation.candidate_score.toFixed(4)}</strong> vs
                  Incumbent: <strong className="text-white font-bold">{runResult.candidate_validation.baseline_score.toFixed(4)}</strong> |
                  Holdout Gain: <strong className={runResult.candidate_validation.gain > 0 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                    {runResult.candidate_validation.gain > 0 ? `+${runResult.candidate_validation.gain.toFixed(4)}` : runResult.candidate_validation.gain.toFixed(4)}
                  </strong> (Validation threshold: $\ge +0.0100$)
                </div>
              </div>
            )}

            {/* XAI: SHAP values & Error slices */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div>
                <h4 className="text-xs font-bold text-text-secondary uppercase tracking-wider mb-2.5">
                  TreeSHAP Feature Attributions ({runResult.xai_summary?.shap?.explainer_type || 'TreeExplainer'})
                </h4>
                {runResult.xai_summary?.shap?.top_features_by_shap ? (
                  <div className="amda-table-container">
                    <table className="amda-table text-xs w-full">
                      <thead>
                        <tr>
                          <th className="py-2 px-3 text-left">Rank</th>
                          <th className="py-2 px-3 text-left">Feature Name</th>
                          <th className="py-2 px-3 text-right">Mean |SHAP Value|</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.04]">
                        {runResult.xai_summary.shap.top_features_by_shap.slice(0, 5).map((f) => (
                          <tr key={f.feature} className="hover:bg-white/[0.02]">
                            <td className="py-2.5 px-3 font-mono text-text-muted">#{f.rank}</td>
                            <td className="py-2.5 px-3 font-semibold text-text font-mono">{f.feature}</td>
                            <td className="py-2.5 px-3 text-right font-mono text-indigo-300 font-bold">
                              {f.mean_abs_shap.toFixed(4)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="p-4 rounded-xl border border-white/10 text-text-muted text-xs">
                    No SHAP values recorded for this run.
                  </div>
                )}
              </div>

              <div>
                <h4 className="text-xs font-bold text-text-secondary uppercase tracking-wider mb-2.5">
                  Evidence Interpretation & Audit Summary
                </h4>
                <div className="code-block max-h-56 overflow-y-auto text-[11px] leading-relaxed">
                  <SimpleMarkdown text={runResult.explanation?.summary_markdown || 'No explanation generated'} />
                </div>
              </div>
            </div>

            {/* Execution Trace */}
            <div>
              <h4 className="text-xs font-bold text-text-secondary uppercase tracking-wider mb-2.5">
                LangGraph Execution Trace ({runResult.audit_trace?.length ?? 0} of 9 nodes ran)
              </h4>
              <div className="flex flex-wrap gap-2">
                {runResult.audit_trace.map((step, idx) => (
                  <div
                    key={idx}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-black/40 border border-white/10 text-xs"
                  >
                    <span className="font-mono text-indigo-400 font-bold">{idx + 1}.</span>
                    <strong className="text-text">{step.step}</strong>:
                    <span className="text-emerald-400 font-mono text-[11px]">{step.status || step.action || 'DONE'}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : error ? (
          <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">{error}</div>
        ) : (
          <div className="py-12 px-4 text-center rounded-xl border border-dashed border-white/10 bg-white/[0.01]">
            <Cpu size={32} className="mx-auto mb-2 text-indigo-400 opacity-60" />
            <div className="text-sm font-semibold text-text mb-1">StateGraph Orchestrator Standby</div>
            <p className="text-xs text-text-muted max-w-md mx-auto">
              Select a monitoring window index and policy variant above, then click <strong>Trigger LangGraph Run</strong> to run the 9-node graph (the two adaptation nodes run only when the policy selects an action).
            </p>
          </div>
        )}
      </div>
    </div>
  );
};
