import React, { useState, useEffect } from 'react';
import { Award, CheckCircle2, Sliders, BarChart, ShieldAlert, Box, GitBranch, RefreshCw, Loader2, History } from 'lucide-react';
import { ChampionModel, MLflowModelVersion } from '../types';
import { api } from '../api/client';

interface ModelsTabProps {
  champion: ChampionModel | null;
}

export const ModelsTab: React.FC<ModelsTabProps> = ({ champion }) => {
  const [modelHistory, setModelHistory] = useState<MLflowModelVersion[]>([]);
  const [loading, setLoading] = useState<boolean>(true);

  const loadHistory = async () => {
    setLoading(true);
    try {
      const data = await api.getModelHistory();
      setModelHistory(data || []);
    } catch (err) {
      console.error('Failed to load MLflow model history:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, []);

  return (
    <div className="space-y-6">
      {/* Incumbent Champion Card */}
      <div className="card" style={{ borderLeft: '4px solid #10b981' }}>
        <div className="card-header">
          <span className="card-title">
            <Award size={20} color="#10b981" /> Active Champion Model: {champion ? champion.model_name : 'Loading...'}
          </span>
          <span className="badge badge-green">Production Incumbent (v1)</span>
        </div>

        <div className="grid-4" style={{ marginBottom: 20 }}>
          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
            <div className="stat-label">Model Family</div>
            <div className="stat-value" style={{ fontSize: '1.2rem', color: '#60a5fa' }}>
              {champion ? champion.model_type : 'RandomForestClassifier'}
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 4 }}>100 Trees, Gini Impurity</div>
          </div>

          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
            <div className="stat-label">Holdout Macro-F1</div>
            <div className="stat-value" style={{ fontSize: '1.6rem', color: '#34d399' }}>
              {champion ? champion.metrics.metrics.macro_f1.toFixed(4) : '0.8069'}
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 4 }}>Primary Selection Metric</div>
          </div>

          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
            <div className="stat-label">Holdout Accuracy</div>
            <div className="stat-value" style={{ fontSize: '1.6rem', color: '#38bdf8' }}>
              {champion ? (champion.metrics.metrics.accuracy * 100).toFixed(2) + '%' : '81.33%'}
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 4 }}>Holdout Test Partition</div>
          </div>

          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 14, borderRadius: 8 }}>
            <div className="stat-label">Holdout ROC-AUC</div>
            <div className="stat-value" style={{ fontSize: '1.6rem', color: '#a78bfa' }}>
              {champion ? champion.metrics.metrics.roc_auc.toFixed(4) : '0.8914'}
            </div>
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 4 }}>Binary Discrimination Area</div>
          </div>
        </div>

        {/* Detailed Metrics & Confusion Matrix */}
        <div className="grid-2">
          <div>
            <h4 style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginBottom: 10 }}>Holdout Evaluation Breakdown</h4>
            <table className="data-table">
              <tbody>
                <tr>
                  <td><strong>Precision (Macro)</strong></td>
                  <td>{champion ? champion.metrics.metrics.precision.toFixed(4) : '0.8025'}</td>
                </tr>
                <tr>
                  <td><strong>Recall (Macro)</strong></td>
                  <td>{champion ? champion.metrics.metrics.recall.toFixed(4) : '0.7432'}</td>
                </tr>
                <tr>
                  <td><strong>Weighted F1 Score</strong></td>
                  <td>{champion ? champion.metrics.metrics.weighted_f1.toFixed(4) : '0.8122'}</td>
                </tr>
                <tr>
                  <td><strong>Log Loss / Cross-Entropy</strong></td>
                  <td>{champion ? champion.metrics.metrics.log_loss.toFixed(4) : '0.4077'}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div>
            <h4 style={{ fontSize: '0.9rem', color: 'var(--text-secondary)', marginBottom: 10 }}>Confusion Matrix (Holdout Test N=9,063)</h4>
            {champion && champion.metrics.confusion_matrix ? (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, maxWidth: 360 }}>
                <div style={{ background: 'rgba(59, 130, 246, 0.1)', border: '1px solid #3b82f6', borderRadius: 8, padding: 12, textAlign: 'center' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>True Negatives (DOWN)</div>
                  <div style={{ fontSize: '1.3rem', fontWeight: 700 }}>{champion.metrics.confusion_matrix[0][0].toLocaleString()}</div>
                </div>
                <div style={{ background: 'rgba(244, 63, 94, 0.1)', border: '1px solid #f43f5e', borderRadius: 8, padding: 12, textAlign: 'center' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>False Positives</div>
                  <div style={{ fontSize: '1.3rem', fontWeight: 700 }}>{champion.metrics.confusion_matrix[0][1].toLocaleString()}</div>
                </div>
                <div style={{ background: 'rgba(244, 63, 94, 0.1)', border: '1px solid #f43f5e', borderRadius: 8, padding: 12, textAlign: 'center' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>False Negatives</div>
                  <div style={{ fontSize: '1.3rem', fontWeight: 700 }}>{champion.metrics.confusion_matrix[1][0].toLocaleString()}</div>
                </div>
                <div style={{ background: 'rgba(16, 185, 129, 0.1)', border: '1px solid #10b981', borderRadius: 8, padding: 12, textAlign: 'center' }}>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>True Positives (UP)</div>
                  <div style={{ fontSize: '1.3rem', fontWeight: 700 }}>{champion.metrics.confusion_matrix[1][1].toLocaleString()}</div>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {/* MLflow Model Registry & Lineage Table */}
      <div className="card">
        <div className="card-header flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-blue-500/10 border border-blue-500/20 text-blue-400">
              <Box size={22} />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="card-title text-base font-bold">MLflow Model Registry & Lineage</span>
                <span className="badge badge-blue text-[10px] font-mono">SQLite 3.17+</span>
              </div>
              <p className="text-xs text-text-muted mt-0.5">
                Tracking URI: <code className="text-blue-300 font-mono text-[11px]">sqlite:///artifacts/mlflow.db</code> · Versioned Champion & Candidate Model Artifacts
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
            Refresh Registry
          </button>
        </div>

        {loading && modelHistory.length === 0 ? (
          <div className="py-8 text-center text-text-muted text-xs flex items-center justify-center gap-2">
            <Loader2 size={16} className="animate-spin text-blue-400" />
            Connecting to MLflow Model Registry...
          </div>
        ) : modelHistory.length === 0 ? (
          <div className="py-8 px-4 text-center rounded-xl border border-dashed border-border/80 bg-surface/30">
            <History size={32} className="mx-auto mb-2 text-text-muted opacity-50" />
            <div className="text-sm font-semibold text-text mb-1">No Model Runs in MLflow Registry Yet</div>
            <p className="text-xs text-text-muted max-w-lg mx-auto">
              Trained models and candidate adaptations from the AutoML Studio tab will automatically appear here with MLflow Run IDs, holdout metrics, and version stage tags.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table w-full text-xs">
              <thead>
                <tr className="border-b border-border/60 text-text-muted font-mono uppercase text-[10px]">
                  <th className="py-2.5 px-3 text-left">Model Name & Version</th>
                  <th className="py-2.5 px-3 text-left">Registry Stage</th>
                  <th className="py-2.5 px-3 text-right">Holdout Macro-F1</th>
                  <th className="py-2.5 px-3 text-right">Accuracy</th>
                  <th className="py-2.5 px-3 text-right">Precision</th>
                  <th className="py-2.5 px-3 text-right">Recall</th>
                  <th className="py-2.5 px-3 text-left">MLflow Run ID</th>
                  <th className="py-2.5 px-3 text-right">Logged At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {modelHistory.map((m, idx) => (
                  <tr key={m.run_id || idx} className="hover:bg-surface/50 transition">
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-text font-mono text-xs">{m.model_name}</span>
                        {m.version !== undefined && (
                          <span className="px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20 font-mono text-[10px]">
                            v{m.version}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      {m.is_champion || m.stage?.includes('Champion') ? (
                        <span className="badge badge-green text-[11px] inline-flex items-center gap-1">
                          <Award size={12} />
                          {m.stage || 'Production Champion'}
                        </span>
                      ) : (
                        <span className="badge badge-purple text-[11px] inline-flex items-center gap-1">
                          <GitBranch size={12} />
                          {m.stage || 'Candidate'}
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-3 text-right font-mono font-bold text-emerald-400">
                      {m.metrics?.macro_f1 !== undefined ? m.metrics.macro_f1.toFixed(4) : '—'}
                    </td>
                    <td className="py-3 px-3 text-right font-mono text-blue-300">
                      {m.metrics?.accuracy !== undefined ? `${(m.metrics.accuracy * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="py-3 px-3 text-right font-mono text-text-secondary">
                      {m.metrics?.precision !== undefined ? m.metrics.precision.toFixed(4) : '—'}
                    </td>
                    <td className="py-3 px-3 text-right font-mono text-text-secondary">
                      {m.metrics?.recall !== undefined ? m.metrics.recall.toFixed(4) : '—'}
                    </td>
                    <td className="py-3 px-3">
                      <span className="font-mono text-[11px] text-text-muted bg-background/80 px-2 py-0.5 rounded border border-border/40" title={m.run_id}>
                        {m.run_id ? m.run_id.slice(0, 8) + '...' : 'local'}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-right text-text-muted font-mono text-[11px]">
                      {m.created_at ? new Date(m.created_at).toLocaleString() : '—'}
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

