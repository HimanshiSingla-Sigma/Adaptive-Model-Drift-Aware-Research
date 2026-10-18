import React, { useState, useEffect } from 'react';
import { api } from '../api/client';
import { BenchmarkRow } from '../types';
import {
  FileSpreadsheet,
  Download,
  Copy,
  Check,
  Award,
  Layers,
  Settings,
  ShieldCheck,
  TrendingUp,
  FileCode,
  FileText,
} from 'lucide-react';

export const ResearchTab: React.FC = () => {
  const [matrix, setMatrix] = useState<BenchmarkRow[]>([]);
  const [protocol, setProtocol] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exportFormat, setExportFormat] = useState<'markdown' | 'latex' | 'csv' | 'json'>('markdown');
  const [exportContent, setExportContent] = useState<string>('');
  const [exportLoading, setExportLoading] = useState<boolean>(false);
  const [copied, setCopied] = useState<boolean>(false);

  useEffect(() => {
    async function loadData() {
      try {
        const [benchData, protoData] = await Promise.all([
          api.getBenchmarkMatrix(),
          api.getResearchProtocol(),
        ]);
        setMatrix(benchData);
        setProtocol(protoData);
      } catch (err) {
        console.error('Failed to load research data:', err);
      } finally {
        setLoading(false);
      }
    }
    loadData();
  }, []);

  useEffect(() => {
    async function fetchExport() {
      setExportLoading(true);
      try {
        const text = await api.exportResearchTable(exportFormat);
        setExportContent(text);
      } catch (err) {
        console.error('Failed to export table:', err);
      } finally {
        setExportLoading(false);
      }
    }
    fetchExport();
  }, [exportFormat]);

  const handleCopy = () => {
    navigator.clipboard.writeText(exportContent);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownload = () => {
    const extensions: Record<string, string> = {
      markdown: 'md',
      latex: 'tex',
      csv: 'csv',
      json: 'json',
    };
    const mimeTypes: Record<string, string> = {
      markdown: 'text/markdown',
      latex: 'text/plain',
      csv: 'text/csv',
      json: 'application/json',
    };

    const blob = new Blob([exportContent], { type: mimeTypes[exportFormat] });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `amda_benchmark_matrix.${extensions[exportFormat]}`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-text-muted">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary mr-3" />
        Loading research protocol and benchmark matrix...
      </div>
    );
  }

  // Identify full AMDA and baseline B0
  const amdaFull = matrix.find((r) => r.policy_variant.includes('A0_AMDA_FULL'));
  const baselineB0 = matrix.find((r) => r.policy_variant.includes('B0_NO_ADAPTATION'));
  const f1Gain =
    amdaFull && baselineB0
      ? ((amdaFull.mean_macro_f1 - baselineB0.mean_macro_f1) * 100).toFixed(2)
      : '0.00';

  return (
    <div className="space-y-6">
      {/* Top Banner / Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between pb-4 border-b border-border gap-4">
        <div>
          <h2 className="text-2xl font-bold flex items-center gap-2">
            <FileSpreadsheet className="text-primary w-6 h-6" />
            Research Results & Benchmark Matrix
          </h2>
          <p className="text-sm text-text-muted">
            Strict protocol v1.0 evaluation across 5 random seeds [42, 123, 456, 789, 1024] with paper-ready exports
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="badge badge-accent flex items-center gap-1">
            <ShieldCheck className="w-3.5 h-3.5" />
            Protocol v1.0 (Frozen)
          </span>
          <span className="badge badge-primary flex items-center gap-1">
            <Award className="w-3.5 h-3.5" />
            Macro-F1 Gain: +{f1Gain}%
          </span>
        </div>
      </div>

      {/* Protocol Parameters Card */}
      {protocol && (
        <div className="card bg-surface-elevated/40">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-semibold text-sm uppercase tracking-wider text-text-muted flex items-center gap-2">
              <Settings className="w-4 h-4 text-accent" />
              Evaluation Protocol Specifications
            </h3>
            <span className="text-xs font-mono text-accent">Status: Immutable Baseline</span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
            <div className="p-3 bg-surface rounded border border-border/60">
              <span className="text-text-muted block mb-1">Random Seeds (5)</span>
              <span className="font-mono font-semibold text-text">
                [{protocol.seeds?.join(', ')}]
              </span>
            </div>
            <div className="p-3 bg-surface rounded border border-border/60">
              <span className="text-text-muted block mb-1">Drift Weights (α, β, γ)</span>
              <span className="font-mono font-semibold text-text">
                α={protocol.weights?.alpha_ks}, β={protocol.weights?.beta_w}, γ={protocol.weights?.gamma_js}
              </span>
            </div>
            <div className="p-3 bg-surface rounded border border-border/60">
              <span className="text-text-muted block mb-1">Severity Thresholds (θ₁, θ₂)</span>
              <span className="font-mono font-semibold text-text">
                θ₁={protocol.thresholds?.theta_1}, θ₂={protocol.thresholds?.theta_2}
              </span>
            </div>
            <div className="p-3 bg-surface rounded border border-border/60">
              <span className="text-text-muted block mb-1">Costs (Retrain / Update / Stale)</span>
              <span className="font-mono font-semibold text-text">
                {protocol.costs?.c_retrain} / {protocol.costs?.c_update} / {protocol.costs?.c_stale}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Benchmark Matrix Table */}
      <div className="card">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold flex items-center gap-2">
            <TrendingUp className="w-4 h-4 text-primary" />
            Verified Policy Comparative Matrix (ELEC2 Stream)
          </h3>
          <span className="text-xs text-text-muted font-mono">
            N = 5 runs per policy | Holdout Test Evaluated
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-border text-xs uppercase text-text-muted font-semibold bg-surface-elevated/60">
                <th className="py-3 px-4">Dataset</th>
                <th className="py-3 px-4">Policy Variant</th>
                <th className="py-3 px-4">Mean Macro-F1 (± σ)</th>
                <th className="py-3 px-4">Mean Accuracy</th>
                <th className="py-3 px-4">Adaptation Rate</th>
                <th className="py-3 px-4">Compute Cost Index</th>
                <th className="py-3 px-4">Efficiency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60 font-mono text-xs">
              {matrix.map((row, idx) => {
                const isAMDA = row.policy_variant.includes('A0_AMDA_FULL');
                const isNoAdapt = row.policy_variant.includes('B0_NO_ADAPTATION');
                return (
                  <tr
                    key={idx}
                    className={`hover:bg-surface-elevated/40 transition-colors ${
                      isAMDA ? 'bg-primary/5 font-semibold text-text' : ''
                    }`}
                  >
                    <td className="py-3 px-4 text-text-muted font-sans font-medium">
                      {row.dataset}
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-1.5 font-sans">
                        {isAMDA && <Award className="w-3.5 h-3.5 text-primary flex-shrink-0" />}
                        <span className={isAMDA ? 'text-primary font-bold' : isNoAdapt ? 'text-error' : ''}>
                          {row.policy_variant}
                        </span>
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <span className={isAMDA ? 'text-accent font-bold' : ''}>
                        {row.mean_macro_f1.toFixed(4)}
                      </span>{' '}
                      <span className="text-text-muted text-[11px]">
                        ± {row.std_macro_f1.toFixed(4)}
                      </span>
                    </td>
                    <td className="py-3 px-4">{(row.mean_accuracy * 100).toFixed(2)}%</td>
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        <div className="w-16 bg-surface-elevated rounded-full h-1.5 overflow-hidden">
                          <div
                            className="bg-primary h-full"
                            style={{ width: `${Math.min(row.adaptation_rate * 100, 100)}%` }}
                          />
                        </div>
                        <span>{(row.adaptation_rate * 100).toFixed(0)}%</span>
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className={
                          row.compute_cost_index > 1.0
                            ? 'text-warning'
                            : row.compute_cost_index === 0
                            ? 'text-text-muted'
                            : 'text-accent'
                        }
                      >
                        {row.compute_cost_index.toFixed(2)}x
                      </span>
                    </td>
                    <td className="py-3 px-4 font-sans">
                      {isAMDA ? (
                        <span className="badge badge-accent text-[10px]">Optimal Pareto</span>
                      ) : isNoAdapt ? (
                        <span className="badge badge-error text-[10px]">Drift Decayed</span>
                      ) : row.compute_cost_index > 1.0 ? (
                        <span className="badge badge-warning text-[10px]">Over-adapted</span>
                      ) : (
                        <span className="badge text-[10px]">Ablation</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Reproducible Paper-Ready Export Section */}
      <div className="card">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-border gap-3">
          <div>
            <h3 className="font-semibold flex items-center gap-2">
              <FileCode className="w-4 h-4 text-accent" />
              Paper-Ready Reproducible Export
            </h3>
            <p className="text-xs text-text-muted">
              Instantly generate camera-ready tables in Markdown, LaTeX, CSV, or raw JSON
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {/* Format Selector Pills */}
            <div className="flex bg-surface-elevated rounded-lg p-0.5 border border-border">
              {(['markdown', 'latex', 'csv', 'json'] as const).map((fmt) => (
                <button
                  key={fmt}
                  onClick={() => setExportFormat(fmt)}
                  className={`px-3 py-1 text-xs rounded-md transition-all uppercase font-medium ${
                    exportFormat === fmt
                      ? 'bg-primary text-background font-bold shadow'
                      : 'text-text-muted hover:text-text'
                  }`}
                >
                  {fmt}
                </button>
              ))}
            </div>

            <button
              onClick={handleCopy}
              className="btn btn-secondary text-xs flex items-center gap-1.5 py-1.5 px-3"
              disabled={exportLoading}
            >
              {copied ? <Check className="w-3.5 h-3.5 text-accent" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? 'Copied!' : 'Copy'}
            </button>

            <button
              onClick={handleDownload}
              className="btn btn-primary text-xs flex items-center gap-1.5 py-1.5 px-3"
              disabled={exportLoading}
            >
              <Download className="w-3.5 h-3.5" />
              Download
            </button>
          </div>
        </div>

        {/* Export Preview */}
        <div className="mt-4">
          <div className="flex items-center justify-between text-xs text-text-muted mb-2 font-mono">
            <span>FORMAT: {exportFormat.toUpperCase()}</span>
            <span>{exportContent.length} bytes</span>
          </div>
          <div className="bg-[#0b0f19] border border-border/80 rounded-lg p-4 font-mono text-xs overflow-x-auto max-h-96 text-text-muted">
            {exportLoading ? (
              <div className="flex items-center justify-center py-8 text-text-muted">
                <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-primary mr-2" />
                Formatting output...
              </div>
            ) : (
              <pre className="whitespace-pre">{exportContent}</pre>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
