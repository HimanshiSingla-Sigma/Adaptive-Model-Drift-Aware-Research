import React, { useState } from 'react';
import { ShieldCheck, TrendingDown, AlertTriangle, Activity, Play } from 'lucide-react';
import { api } from '../api/client';
import { DriftReport } from '../types';

export const MonitoringTab: React.FC = () => {
  const [driftReport, setDriftReport] = useState<DriftReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [scenario, setScenario] = useState<'stationary' | 'shifted'>('stationary');

  const runDriftCalculation = async () => {
    setLoading(true);
    try {
      // Simulate reference vs current distributions
      const ref = Array.from({ length: 100 }, () => [
        Math.random() * 2,
        Math.random() * 5 + 10,
        Math.random() * 0.5,
      ]);

      const cur = Array.from({ length: 100 }, () => [
        scenario === 'stationary' ? Math.random() * 2 : Math.random() * 2 + 1.8, // Shifted
        scenario === 'stationary' ? Math.random() * 5 + 10 : Math.random() * 5 + 18,
        scenario === 'stationary' ? Math.random() * 0.5 : Math.random() * 0.5 + 0.6,
      ]);

      const report = await api.calculateDrift({
        reference_data: ref,
        current_data: cur,
        feature_names: ['nswprice', 'nswdemand', 'transfer'],
      });
      setDriftReport(report);
    } catch (err) {
      console.error('Failed to calculate drift:', err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      {/* Control Card */}
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <ShieldCheck size={18} color="#3b82f6" /> Continuous Multidimensional Mathematical Monitoring Engine
          </span>
          <div style={{ display: 'flex', gap: 10 }}>
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value as any)}
              style={{
                backgroundColor: 'var(--bg-secondary)',
                color: 'var(--text-primary)',
                border: '1px solid var(--border-color)',
                borderRadius: 6,
                padding: '6px 12px',
                fontSize: '0.85rem',
              }}
            >
              <option value="stationary">Scenario: Stationary Reference Window (Low Drift)</option>
              <option value="shifted">Scenario: Shifted Current Window (Covariate Drift Shock)</option>
            </select>
            <button className="btn-primary" onClick={runDriftCalculation} disabled={loading} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.85rem' }}>
              <Play size={14} /> Calculate Multidimensional Drift
            </button>
          </div>
        </div>

        {/* Severity Banner */}
        {driftReport ? (
          <div>
            <div className="grid-3" style={{ marginBottom: 16 }}>
              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
                <div className="stat-label">Aggregate Drift Severity (S)</div>
                <div className="stat-value" style={{ color: driftReport.aggregate_severity >= 0.10 ? '#f43f5e' : '#34d399' }}>
                  {driftReport.aggregate_severity.toFixed(4)}
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 4 }}>
                  Formula: 0.4·KS + 0.3·W₁ + 0.3·JS
                </div>
              </div>

              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
                <div className="stat-label">Severity Category</div>
                <div style={{ marginTop: 8 }}>
                  <span className={`badge ${driftReport.severity_category === 'high' ? 'badge-rose' : driftReport.severity_category === 'moderate' ? 'badge-amber' : 'badge-green'}`} style={{ fontSize: '0.9rem', padding: '6px 14px' }}>
                    {driftReport.severity_category.toUpperCase()}
                  </span>
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 8 }}>
                  Thresholds: θ₁=0.05, θ₂=0.10
                </div>
              </div>

              <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
                <div className="stat-label">Top Drifting Feature</div>
                <div className="stat-value" style={{ fontSize: '1.2rem', color: '#60a5fa' }}>
                  {driftReport.top_drifting_features[0]?.feature || 'None'}
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 4 }}>
                  Feature S: {driftReport.top_drifting_features[0]?.severity.toFixed(4)}
                </div>
              </div>
            </div>

            {/* Feature Metrics Table */}
            <h4 style={{ fontSize: '0.92rem', color: 'var(--text-secondary)', marginBottom: 10 }}>Feature-Level Mathematical Drift Metrics</h4>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Feature</th>
                  <th>KS Statistic (d_KS)</th>
                  <th>KS p-value</th>
                  <th>Wasserstein-1 (d_W)</th>
                  <th>Jensen-Shannon (d_JS)</th>
                  <th>PSI</th>
                  <th>Drift Alarm</th>
                </tr>
              </thead>
              <tbody>
                {Object.values(driftReport.feature_metrics).map((m) => (
                  <tr key={m.feature_name}>
                    <td><strong>{m.feature_name}</strong></td>
                    <td>{m.ks_statistic.toFixed(4)}</td>
                    <td style={{ color: m.ks_p_value < 0.05 ? '#f43f5e' : 'inherit' }}>
                      {m.ks_p_value.toExponential(3)}
                    </td>
                    <td>{m.wasserstein_distance.toFixed(4)}</td>
                    <td>{m.jensen_shannon_divergence.toFixed(4)}</td>
                    <td>{m.population_stability_index.toFixed(4)}</td>
                    <td>
                      {m.is_ks_drift || m.is_psi_drift ? (
                        <span className="badge badge-rose">DRIFT DETECTED</span>
                      ) : (
                        <span className="badge badge-green">STABLE</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-secondary)' }}>
            Select a regime and click <strong>Calculate Multidimensional Drift</strong> to evaluate KS, Wasserstein, JS, and PSI metrics.
          </div>
        )}
      </div>
    </div>
  );
};
