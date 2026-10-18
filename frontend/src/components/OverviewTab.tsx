import React from 'react';
import { ShieldCheck, Cpu, Database, CheckCircle2, GitCommit, FileText, ArrowRight } from 'lucide-react';
import { HealthStatus, PlatformInfo, ChampionModel } from '../types';

interface OverviewTabProps {
  health: HealthStatus | null;
  info: PlatformInfo | null;
  champion: ChampionModel | null;
  onNavigate: (tab: string) => void;
}

export const OverviewTab: React.FC<OverviewTabProps> = ({ health, info, champion, onNavigate }) => {
  return (
    <div>
      {/* Top Hero Banner */}
      <div className="card" style={{ background: 'linear-gradient(180deg, rgba(30, 41, 59, 0.7), var(--bg-card))', borderLeft: '4px solid var(--accent-blue)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <h1 style={{ fontSize: '1.6rem', fontWeight: 700, marginBottom: 6 }}>
              Adaptive Model Drift-Aware Autonomous MLOps Platform
            </h1>
            <p style={{ color: 'var(--text-secondary)', maxWidth: 850, fontSize: '0.92rem' }}>
              AMDA is a dataset-agnostic, research-grade adaptive MLOps system that connects continuous multidimensional
              feature drift detection, predictive-performance degradation tracking, deterministic adaptation policies (Algorithm 1),
              LangGraph agentic orchestration, TreeSHAP feature attributions, and Groq-powered evidence interpretation.
            </p>
          </div>
          <button
            className="btn-primary"
            onClick={() => onNavigate('orchestration')}
            style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 20px', fontSize: '0.95rem' }}
          >
            Launch LangGraph Run <ArrowRight size={16} />
          </button>
        </div>
      </div>

      {/* 4 Key Metric Cards */}
      <div className="grid-4">
        <div className="card">
          <div className="stat-label">Active Champion Model</div>
          <div className="stat-value" style={{ color: '#60a5fa', fontSize: '1.3rem' }}>
            {champion ? champion.model_name : 'Loading...'}
          </div>
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            Holdout Macro-F1: <strong>{champion ? champion.metrics.metrics.macro_f1.toFixed(4) : '0.8069'}</strong>
          </div>
        </div>

        <div className="card">
          <div className="stat-label">Frozen Experiment Seeds</div>
          <div className="stat-value" style={{ color: '#34d399', fontSize: '1.2rem' }}>
            {info ? info.protocol.seeds.join(', ') : '42, 123, 456...'}
          </div>
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            Protocol: <strong>{info ? info.protocol.name : 'AMDA_v1.0'}</strong>
          </div>
        </div>

        <div className="card">
          <div className="stat-label">Drift Severity Formula</div>
          <div className="stat-value" style={{ color: '#fbbf24', fontSize: '1.15rem' }}>
            0.4·KS + 0.3·W₁ + 0.3·JS
          </div>
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            Shakhovska & Pukach (2025)
          </div>
        </div>

        <div className="card">
          <div className="stat-label">Authoritative Decider</div>
          <div className="stat-value" style={{ color: '#a78bfa', fontSize: '1.2rem' }}>
            Algorithm 1 Engine
          </div>
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 4 }}>
            Deterministic (Zero LLM override)
          </div>
        </div>
      </div>

      {/* Integration & Architecture Cards */}
      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <span className="card-title"><Database size={18} color="#3b82f6" /> System Architecture & Persistences</span>
            <span className="badge badge-green">Connected</span>
          </div>
          <table className="data-table">
            <tbody>
              <tr>
                <td><strong>Application Persistence</strong></td>
                <td>
                  <span className="badge badge-blue">
                    {health ? health.persistence.mode.toUpperCase() : 'LOCAL_MEMORY'}
                  </span>
                </td>
                <td style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>24 Supabase RLS tables</td>
              </tr>
              <tr>
                <td><strong>LLM Synthesis Provider</strong></td>
                <td>
                  <span className="badge badge-purple">
                    {health ? health.integrations.llm_mode : 'Deterministic Fallback'}
                  </span>
                </td>
                <td style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>Strictly decoupled from policy</td>
              </tr>
              <tr>
                <td><strong>Experiment Tracking</strong></td>
                <td><span className="badge badge-green">MLflow 3.17 (Enabled)</span></td>
                <td style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>Tracking URI: file:./mlruns</td>
              </tr>
              <tr>
                <td><strong>Artifact Versioning</strong></td>
                <td><span className="badge badge-green">DVC (Enabled)</span></td>
                <td style={{ color: 'var(--text-muted)', fontSize: '0.78rem' }}>SHA-256 content hashes</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title"><Cpu size={18} color="#06b6d4" /> 8-Lane LangGraph Multi-Node Workflow</span>
            <span className="badge badge-blue">StateGraph Compiled</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: '0.85rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="badge badge-blue">1-2</span>
              <span><strong>Data Quality & Drift Node:</strong> Validates NaNs/Infs and calculates KS, Wasserstein, JS, PSI</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="badge badge-blue">3-4</span>
              <span><strong>Performance & Policy Node:</strong> Tracks degradation (label-independent) & evaluates Algorithm 1</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="badge badge-blue">5-6</span>
              <span><strong>Execution & Validation Gate:</strong> Executes permitted action & verifies holdout gain ≥ +0.0100</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className="badge badge-blue">7-8</span>
              <span><strong>XAI & Groq Node:</strong> TreeSHAP attributions & evidence-grounded natural language explanation</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
