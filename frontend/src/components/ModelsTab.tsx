import React from 'react';
import { Award, CheckCircle2, Sliders, BarChart, ShieldAlert } from 'lucide-react';
import { ChampionModel } from '../types';

interface ModelsTabProps {
  champion: ChampionModel | null;
}

export const ModelsTab: React.FC<ModelsTabProps> = ({ champion }) => {
  return (
    <div>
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
    </div>
  );
};
