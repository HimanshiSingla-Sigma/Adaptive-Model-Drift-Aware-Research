import React, { useState, useEffect } from 'react';
import {
  Sparkles,
  UploadCloud,
  FileSpreadsheet,
  CheckCircle2,
  Cpu,
  Layers,
  BarChart3,
  Database,
  ArrowRight,
  Loader2,
  Sliders,
  AlertCircle,
  FileText,
  Activity,
  Bot,
  Play,
} from 'lucide-react';
import { api } from '../api/client';
import {
  DatasetPreview,
  SampleDatasetCatalogItem,
  AutoMLPipelineResult,
  AuthSession,
} from '../types';

interface AutoMLStudioTabProps {
  session: AuthSession | null;
  onOpenAuth: () => void;
}

export const AutoMLStudioTab: React.FC<AutoMLStudioTabProps> = ({ session, onOpenAuth }) => {
  // Datasets state
  const [samples, setSamples] = useState<SampleDatasetCatalogItem[]>([]);
  const [selectedSampleId, setSelectedSampleId] = useState<string>('telecom_churn');
  const [datasetPreview, setDatasetPreview] = useState<DatasetPreview | null>(null);
  const [uploading, setUploading] = useState<boolean>(false);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);

  // Configuration state
  const [targetColumn, setTargetColumn] = useState<string>('');
  const [selectedModel, setSelectedModel] = useState<string>('random_forest');
  const [testSize, setTestSize] = useState<number>(0.2);
  const [seed, setSeed] = useState<number>(42);
  const [missingStrategy, setMissingStrategy] = useState<string>('median');

  // Pipeline Execution state
  const [running, setRunning] = useState<boolean>(false);
  const [pipelineResult, setPipelineResult] = useState<AutoMLPipelineResult | null>(null);
  const [pipelineError, setPipelineError] = useState<string | null>(null);

  // Load sample catalog on mount
  useEffect(() => {
    async function initCatalog() {
      try {
        const cat = await api.getSampleDatasets();
        setSamples(cat);
        if (cat.length > 0) {
          loadSample(cat[0].id);
        }
      } catch (err) {
        console.error('Failed to load sample catalog:', err);
      }
    }
    initCatalog();
  }, []);

  const loadSample = async (sampleId: string) => {
    setSelectedSampleId(sampleId);
    setPreviewLoading(true);
    setPipelineResult(null);
    try {
      const prev = await api.loadSampleDataset(sampleId);
      setDatasetPreview(prev);
      setTargetColumn(prev.recommended_target || prev.columns[prev.columns.length - 1].name);
    } catch (err: any) {
      console.error('Failed to load sample dataset:', err);
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setPipelineResult(null);
    setSelectedSampleId('');
    try {
      const prev = await api.uploadDataset(file);
      setDatasetPreview(prev);
      setTargetColumn(prev.recommended_target || prev.columns[prev.columns.length - 1].name);
    } catch (err: any) {
      alert(`Upload failed: ${err.message}`);
    } finally {
      setUploading(false);
    }
  };

  const handleRunPipeline = async () => {
    if (!datasetPreview || !targetColumn) {
      alert('Please select a dataset and a valid target feature.');
      return;
    }

    setRunning(true);
    setPipelineError(null);
    setPipelineResult(null);

    try {
      const res = await api.runAutoMLPipeline({
        dataset_id: datasetPreview.source_type === 'upload' ? datasetPreview.dataset_id : undefined,
        sample_id: datasetPreview.source_type === 'sample' ? datasetPreview.dataset_id : undefined,
        dataset_name: datasetPreview.dataset_name,
        target_column: targetColumn,
        model_type: selectedModel,
        test_size: testSize,
        seed: seed,
        missing_strategy: missingStrategy,
        scaling: 'standard',
        user_id: session?.user?.id,
        project_name: session?.project?.name,
      });

      setPipelineResult(res);
    } catch (err: any) {
      setPipelineError(err.message || 'AutoML multi-agent execution failed.');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Banner */}
      <div className="card" style={{ background: 'linear-gradient(180deg, rgba(30, 41, 59, 0.7), var(--bg-card))', borderLeft: '4px solid #8b5cf6' }}>
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="badge badge-purple flex items-center gap-1">
                <Bot size={13} /> Autonomous Multi-Agent AutoML
              </span>
              <span className="badge badge-blue flex items-center gap-1">
                <Sparkles size={13} /> Modular Tool Calling
              </span>
            </div>
            <h1 className="text-2xl font-bold text-text">AutoML Multi-Agent Studio</h1>
            <p className="text-text-muted text-sm max-w-3xl mt-1">
              Upload custom tabular data or choose benchmark streams. Autonomous agents dynamically invoke dedicated
              tools for <strong>Data Cleaning</strong>, <strong>Feature Preprocessing</strong>, <strong>Transformation & Splitting</strong>,{' '}
              <strong>Supervised Model Training</strong>, <strong>TreeSHAP / Groq XAI Synthesis</strong>, and <strong>Supabase Cloud Persistence</strong>.
            </p>
          </div>

          <div className="flex items-center gap-3">
            {session ? (
              <div className="bg-surface/80 border border-emerald-500/30 px-3.5 py-2 rounded-xl text-xs flex items-center gap-2">
                <div className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                <div>
                  <div className="text-text font-semibold">{session.user.display_name}</div>
                  <div className="text-text-muted text-[11px] font-mono">{session.project.name}</div>
                </div>
              </div>
            ) : (
              <button
                onClick={onOpenAuth}
                className="btn-secondary text-xs flex items-center gap-1.5 py-2 px-3"
              >
                <Database size={14} className="text-blue-400" />
                <span>Link Supabase Account</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Grid: Step 1 (Dataset) & Step 2 (Configuration) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Dataset Selection & Preview (7 cols) */}
        <div className="lg:col-span-7 space-y-4">
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                <FileSpreadsheet size={18} className="text-blue-400" />
                Step 1: Select or Upload Dataset
              </span>
            </div>

            {/* 1-Click Samples pills */}
            <div className="mb-4">
              <div className="text-xs font-semibold text-text-secondary uppercase tracking-wider mb-2">
                1-Click Benchmark Datasets
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                {samples.map((s) => (
                  <button
                    key={s.id}
                    onClick={() => loadSample(s.id)}
                    className={`p-3 rounded-xl border text-left transition text-xs flex flex-col justify-between ${
                      selectedSampleId === s.id
                        ? 'border-blue-500 bg-blue-500/10 shadow-sm'
                        : 'border-border/70 hover:border-border hover:bg-surface/60'
                    }`}
                  >
                    <div>
                      <div className="font-semibold text-text mb-1">{s.name}</div>
                      <div className="text-text-muted text-[11px] line-clamp-2">{s.description}</div>
                    </div>
                    <div className="mt-2 flex items-center justify-between text-[10px] text-text-muted font-mono">
                      <span>{s.row_count} rows</span>
                      <span className="badge badge-blue">{s.recommended_model}</span>
                    </div>
                  </button>
                ))}
              </div>
            </div>

            {/* Custom CSV Upload Dropzone */}
            <div className="border-2 border-dashed border-border/80 hover:border-blue-500/60 rounded-xl p-4 text-center transition bg-surface/30">
              <input
                type="file"
                accept=".csv"
                id="csv-file-input"
                className="hidden"
                onChange={handleFileUpload}
              />
              <label htmlFor="csv-file-input" className="cursor-pointer block">
                <UploadCloud size={24} className="mx-auto text-blue-400 mb-2" />
                <div className="text-xs font-semibold text-text">
                  {uploading ? 'Analyzing CSV Schema...' : 'Drop custom CSV here or browse'}
                </div>
                <div className="text-[11px] text-text-muted mt-0.5">
                  Supports comma-separated tabular files with headers (max 50MB)
                </div>
              </label>
            </div>

            {/* Live Data Preview */}
            {previewLoading ? (
              <div className="py-8 text-center text-text-muted text-xs flex items-center justify-center gap-2">
                <Loader2 size={16} className="animate-spin text-blue-400" />
                <span>Parsing dataset features...</span>
              </div>
            ) : datasetPreview ? (
              <div className="mt-4 pt-4 border-t border-border/50">
                <div className="flex items-center justify-between mb-2">
                  <div className="text-xs font-semibold text-text">
                    Dataset: <span className="text-blue-400 font-mono">{datasetPreview.dataset_name}</span>
                  </div>
                  <div className="flex gap-2 text-[11px] font-mono text-text-muted">
                    <span>{datasetPreview.row_count.toLocaleString()} rows</span>
                    <span>•</span>
                    <span>{datasetPreview.column_count} features</span>
                  </div>
                </div>

                {/* Top 5 Rows Table Preview */}
                <div className="overflow-x-auto border border-border/60 rounded-lg max-h-48 overflow-y-auto">
                  <table className="data-table text-[11px]">
                    <thead>
                      <tr>
                        {datasetPreview.columns.map((c) => (
                          <th key={c.name} className="py-1.5 px-2">
                            <div className="flex flex-col">
                              <span>{c.name}</span>
                              <span className="text-[9px] text-text-muted font-normal lowercase">{c.dtype}</span>
                            </div>
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {datasetPreview.preview_rows.map((row, idx) => (
                        <tr key={idx}>
                          {datasetPreview.columns.map((c) => (
                            <td key={c.name} className="py-1 px-2 font-mono text-[11px]">
                              {String(row[c.name])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}
          </div>
        </div>

        {/* Right Column: Problem Framing & Model Selection (5 cols) */}
        <div className="lg:col-span-5 space-y-4">
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                <Sliders size={18} className="text-purple-400" />
                Step 2: Problem Framing & Model
              </span>
            </div>

            {/* Target Feature Picker */}
            <div className="mb-4">
              <label className="block text-xs font-semibold text-text-secondary mb-1">
                Target Feature to Predict (Label Column)
              </label>
              {datasetPreview ? (
                <select
                  value={targetColumn}
                  onChange={(e) => setTargetColumn(e.target.value)}
                  className="w-full bg-background border border-border rounded-xl px-3 py-2 text-xs font-mono text-text focus:outline-none focus:border-blue-500"
                >
                  {datasetPreview.columns.map((c) => (
                    <option key={c.name} value={c.name}>
                      {c.name} ({c.dtype}, {c.unique_count} unique values)
                    </option>
                  ))}
                </select>
              ) : (
                <div className="text-xs text-text-muted">Select a dataset first.</div>
              )}
            </div>

            {/* Supervised ML Model Selection */}
            <div className="mb-4">
              <label className="block text-xs font-semibold text-text-secondary mb-2">
                Supervised Machine Learning Algorithm
              </label>
              <div className="grid grid-cols-2 gap-2">
                {[
                  {
                    id: 'random_forest',
                    name: 'Random Forest',
                    desc: 'Ensemble of 100 Trees',
                    badge: 'Robust',
                  },
                  {
                    id: 'gradient_boosting',
                    name: 'Gradient Boosting',
                    desc: 'Sequential Boosted Trees',
                    badge: 'High Accuracy',
                  },
                  {
                    id: 'logistic_regression',
                    name: 'Logistic Regression',
                    desc: 'Linear Probabilistic Model',
                    badge: 'Interpretable',
                  },
                  {
                    id: 'decision_tree',
                    name: 'Decision Tree',
                    desc: 'Pruned Single Tree',
                    badge: 'Fast',
                  },
                ].map((m) => (
                  <button
                    key={m.id}
                    onClick={() => setSelectedModel(m.id)}
                    className={`p-2.5 rounded-xl border text-left transition ${
                      selectedModel === m.id
                        ? 'border-purple-500 bg-purple-500/10 shadow-sm'
                        : 'border-border/70 hover:border-border hover:bg-surface/50'
                    }`}
                  >
                    <div className="flex justify-between items-center mb-0.5">
                      <span className="font-semibold text-xs text-text">{m.name}</span>
                      <span className="text-[9px] badge badge-purple">{m.badge}</span>
                    </div>
                    <div className="text-[10px] text-text-muted">{m.desc}</div>
                  </button>
                ))}
              </div>
            </div>

            {/* Advanced Tuning Hyperparameters */}
            <div className="grid grid-cols-2 gap-3 mb-5 p-3 rounded-xl bg-background/50 border border-border/50 text-xs">
              <div>
                <label className="block text-text-muted mb-1 text-[11px]">
                  Holdout Test Split: <strong>{(testSize * 100).toFixed(0)}%</strong>
                </label>
                <input
                  type="range"
                  min="0.1"
                  max="0.4"
                  step="0.05"
                  value={testSize}
                  onChange={(e) => setTestSize(parseFloat(e.target.value))}
                  className="w-full accent-purple-500"
                />
              </div>

              <div>
                <label className="block text-text-muted mb-1 text-[11px]">
                  Random Seed: <strong>{seed}</strong>
                </label>
                <input
                  type="number"
                  value={seed}
                  onChange={(e) => setSeed(parseInt(e.target.value) || 42)}
                  className="w-full bg-surface border border-border rounded-lg px-2 py-1 text-xs font-mono"
                />
              </div>

              <div className="col-span-2">
                <label className="block text-text-muted mb-1 text-[11px]">
                  Missing Value Imputation Strategy
                </label>
                <select
                  value={missingStrategy}
                  onChange={(e) => setMissingStrategy(e.target.value)}
                  className="w-full bg-surface border border-border rounded-lg px-2 py-1 text-xs"
                >
                  <option value="median">Median for numeric, Mode for categorical (Recommended)</option>
                  <option value="mean">Mean for numeric, Mode for categorical</option>
                </select>
              </div>
            </div>

            {/* Launch Pipeline Button */}
            <button
              onClick={handleRunPipeline}
              disabled={running || !datasetPreview}
              className="w-full py-3 px-4 rounded-xl font-bold text-sm bg-gradient-to-r from-purple-600 via-indigo-600 to-blue-600 hover:from-purple-500 hover:to-blue-500 text-white shadow-lg shadow-purple-500/20 flex items-center justify-center gap-2 transition disabled:opacity-50"
            >
              {running ? (
                <>
                  <Loader2 size={16} className="animate-spin" />
                  <span>Multi-Agent System Executing Tools...</span>
                </>
              ) : (
                <>
                  <Play size={16} fill="currentColor" />
                  <span>Execute Autonomous Multi-Agent Pipeline</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Pipeline Error */}
      {pipelineError && (
        <div className="card border-red-500/40 bg-red-500/10 text-red-400 p-4 rounded-xl text-xs flex items-center gap-3">
          <AlertCircle size={20} className="shrink-0" />
          <span>{pipelineError}</span>
        </div>
      )}

      {/* Step 3: Tool-Calling Timeline & Real-Time Agent Execution */}
      {pipelineResult && (
        <div className="space-y-6 animate-in fade-in duration-300">
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                <Activity size={18} className="text-emerald-400" />
                Multi-Agent Tool-Calling Execution Trace ({pipelineResult.tool_execution_logs.length} Tools Invoked)
              </span>
              <span className="badge badge-green flex items-center gap-1 font-mono text-[11px]">
                <CheckCircle2 size={12} /> Status: COMPLETED
              </span>
            </div>

            {/* Animated Tool-Calling Cards */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {pipelineResult.tool_execution_logs.map((log) => (
                <div
                  key={log.step_index}
                  className="p-3.5 rounded-xl border border-border/80 bg-surface/50 hover:bg-surface/80 transition flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20">
                        Step {log.step_index}
                      </span>
                      <span className="text-[10px] font-mono text-emerald-400">
                        {log.duration_ms.toFixed(1)}ms
                      </span>
                    </div>

                    <div className="text-xs font-bold text-text mb-0.5">{log.agent_name}</div>
                    <div className="text-[11px] font-mono text-purple-400 mb-2">
                      🛠️ {log.tool_name}
                    </div>

                    <p className="text-text-muted text-[11px] leading-relaxed">
                      {log.summary}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Step 4: Model Evaluation & XAI Results */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Metrics & Feature Importance (7 cols) */}
            <div className="lg:col-span-7 space-y-4">
              <div className="card">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2">
                    <BarChart3 size={18} className="text-blue-400" />
                    Holdout Evaluation Metrics ({pipelineResult.model_type})
                  </span>
                </div>

                {/* 4 Metric Cards */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-5">
                  <div className="p-3 rounded-xl bg-background/60 border border-border/60">
                    <div className="stat-label">Accuracy</div>
                    <div className="stat-value text-blue-400 text-lg">
                      {(pipelineResult.metrics.accuracy * 100).toFixed(1)}%
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-background/60 border border-border/60">
                    <div className="stat-label">Macro-F1</div>
                    <div className="stat-value text-emerald-400 text-lg">
                      {pipelineResult.metrics.macro_f1.toFixed(4)}
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-background/60 border border-border/60">
                    <div className="stat-label">Precision</div>
                    <div className="stat-value text-purple-400 text-lg">
                      {pipelineResult.metrics.precision.toFixed(4)}
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-background/60 border border-border/60">
                    <div className="stat-label">Recall</div>
                    <div className="stat-value text-amber-400 text-lg">
                      {pipelineResult.metrics.recall.toFixed(4)}
                    </div>
                  </div>
                </div>

                {/* Top Predictive Feature Importance Bars */}
                <div>
                  <h3 className="text-xs font-semibold text-text-secondary uppercase tracking-wider mb-2.5">
                    Top Feature Importances (TreeSHAP / Gini Attributions)
                  </h3>
                  <div className="space-y-2">
                    {Object.entries(pipelineResult.feature_importances)
                      .slice(0, 6)
                      .map(([feat, score]) => (
                        <div key={feat} className="text-xs">
                          <div className="flex justify-between mb-1">
                            <span className="font-mono text-text">{feat}</span>
                            <span className="font-mono text-text-muted">{(score * 100).toFixed(1)}%</span>
                          </div>
                          <div className="w-full bg-background rounded-full h-2 overflow-hidden border border-border/40">
                            <div
                              className="bg-gradient-to-r from-blue-500 to-indigo-500 h-2 rounded-full"
                              style={{ width: `${Math.min(100, Math.max(5, score * 100))}%` }}
                            />
                          </div>
                        </div>
                      ))}
                  </div>
                </div>

                {/* Confusion Matrix Table */}
                {pipelineResult.confusion_matrix && (
                  <div className="mt-5 pt-4 border-t border-border/50">
                    <h3 className="text-xs font-semibold text-text-secondary uppercase tracking-wider mb-2">
                      Confusion Matrix Breakdown
                    </h3>
                    <table className="data-table text-xs">
                      <thead>
                        <tr>
                          <th>Actual \ Predicted</th>
                          {pipelineResult.confusion_matrix.labels.map((lbl) => (
                            <th key={lbl} className="text-center font-mono">
                              Pred: {lbl}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {pipelineResult.confusion_matrix.matrix.map((row, rIdx) => (
                          <tr key={rIdx}>
                            <td className="font-bold font-mono">
                              True: {pipelineResult.confusion_matrix.labels[rIdx]}
                            </td>
                            {row.map((cell, cIdx) => (
                              <td
                                key={cIdx}
                                className={`text-center font-mono font-semibold ${
                                  rIdx === cIdx ? 'text-emerald-400 bg-emerald-500/10' : 'text-text-muted'
                                }`}
                              >
                                {cell}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            {/* Groq LLM Executive Synthesis & Supabase Receipts (5 cols) */}
            <div className="lg:col-span-5 space-y-4">
              {/* Groq Executive Synthesis Card */}
              <div className="card">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2">
                    <FileText size={18} className="text-indigo-400" />
                    Executive MLOps Synthesis
                  </span>
                  <span className="badge badge-purple text-[10px] font-mono">
                    {pipelineResult.is_llm_generated ? `Groq: ${pipelineResult.groq_model}` : 'Deterministic Rule Engine'}
                  </span>
                </div>

                <div className="prose prose-invert prose-xs text-xs text-text-secondary leading-relaxed max-h-96 overflow-y-auto space-y-2 whitespace-pre-wrap font-sans">
                  {pipelineResult.executive_summary_markdown}
                </div>
              </div>

              {/* Supabase Cloud Persistence Receipt */}
              <div className="card border-emerald-500/30 bg-surface/60">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2 text-xs">
                    <Database size={16} className="text-emerald-400" />
                    Supabase Cloud Persistence Receipt
                  </span>
                  <span className="badge badge-green text-[10px]">Cloud Active</span>
                </div>

                <div className="space-y-1.5 text-[11px] font-mono">
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Workflow Run ID:</span>
                    <span className="text-emerald-400">{pipelineResult.persisted_ids.workflow_run_id}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Project ID:</span>
                    <span className="text-text truncate max-w-[200px]">{pipelineResult.persisted_ids.project_id}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Dataset Version ID:</span>
                    <span className="text-text truncate max-w-[200px]">{pipelineResult.persisted_ids.dataset_version_id}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Champion Model ID:</span>
                    <span className="text-text truncate max-w-[200px]">{pipelineResult.persisted_ids.model_id}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
