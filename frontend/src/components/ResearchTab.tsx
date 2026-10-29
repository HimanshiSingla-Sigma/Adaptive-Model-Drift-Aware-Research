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
  Loader2,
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
      <div className="flex items-center justify-center py-20 text-text-muted text-xs gap-2">
        <Loader2 size={18} className="animate-spin text-indigo-400" />
        <span>Loading research protocol and benchmark matrix...</span>
      </div>
    );
  }

  // Rows carry their provenance from the backend; none is currently produced by an experiment in this repository
  const unverified = matrix.some((r: any) => String(r.provenance || '').startsWith('UNVERIFIED'));

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Top Banner / Header */}
      <div className="card bg-[#0e1422] border border-[rgba(255,255,255,0.08)] p-6 rounded-2xl shadow-xl">
        <div className="flex flex-col md:flex-row md:items-center justify-between pb-4 border-b border-white/[0.08] gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center font-bold">
              <FileSpreadsheet size={20} />
            </div>
            <div>
              <h2 className="text-xl font-bold text-white tracking-tight">
                Research Results & Benchmark Matrix
              </h2>
              <p className="text-xs text-text-muted mt-0.5">
                Frozen evaluation protocol and the benchmark table shipped with the repository
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <span className="badge badge-emerald flex items-center gap-1.5 text-xs">
              <ShieldCheck size={13} />
              Protocol v1.0 (Frozen) · runtime policy v1.1
            </span>
          </div>
        </div>

        {/* Protocol Parameters Card */}
        {protocol && (
          <div className="pt-4">
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-bold text-text-secondary uppercase tracking-wider flex items-center gap-1.5">
                <Settings size={14} className="text-indigo-400" />
                Evaluation Protocol Specifications
              </span>
              <span className="text-[11px] font-mono text-indigo-300">protocol_v1.yaml (frozen)</span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 bg-white/[0.02] rounded-xl border border-white/[0.06]">
                <span className="text-text-muted block text-[11px] mb-1">Random Seeds (5)</span>
                <span className="font-mono font-semibold text-text">
                  [{protocol.seeds?.join(', ')}]
                </span>
              </div>
              <div className="p-3 bg-white/[0.02] rounded-xl border border-white/[0.06]">
                <span className="text-text-muted block text-[11px] mb-1">Drift Weights (α, β, γ)</span>
                <span className="font-mono font-semibold text-text">
                  α={protocol.weights?.alpha_ks}, β={protocol.weights?.beta_w}, γ={protocol.weights?.gamma_js}
                </span>
              </div>
              <div className="p-3 bg-white/[0.02] rounded-xl border border-white/[0.06]">
                <span className="text-text-muted block text-[11px] mb-1">Severity Thresholds (θ₁, θ₂)</span>
                <span className="font-mono font-semibold text-text">
                  θ₁={protocol.thresholds?.theta_1}, θ₂={protocol.thresholds?.theta_2}
                </span>
              </div>
              <div className="p-3 bg-white/[0.02] rounded-xl border border-white/[0.06]">
                <span className="text-text-muted block text-[11px] mb-1">Costs (Retrain / Update / Stale)</span>
                <span className="font-mono font-semibold text-text">
                  {protocol.costs?.c_retrain} / {protocol.costs?.c_update} / {protocol.costs?.c_stale}
                </span>
              </div>
            </div>
            <p className="text-[11px] text-text-muted mt-3 leading-relaxed">
              The running system uses the approved v1.1 amendments (protocol_v1_1.yaml): severity thresholds calibrated
              per batch size (U1), absolute degradation (U5), lower-bound utility at 95% (U3) with λ = 0.5 and costs
              retrain 1.0 / update 0.3 / reuse 0.1, and RETRAIN on the labelled batch window (U13).
            </p>
          </div>
        )}
      </div>

      {/* Benchmark Matrix Table */}
      <div className="card">
        <div className="card-header pb-3 mb-4 flex items-center justify-between">
          <span className="card-title text-base font-bold flex items-center gap-2">
            <TrendingUp size={18} className="text-indigo-400" />
            Policy Comparison Table (ELEC2) — {unverified ? 'unverified' : 'as reported'}
          </span>
        </div>
        {unverified && (
          <div className="mb-4 p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 leading-relaxed">
            These numbers are hard-coded in the API. No experiment in this repository produces them, and they were
            not computed under policy v1.1. Do not cite them as results until they are regenerated by a benchmark run.
          </div>
        )}

        <div className="amda-table-container">
          <table className="amda-table text-xs w-full">
            <thead>
              <tr>
                <th className="py-2.5 px-3 text-left">Dataset</th>
                <th className="py-2.5 px-3 text-left">Policy Variant</th>
                <th className="py-2.5 px-3 text-right">Mean Macro-F1 (± σ)</th>
                <th className="py-2.5 px-3 text-right">Mean Accuracy</th>
                <th className="py-2.5 px-3 text-center">Adaptation Rate</th>
                <th className="py-2.5 px-3 text-right">Compute Cost Index</th>
                <th className="py-2.5 px-3 text-center">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.04] font-mono text-xs">
              {matrix.map((row, idx) => {
                const isAMDA = row.policy_variant.includes('A0_AMDA_FULL');
                const isNoAdapt = row.policy_variant.includes('B0_NO_ADAPTATION');
                return (
                  <tr
                    key={idx}
                    className={`hover:bg-white/[0.02] transition ${
                      isAMDA ? 'bg-indigo-500/[0.06]' : ''
                    }`}
                  >
                    <td className="py-3 px-3 text-text-muted font-sans font-medium">
                      {row.dataset}
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex items-center gap-1.5 font-sans">
                        {isAMDA && <Award size={13} className="text-indigo-400 flex-shrink-0" />}
                        <span className={isAMDA ? 'text-indigo-300 font-bold' : isNoAdapt ? 'text-rose-400' : 'text-text'}>
                          {row.policy_variant}
                        </span>
                      </div>
                    </td>
                    <td className="py-3 px-3 text-right">
                      <span className={isAMDA ? 'text-emerald-400 font-bold' : 'text-text'}>
                        {row.mean_macro_f1.toFixed(4)}
                      </span>{' '}
                      <span className="text-text-muted text-[10px]">
                        ± {row.std_macro_f1.toFixed(4)}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-right text-text-secondary">
                      {(row.mean_accuracy * 100).toFixed(2)}%
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex items-center justify-center gap-2">
                        <div className="w-16 bg-black/40 rounded-full h-1.5 overflow-hidden border border-white/10">
                          <div
                            className="bg-indigo-500 h-full rounded-full"
                            style={{ width: `${Math.min(row.adaptation_rate * 100, 100)}%` }}
                          />
                        </div>
                        <span className="text-[11px]">{(row.adaptation_rate * 100).toFixed(0)}%</span>
                      </div>
                    </td>
                    <td className="py-3 px-3 text-right">
                      <span
                        className={
                          row.compute_cost_index > 1.0
                            ? 'text-amber-400'
                            : row.compute_cost_index === 0
                            ? 'text-text-muted'
                            : 'text-emerald-400'
                        }
                      >
                        {row.compute_cost_index.toFixed(2)}x
                      </span>
                    </td>
                    <td className="py-3 px-3 text-center font-sans">
                      <span className="badge badge-neutral text-[10px]">
                        {isAMDA ? 'Full policy' : isNoAdapt ? 'No adaptation' : 'Variant'}
                      </span>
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
        <div className="card-header flex flex-col sm:flex-row sm:items-center justify-between pb-3 mb-4 gap-3">
          <div>
            <span className="card-title text-base font-bold flex items-center gap-2">
              <FileCode size={18} className="text-indigo-400" />
              Table Export
            </span>
            <p className="text-xs text-text-muted mt-0.5">
              Export the table above in Markdown, LaTeX, CSV or JSON (each row keeps its provenance)
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {/* Format Selector Pills */}
            <div className="flex bg-black/40 rounded-lg p-0.5 border border-white/10">
              {(['markdown', 'latex', 'csv', 'json'] as const).map((fmt) => (
                <button
                  key={fmt}
                  onClick={() => setExportFormat(fmt)}
                  className={`px-3 py-1 text-xs rounded-md transition uppercase font-semibold ${
                    exportFormat === fmt
                      ? 'bg-indigo-600 text-white shadow-sm'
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
              {copied ? <Check size={13} className="text-emerald-400" /> : <Copy size={13} />}
              <span>{copied ? 'Copied' : 'Copy'}</span>
            </button>

            <button
              onClick={handleDownload}
              className="btn btn-primary text-xs flex items-center gap-1.5 py-1.5 px-3"
              disabled={exportLoading}
            >
              <Download size={13} />
              <span>Download</span>
            </button>
          </div>
        </div>

        {/* Export Preview */}
        <div>
          <div className="flex items-center justify-between text-xs text-text-muted mb-2 font-mono">
            <span>FORMAT: {exportFormat.toUpperCase()}</span>
            <span>{exportContent.length} bytes</span>
          </div>
          <div className="code-block max-h-80 text-xs font-mono">
            {exportLoading ? (
              <div className="flex items-center justify-center py-8 text-text-muted gap-2">
                <Loader2 size={16} className="animate-spin text-indigo-400" />
                <span>Formatting output...</span>
              </div>
            ) : (
              <pre className="whitespace-pre font-mono">{exportContent}</pre>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
