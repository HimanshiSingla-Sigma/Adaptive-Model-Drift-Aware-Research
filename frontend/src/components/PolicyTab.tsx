import React, { useState, useEffect } from 'react';
import {
  GitBranch,
  Sliders,
  ShieldCheck,
  Play,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Scale,
  Loader2,
  Check,
  ThumbsUp,
  ThumbsDown,
  Layers,
} from 'lucide-react';
import { api } from '../api/client';
import { PolicyDecisionResult } from '../types';

export const PolicyTab: React.FC = () => {
  const [variant, setVariant] = useState('A0');
  const [driftSeverity, setDriftSeverity] = useState(0.18);
  const [labelsAvailable, setLabelsAvailable] = useState(true);
  const [degradation, setDegradation] = useState(0.12);
  const [modelType, setModelType] = useState('RandomForestClassifier');
  const [decision, setDecision] = useState<PolicyDecisionResult | null>(null);
  const [loading, setLoading] = useState(false);

  const evaluatePolicy = async () => {
    setLoading(true);
    try {
      const res = await api.evaluatePolicy({
        policy_variant: variant,
        drift_severity: driftSeverity,
        labels_available: labelsAvailable,
        performance_degradation: degradation,
        model_type: modelType,
      });
      setDecision(res);
    } catch (err) {
      console.error('Failed to evaluate policy:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    evaluatePolicy();
  }, []);

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="card bg-[#0e1422] border border-white/[0.08] p-6 rounded-2xl flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center font-bold">
            <Scale size={20} />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white tracking-tight">
              Adaptation Policy What-If
            </h1>
            <p className="text-xs text-text-muted mt-0.5">
              Evaluate policy v1.1 on hypothetical evidence. Nothing here is executed; real decisions are approved in AutoML Studio › Continuous Drift.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="badge badge-purple font-mono text-xs">
            Variant: {variant}
          </span>
          <span className="badge badge-green font-mono text-xs">
            Zero LLM Overrides
          </span>
        </div>
      </div>

      {/* Main Content Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Interactive Simulation Sliders (5 cols) */}
        <div className="lg:col-span-5 card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
          <div className="flex items-center justify-between border-b border-white/[0.07] pb-3">
            <span className="text-xs font-bold uppercase tracking-wider text-text-secondary flex items-center gap-2">
              <Sliders size={15} className="text-indigo-400" />
              Hypothetical Evidence Inputs
            </span>
            <span className="text-[11px] font-mono text-text-muted">Interactive</span>
          </div>

          <div>
            <label className="block text-xs font-semibold text-text-secondary mb-1.5">
              Policy Variant
            </label>
            <select
              value={variant}
              onChange={(e) => setVariant(e.target.value)}
              className="w-full bg-[#111728] border border-white/10 text-xs text-white rounded-xl px-3.5 py-2 outline-none focus:border-indigo-500 transition"
            >
              <option value="A0">A0: Full AMDA Adaptation Policy (Default)</option>
              <option value="A1">A1: No Historical Model Reuse (Ablation)</option>
              <option value="A2">A2: Zero Cost Awareness (lambda=0.0)</option>
              <option value="B0">B0: Baseline - No Adaptation (Static Incumbent)</option>
              <option value="B2">B2: Baseline - Naive Retraining</option>
            </select>
          </div>

          {/* Drift Severity Slider */}
          <div className="p-3.5 rounded-xl bg-black/30 border border-white/[0.06] space-y-2">
            <div className="flex justify-between items-center text-xs">
              <span className="text-text-secondary">Drift severity D_t:</span>
              <span className="font-mono font-bold text-indigo-400 text-sm">
                {driftSeverity.toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.00"
              max="0.50"
              step="0.01"
              value={driftSeverity}
              onChange={(e) => setDriftSeverity(parseFloat(e.target.value))}
              className="w-full accent-indigo-500 cursor-pointer"
            />
            <div className="flex justify-between text-[10px] font-mono text-text-muted">
              <span>0.00 (Low)</span>
              <span>θ calibrated per batch size</span>
              <span>0.50</span>
            </div>
          </div>

          {/* Degradation Slider */}
          <div className="p-3.5 rounded-xl bg-black/30 border border-white/[0.06] space-y-2">
            <div className="flex justify-between items-center text-xs">
              <span className="text-text-secondary">Macro-F1 degradation Δ (absolute):</span>
              <span className="font-mono font-bold text-amber-400 text-sm">
                {degradation.toFixed(2)}
              </span>
            </div>
            <input
              type="range"
              min="0.00"
              max="0.50"
              step="0.01"
              value={degradation}
              onChange={(e) => setDegradation(parseFloat(e.target.value))}
              className="w-full accent-amber-500 cursor-pointer"
              disabled={!labelsAvailable}
            />
            <div className="flex justify-between text-[10px] font-mono text-text-muted">
              <span>0.00 (Stable)</span>
              <span>τ moderate 0.05</span>
              <span>τ severe 0.10</span>
              <span>0.50</span>
            </div>
          </div>

          {/* Model Type & Labels */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-text-secondary mb-1">Model Family</label>
              <select
                value={modelType}
                onChange={(e) => setModelType(e.target.value)}
                className="w-full bg-[#111728] border border-white/10 text-xs text-white rounded-xl px-2.5 py-1.5 outline-none focus:border-indigo-500"
              >
                <option value="RandomForestClassifier">Random Forest</option>
                <option value="GradientBoostingClassifier">Gradient Boosting</option>
                <option value="LogisticRegression">Logistic Regression</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-text-secondary mb-1">Labels Available</label>
              <select
                value={labelsAvailable ? 'true' : 'false'}
                onChange={(e) => setLabelsAvailable(e.target.value === 'true')}
                className="w-full bg-[#111728] border border-white/10 text-xs text-white rounded-xl px-2.5 py-1.5 outline-none focus:border-indigo-500"
              >
                <option value="true">Yes (Supervised)</option>
                <option value="false">No (Unlabeled)</option>
              </select>
            </div>
          </div>

          <button
            className="btn btn-primary w-full py-2.5 text-xs font-semibold flex items-center justify-center gap-2"
            onClick={evaluatePolicy}
            disabled={loading}
          >
            {loading ? (
              <>
                <Loader2 size={14} className="animate-spin" />
                <span>Evaluating Algorithm 1...</span>
              </>
            ) : (
              <>
                <Play size={14} fill="currentColor" />
                <span>Evaluate Deterministic Policy</span>
              </>
            )}
          </button>
        </div>

        {/* Right Column: Exact Mockup Adaptation Decision & Approvals (7 cols) */}
        <div className="lg:col-span-7 space-y-5">
          {decision ? (
            <div className="space-y-4">
              {/* Action Banner matching Figma Mockup */}
              <div className="card p-5 rounded-2xl bg-gradient-to-r from-[#1b1528] via-[#141224] to-[#0d1020] border border-rose-500/30 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                <div className="flex items-center gap-3.5">
                  <div className="w-12 h-12 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400 flex items-center justify-center font-bold">
                    <AlertCircle size={24} />
                  </div>
                  <div>
                    <div className="flex items-center gap-2 mb-0.5">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-rose-400">
                        Adaptation Recommendation
                      </span>
                      <span className="badge badge-rose text-[10px] font-mono">
                        {decision.confidence != null
                          ? `Q = ${(decision.confidence * 100).toFixed(1)}%${decision.evidence_snapshot?.confidence_assumed_certain ? ' (Δ assumed exact)' : ''}`
                          : 'Q not applicable'}
                      </span>
                    </div>
                    <div className="text-xl font-bold text-white tracking-tight flex items-center gap-2">
                      <span>Action:</span>
                      <span className="text-rose-400 font-mono">{decision.selected_action}</span>
                    </div>
                  </div>
                </div>

                <span className="text-[11px] text-text-muted self-end sm:self-auto">What-if only · not executable</span>
              </div>

              {/* Engine output: reason codes, evidence label and utilities */}
              <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-3">
                <span className="text-xs font-bold uppercase tracking-wider text-text-secondary flex items-center gap-2">
                  <ShieldCheck size={15} className="text-emerald-400" />
                  Reason Codes & Utilities
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {(decision.reason_codes || []).map((rc) => (
                    <span key={rc} className="badge badge-purple text-[10px] font-mono">{rc}</span>
                  ))}
                  {decision.evidence_label && (
                    <span className="badge badge-secondary text-[10px] font-mono">R_t = {decision.evidence_label}</span>
                  )}
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                  {Object.entries(decision.utility_scores || {}).map(([act, u]) => (
                    <div key={act} className="p-2.5 rounded-xl bg-black/30 border border-white/[0.05]">
                      <div className="font-mono text-text-muted text-[10px]">U({act})</div>
                      <div className="font-mono text-white">{Number(u).toFixed(4)}</div>
                    </div>
                  ))}
                </div>
                {decision.not_modelled && decision.not_modelled.length > 0 && (
                  <div className="text-[11px] text-text-muted">Not modelled: {decision.not_modelled.join(', ')}</div>
                )}
              </div>

              {/* Decision Reason & Evidence */}
              <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-2">
                <span className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                  Mathematical Decision Reason
                </span>
                <p className="text-xs text-text-secondary leading-relaxed p-3.5 rounded-xl bg-black/40 border border-white/[0.05] font-mono">
                  {decision.decision_reason}
                </p>
              </div>

              {/* Rejected Alternatives */}
              <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-3">
                <span className="text-xs font-bold uppercase tracking-wider text-text-secondary">
                  Other Actions and Why They Were Not Selected
                </span>

                <div className="space-y-2 text-xs">
                  {Object.entries(decision.rejected_reasons).map(([act, reason]) => (
                    <div key={act} className="p-3 rounded-xl bg-black/30 border border-white/[0.05] flex flex-wrap items-start justify-between gap-3">
                      <span className="font-mono font-bold text-text-muted uppercase w-16 shrink-0">{act}:</span>
                      <span className="text-text-muted text-[11px] leading-relaxed flex-1 min-w-0 break-words">{reason}</span>
                      <span className="badge badge-secondary text-[9px] font-mono shrink-0">
                        {decision.feasible_actions.includes(act) ? 'Lower utility' : 'Infeasible'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="card p-12 rounded-2xl bg-[#0d1220] border border-white/[0.07] text-center text-text-muted text-xs">
              Click <strong>Evaluate Deterministic Policy</strong> to see the engine's decision.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
