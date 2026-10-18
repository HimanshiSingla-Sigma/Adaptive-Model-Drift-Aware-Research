import React, { useState } from 'react';
import { GitBranch, Sliders, ShieldCheck, Play, HelpCircle, CheckCircle } from 'lucide-react';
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

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <GitBranch size={18} color="#3b82f6" /> Authoritative Deterministic Adaptation Engine (Algorithm 1)
          </span>
          <span className="badge badge-purple">Decoupled from LLM</span>
        </div>

        <div className="grid-2">
          {/* Controls */}
          <div>
            <h4 style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', marginBottom: 12 }}>Input Evidence State (E_t)</h4>
            
            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>Policy Variant</label>
              <select
                value={variant}
                onChange={(e) => setVariant(e.target.value)}
                style={{ width: '100%', padding: '8px 12px', background: 'var(--bg-secondary)', color: 'white', border: '1px solid var(--border-color)', borderRadius: 6 }}
              >
                <option value="A0">A0: Full AMDA Adaptation Policy (Default)</option>
                <option value="A1">A1: No Historical Model Reuse (Ablation)</option>
                <option value="A2">A2: Zero Cost Awareness (lambda=0.0)</option>
                <option value="B0">B0: Baseline - No Adaptation (Static Incumbent)</option>
                <option value="B2">B2: Baseline - Naive Drift-Triggered Retraining</option>
              </select>
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>
                Drift Severity S: <strong>{driftSeverity.toFixed(2)}</strong> (θ₁=0.05, θ₂=0.10)
              </label>
              <input
                type="range"
                min="0.00"
                max="0.50"
                step="0.01"
                value={driftSeverity}
                onChange={(e) => setDriftSeverity(parseFloat(e.target.value))}
                style={{ width: '100%' }}
              />
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>
                Performance Degradation Δ: <strong>{degradation.toFixed(2)}</strong> (τ_mod=0.05, τ_sev=0.10)
              </label>
              <input
                type="range"
                min="0.00"
                max="0.50"
                step="0.01"
                value={degradation}
                onChange={(e) => setDegradation(parseFloat(e.target.value))}
                style={{ width: '100%' }}
                disabled={!labelsAvailable}
              />
            </div>

            <div style={{ display: 'flex', gap: 16, marginBottom: 16 }}>
              <label style={{ fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: 6 }}>
                <input
                  type="checkbox"
                  checked={labelsAvailable}
                  onChange={(e) => setLabelsAvailable(e.target.checked)}
                />
                Labels Available in Current Window
              </label>
            </div>

            <div style={{ marginBottom: 16 }}>
              <label style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', display: 'block', marginBottom: 4 }}>Active Estimator Family</label>
              <select
                value={modelType}
                onChange={(e) => setModelType(e.target.value)}
                style={{ width: '100%', padding: '8px 12px', background: 'var(--bg-secondary)', color: 'white', border: '1px solid var(--border-color)', borderRadius: 6 }}
              >
                <option value="RandomForestClassifier">RandomForestClassifier (Tree Ensemble - UPDATE Incompatible)</option>
                <option value="SGDClassifier">SGDClassifier (Linear - partial_fit UPDATE Compatible)</option>
              </select>
            </div>

            <button className="btn-primary" onClick={evaluatePolicy} disabled={loading} style={{ width: '100%', padding: '10px 0' }}>
              Evaluate Deterministic Policy (Algorithm 1)
            </button>
          </div>

          {/* Decision Outcome */}
          <div>
            <h4 style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', marginBottom: 12 }}>Authoritative Decision Output</h4>
            {decision ? (
              <div style={{ background: 'rgba(255, 255, 255, 0.02)', border: '1px solid var(--border-color)', borderRadius: 8, padding: 16 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                  <span className="stat-label">Selected Action</span>
                  <span className={`badge ${decision.selected_action === 'RETRAIN' ? 'badge-rose' : decision.selected_action === 'UPDATE' ? 'badge-amber' : decision.selected_action === 'REUSE' ? 'badge-purple' : 'badge-green'}`} style={{ fontSize: '1rem', padding: '6px 14px' }}>
                    {decision.selected_action}
                  </span>
                </div>

                <div style={{ marginBottom: 12 }}>
                  <span className="stat-label">Mathematical Rationale</span>
                  <p style={{ fontSize: '0.88rem', marginTop: 4 }}>{decision.decision_reason}</p>
                </div>

                <div style={{ marginBottom: 12 }}>
                  <span className="stat-label">Action Utility Scores U(a | E_t)</span>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8, marginTop: 6 }}>
                    {Object.entries(decision.utility_scores).map(([act, score]) => (
                      <div key={act} style={{ background: 'var(--bg-secondary)', padding: 8, borderRadius: 6, textAlign: 'center' }}>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>{act}</div>
                        <div style={{ fontSize: '0.95rem', fontWeight: 700, color: score > -100 ? '#60a5fa' : 'var(--text-muted)' }}>
                          {score > -100 ? score.toFixed(3) : 'Infeasible'}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {Object.keys(decision.rejected_reasons).length > 0 && (
                  <div>
                    <span className="stat-label">Infeasible Action Rejection Reasons</span>
                    <ul style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: 4, paddingLeft: 18 }}>
                      {Object.entries(decision.rejected_reasons).map(([act, r]) => (
                        <li key={act}><strong>{act}:</strong> {r}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-secondary)' }}>
                Click <strong>Evaluate Deterministic Policy</strong> to run Algorithm 1.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
