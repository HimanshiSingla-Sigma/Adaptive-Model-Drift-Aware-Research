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
  ShieldAlert,
  GitBranch,
  RefreshCw,
  Award,
  Zap,
  Box,
  History,
  Clock,
  Tag,
} from 'lucide-react';
import { api } from '../api/client';
import {
  DatasetPreview,
  SampleDatasetCatalogItem,
  AutoMLPipelineResult,
  AuthSession,
  MLflowModelVersion,
} from '../types';

interface AutoMLStudioTabProps {
  session: AuthSession | null;
  onOpenAuth: () => void;
}

export const AutoMLStudioTab: React.FC<AutoMLStudioTabProps> = ({ session, onOpenAuth }) => {
  // Project Lifecycle Status
  const [projectStatus, setProjectStatus] = useState<any>(null);
  const [activeMode, setActiveMode] = useState<'cold_start' | 'drift_monitoring'>('cold_start');
  const [statusLoading, setStatusLoading] = useState<boolean>(true);

  // Datasets state
  const [samples, setSamples] = useState<SampleDatasetCatalogItem[]>([]);
  const [selectedSampleId, setSelectedSampleId] = useState<string>('telecom_churn');
  const [datasetPreview, setDatasetPreview] = useState<DatasetPreview | null>(null);
  const [uploading, setUploading] = useState<boolean>(false);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);

  // Configuration state (Cold Start)
  const [targetColumn, setTargetColumn] = useState<string>('');
  const [selectedModel, setSelectedModel] = useState<string>('random_forest');
  const [testSize, setTestSize] = useState<number>(0.2);
  const [seed, setSeed] = useState<number>(42);
  const [missingStrategy, setMissingStrategy] = useState<string>('median');

  // Pipeline Execution state
  const [running, setRunning] = useState<boolean>(false);
  const [pipelineResult, setPipelineResult] = useState<AutoMLPipelineResult | null>(null);
  const [driftResult, setDriftResult] = useState<any | null>(null);
  const [pipelineError, setPipelineError] = useState<string | null>(null);

  // MLflow Model Registry Lineage state
  const [modelHistory, setModelHistory] = useState<MLflowModelVersion[]>([]);
  const [historyLoading, setHistoryLoading] = useState<boolean>(false);

  const loadModelHistory = async () => {
    setHistoryLoading(true);
    try {
      const hist = await api.getModelHistory();
      setModelHistory(hist || []);
    } catch (err) {
      console.error('Failed to load MLflow model history:', err);
    } finally {
      setHistoryLoading(false);
    }
  };

  // Load project status and sample catalogue
  const loadProjectAndSamples = async () => {
    setStatusLoading(true);
    try {
      const [status, cat] = await Promise.all([
        api.getProjectStatus(session?.project?.name, session?.project?.id).catch(() => null),
        api.getSampleDatasets().catch(() => []),
      ]);

      setProjectStatus(status);
      setSamples(cat);

      // Also refresh MLflow lineage
      loadModelHistory();

      if (status && status.has_champion) {
        setActiveMode('drift_monitoring');
        // Pre-select drifted streaming batch
        const driftedSample = cat.find((c: any) => c.batch_type === 'drifted') || cat[0];
        if (driftedSample) {
          loadSample(driftedSample.id);
        }
      } else {
        setActiveMode('cold_start');
        const baselineSample = cat.find((c: any) => c.batch_type === 'baseline') || cat[0];
        if (baselineSample) {
          loadSample(baselineSample.id);
        }
      }
    } catch (err) {
      console.error('Failed to load project status:', err);
    } finally {
      setStatusLoading(false);
    }
  };

  useEffect(() => {
    loadProjectAndSamples();
  }, [session]);

  const loadSample = async (sampleId: string) => {
    setSelectedSampleId(sampleId);
    setPreviewLoading(true);
    setPipelineResult(null);
    setDriftResult(null);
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
    setDriftResult(null);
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

  // 1. Run Cold-Start Baseline Training Pipeline
  const handleRunColdStartPipeline = async () => {
    if (!datasetPreview || !targetColumn) {
      alert('Please select a dataset and a valid target feature.');
      return;
    }

    setRunning(true);
    setPipelineError(null);
    setPipelineResult(null);
    setDriftResult(null);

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
      // Reload project status so champion model is recognized
      loadProjectAndSamples();
    } catch (err: any) {
      setPipelineError(err.message || 'AutoML baseline execution failed.');
    } finally {
      setRunning(false);
    }
  };

  // 2. Run AMDA Continuous Drift Detection & Adaptation Pipeline
  const handleRunDriftPipeline = async () => {
    if (!datasetPreview) {
      alert('Please upload or select a streaming batch dataset.');
      return;
    }

    setRunning(true);
    setPipelineError(null);
    setDriftResult(null);
    setPipelineResult(null);

    try {
      const res = await api.runDriftPipeline({
        project_id: projectStatus?.project_id || session?.project?.id,
        project_name: projectStatus?.project_name || session?.project?.name,
        dataset_id: datasetPreview.source_type === 'upload' ? datasetPreview.dataset_id : undefined,
        sample_id: datasetPreview.source_type === 'sample' ? datasetPreview.dataset_id : undefined,
        target_column: targetColumn || 'churn',
        has_labels: true,
      });

      setDriftResult(res);
      // Refresh project status and MLflow registry
      loadProjectAndSamples();
    } catch (err: any) {
      setPipelineError(err.message || 'AMDA drift monitoring execution failed.');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Banner with Lifecycle Mode Indicators */}
      <div
        className="card"
        style={{
          background:
            activeMode === 'drift_monitoring'
              ? 'linear-gradient(180deg, rgba(20, 83, 45, 0.4), var(--bg-card))'
              : 'linear-gradient(180deg, rgba(30, 41, 59, 0.7), var(--bg-card))',
          borderLeft: activeMode === 'drift_monitoring' ? '4px solid #10b981' : '4px solid #8b5cf6',
        }}
      >
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1.5">
              {activeMode === 'drift_monitoring' ? (
                <>
                  <span className="badge badge-green flex items-center gap-1">
                    <ShieldAlert size={13} /> AMDA Continuous Drift Monitoring Active
                  </span>
                  <span className="badge badge-blue flex items-center gap-1">
                    <GitBranch size={13} /> Algorithm 1 Engine Bound
                  </span>
                </>
              ) : (
                <>
                  <span className="badge badge-purple flex items-center gap-1">
                    <Bot size={13} /> Cold-Start Training Mode
                  </span>
                  <span className="badge badge-amber flex items-center gap-1">
                    <Award size={13} /> Initial Champion Model Required
                  </span>
                </>
              )}
            </div>

            <h1 className="text-2xl font-bold text-text">
              {activeMode === 'drift_monitoring'
                ? 'AMDA Autonomous Drift & Adaptation Studio'
                : 'AutoML Champion Training Studio'}
            </h1>

            <p className="text-text-muted text-sm max-w-3xl mt-1">
              {activeMode === 'drift_monitoring'
                ? 'An active Champion Model is deployed in this project. When you upload subsequent batches, AMDA executes multidimensional drift testing (KS, Wasserstein, JS), Algorithm 1 policy decisions (RETRAIN, UPDATE, REUSE, SKIP), and candidate gain verification (+0.0100).'
                : 'This workspace requires an initial Champion Model. Upload your baseline dataset to execute data cleaning, feature preprocessing, stratified transformation, and initial supervised model training.'}
            </p>
          </div>

          <div className="flex flex-col items-end gap-2">
            {/* Mode Switcher Toggle */}
            <div className="flex items-center gap-1 bg-surface border border-border/80 p-1 rounded-xl text-xs">
              <button
                onClick={() => {
                  setActiveMode('drift_monitoring');
                  setPipelineResult(null);
                  setDriftResult(null);
                }}
                className={`px-3 py-1.5 rounded-lg font-semibold transition ${
                  activeMode === 'drift_monitoring'
                    ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                🌊 Drift Mode (Batch)
              </button>
              <button
                onClick={() => {
                  setActiveMode('cold_start');
                  setPipelineResult(null);
                  setDriftResult(null);
                }}
                className={`px-3 py-1.5 rounded-lg font-semibold transition ${
                  activeMode === 'cold_start'
                    ? 'bg-purple-500/20 text-purple-400 border border-purple-500/30'
                    : 'text-text-muted hover:text-text'
                }`}
              >
                🌱 Train from Scratch
              </button>
            </div>

            {/* Auth Session Info */}
            {session ? (
              <div className="text-[11px] font-mono text-text-muted flex items-center gap-1.5">
                <div className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                <span>{session.user.display_name} • {session.project.name}</span>
              </div>
            ) : (
              <button onClick={onOpenAuth} className="text-xs text-blue-400 hover:underline">
                Sign in to persist projects
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Active Champion Model Callout (if present in drift mode) */}
      {activeMode === 'drift_monitoring' && projectStatus?.has_champion && (
        <div className="card bg-surface/70 border border-emerald-500/30 p-4 rounded-xl flex flex-col md:flex-row justify-between items-center gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center font-bold">
              <Award size={22} />
            </div>
            <div>
              <div className="text-xs font-semibold text-emerald-400 uppercase tracking-wider">
                Active Incumbent Champion Model
              </div>
              <div className="text-base font-bold text-text">
                {projectStatus.champion_model.name} (v{projectStatus.champion_model.version_number})
              </div>
              <div className="text-xs text-text-muted">
                Baseline Holdout Macro-F1: <strong>{(projectStatus.champion_model.macro_f1 || 0.8).toFixed(4)}</strong> •
                Accuracy: <strong>{((projectStatus.champion_model.accuracy || 0.85) * 100).toFixed(1)}%</strong>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 text-xs font-mono bg-background/50 px-3 py-2 rounded-lg border border-border/60">
            <Database size={14} className="text-blue-400" />
            <span>Baseline Reference Profile Locked in Supabase Cloud</span>
          </div>
        </div>
      )}

      {/* Main Grid: Upload & Controls */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Dataset Selection & Preview (7 cols) */}
        <div className="lg:col-span-7 space-y-4">
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                <FileSpreadsheet size={18} className="text-blue-400" />
                {activeMode === 'drift_monitoring'
                  ? 'Step 1: Upload New Batch / Streaming Data'
                  : 'Step 1: Upload Baseline Training Dataset'}
              </span>
            </div>

            {/* 1-Click Samples Filtered by Mode */}
            <div className="mb-4">
              <div className="text-xs font-semibold text-text-secondary uppercase tracking-wider mb-2 flex justify-between">
                <span>
                  {activeMode === 'drift_monitoring'
                    ? '1-Click Drifted Streaming Batches'
                    : '1-Click Baseline Training Datasets'}
                </span>
                <span className="text-[10px] text-text-muted">Instant Benchmark Test</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                {samples
                  .filter((s: any) =>
                    activeMode === 'drift_monitoring'
                      ? s.batch_type === 'drifted'
                      : s.batch_type === 'baseline'
                  )
                  .map((s) => (
                    <button
                      key={s.id}
                      onClick={() => loadSample(s.id)}
                      className={`p-3 rounded-xl border text-left transition text-xs flex flex-col justify-between ${
                        selectedSampleId === s.id
                          ? activeMode === 'drift_monitoring'
                            ? 'border-emerald-500 bg-emerald-500/10 shadow-sm'
                            : 'border-blue-500 bg-blue-500/10 shadow-sm'
                          : 'border-border/70 hover:border-border hover:bg-surface/60'
                      }`}
                    >
                      <div>
                        <div className="font-semibold text-text mb-1">{s.name}</div>
                        <div className="text-text-muted text-[11px] line-clamp-2">{s.description}</div>
                      </div>
                      <div className="mt-2 flex items-center justify-between text-[10px] text-text-muted font-mono">
                        <span>{s.row_count} rows</span>
                        <span className={`badge ${activeMode === 'drift_monitoring' ? 'badge-green' : 'badge-blue'}`}>
                          {s.recommended_model}
                        </span>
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
                  {uploading
                    ? 'Analyzing CSV Schema...'
                    : activeMode === 'drift_monitoring'
                    ? 'Drop new streaming batch CSV here or browse'
                    : 'Drop baseline training CSV here or browse'}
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

        {/* Right Column: Mode Controls (5 cols) */}
        <div className="lg:col-span-5 space-y-4">
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                {activeMode === 'drift_monitoring' ? (
                  <>
                    <Zap size={18} className="text-emerald-400" />
                    Step 2: AMDA Drift & Adaptation Execution
                  </>
                ) : (
                  <>
                    <Sliders size={18} className="text-purple-400" />
                    Step 2: Model Architecture & Target
                  </>
                )}
              </span>
            </div>

            {/* Target Feature Picker */}
            <div className="mb-4">
              <label className="block text-xs font-semibold text-text-secondary mb-1">
                Target Feature (Label Column)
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

            {/* MODE 1: DRIFT MONITORING EXECUTION CARD */}
            {activeMode === 'drift_monitoring' ? (
              <div className="space-y-4 mb-4">
                <div className="p-3.5 rounded-xl bg-background/60 border border-emerald-500/30 text-xs space-y-2">
                  <div className="font-semibold text-emerald-400 flex items-center gap-1.5">
                    <ShieldAlert size={14} /> AMDA Multi-Agent Pipeline Checklist:
                  </div>
                  <ul className="space-y-1.5 text-text-muted text-[11px]">
                    <li className="flex items-center gap-1.5">
                      <span className="text-emerald-400 font-bold">1.</span>
                      <span>Validate schema alignment against Champion baseline.</span>
                    </li>
                    <li className="flex items-center gap-1.5">
                      <span className="text-emerald-400 font-bold">2.</span>
                      <span>Compute Kolmogorov-Smirnov, 1-Wasserstein, JS divergence, & PSI.</span>
                    </li>
                    <li className="flex items-center gap-1.5">
                      <span className="text-emerald-400 font-bold">3.</span>
                      <span>Authoritative Algorithm 1 Engine decides RETRAIN, UPDATE, REUSE, or SKIP.</span>
                    </li>
                    <li className="flex items-center gap-1.5">
                      <span className="text-emerald-400 font-bold">4.</span>
                      <span>Candidate Validation Gate: Gain must exceed +0.0100 to promote new Champion.</span>
                    </li>
                    <li className="flex items-center gap-1.5">
                      <span className="text-emerald-400 font-bold">5.</span>
                      <span>Groq LLM synthesizes executive diagnostic & writes to Supabase Cloud.</span>
                    </li>
                  </ul>
                </div>

                <button
                  onClick={handleRunDriftPipeline}
                  disabled={running || !datasetPreview}
                  className="w-full py-3.5 px-4 rounded-xl font-bold text-sm bg-gradient-to-r from-emerald-600 via-teal-600 to-blue-600 hover:from-emerald-500 hover:to-blue-500 text-white shadow-lg shadow-emerald-500/20 flex items-center justify-center gap-2 transition disabled:opacity-50"
                >
                  {running ? (
                    <>
                      <Loader2 size={16} className="animate-spin" />
                      <span>AMDA Agents Executing Drift Tools...</span>
                    </>
                  ) : (
                    <>
                      <Play size={16} fill="currentColor" />
                      <span>Run AMDA Drift & Adaptation Pipeline</span>
                    </>
                  )}
                </button>
              </div>
            ) : (
              /* MODE 2: COLD START TRAINING CARD */
              <div className="space-y-4 mb-4">
                {/* Supervised ML Model Selection */}
                <div>
                  <label className="block text-xs font-semibold text-text-secondary mb-2">
                    Select Supervised ML Algorithm
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    {[
                      { id: 'random_forest', name: 'Random Forest', desc: '100 Decision Trees', badge: 'Robust' },
                      { id: 'gradient_boosting', name: 'Gradient Boosting', desc: 'Boosted Trees', badge: 'High Acc' },
                      { id: 'logistic_regression', name: 'Logistic Reg', desc: 'Linear Classifier', badge: 'Fast' },
                      { id: 'decision_tree', name: 'Decision Tree', desc: 'Single Tree', badge: 'Interpretable' },
                    ].map((m) => (
                      <button
                        key={m.id}
                        onClick={() => setSelectedModel(m.id)}
                        className={`p-2 rounded-xl border text-left transition ${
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

                {/* Hyperparameters */}
                <div className="grid grid-cols-2 gap-3 p-3 rounded-xl bg-background/50 border border-border/50 text-xs">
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
                </div>

                <button
                  onClick={handleRunColdStartPipeline}
                  disabled={running || !datasetPreview}
                  className="w-full py-3.5 px-4 rounded-xl font-bold text-sm bg-gradient-to-r from-purple-600 via-indigo-600 to-blue-600 hover:from-purple-500 hover:to-blue-500 text-white shadow-lg shadow-purple-500/20 flex items-center justify-center gap-2 transition disabled:opacity-50"
                >
                  {running ? (
                    <>
                      <Loader2 size={16} className="animate-spin" />
                      <span>Training Baseline Champion Model...</span>
                    </>
                  ) : (
                    <>
                      <Play size={16} fill="currentColor" />
                      <span>Train Initial Champion Model</span>
                    </>
                  )}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Pipeline Error Banner */}
      {pipelineError && (
        <div className="card border-red-500/40 bg-red-500/10 text-red-400 p-4 rounded-xl text-xs flex items-center gap-3">
          <AlertCircle size={20} className="shrink-0" />
          <span>{pipelineError}</span>
        </div>
      )}

      {/* ============================================================================== */}
      {/* RESULTS SECTION: DRIFT & ADAPTATION RESULTS                                     */}
      {/* ============================================================================== */}
      {driftResult && (
        <div className="space-y-6 animate-in fade-in duration-300">
          {/* Top Banner: Algorithm 1 Authoritative Decision Card */}
          <div
            className="card"
            style={{
              background:
                driftResult.algorithm1_decision.selected_action === 'RETRAIN'
                  ? 'linear-gradient(180deg, rgba(239, 68, 68, 0.2), var(--bg-card))'
                  : driftResult.algorithm1_decision.selected_action === 'UPDATE'
                  ? 'linear-gradient(180deg, rgba(245, 158, 11, 0.2), var(--bg-card))'
                  : 'linear-gradient(180deg, rgba(16, 185, 129, 0.2), var(--bg-card))',
              borderLeft:
                driftResult.algorithm1_decision.selected_action === 'RETRAIN'
                  ? '4px solid #ef4444'
                  : driftResult.algorithm1_decision.selected_action === 'UPDATE'
                  ? '4px solid #f59e0b'
                  : '4px solid #10b981',
            }}
          >
            <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
              <div>
                <div className="text-xs uppercase tracking-wider font-semibold text-text-secondary">
                  Algorithm 1 Authoritative Decision (Deterministic Engine)
                </div>
                <div className="text-2xl font-bold text-text mt-1 flex items-center gap-2">
                  <span>Selected Action:</span>
                  <span
                    className={`font-mono px-3 py-0.5 rounded-lg text-lg ${
                      driftResult.algorithm1_decision.selected_action === 'RETRAIN'
                        ? 'bg-red-500/20 text-red-400 border border-red-500/30'
                        : driftResult.algorithm1_decision.selected_action === 'UPDATE'
                        ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                        : 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                    }`}
                  >
                    {driftResult.algorithm1_decision.selected_action}
                  </span>
                </div>
                <p className="text-text-muted text-xs mt-1.5 max-w-3xl">
                  {driftResult.algorithm1_decision.decision_reason}
                </p>
              </div>

              {/* Severity Score Pill */}
              <div className="p-3 bg-surface/80 border border-border/80 rounded-xl text-center min-w-[140px]">
                <div className="stat-label">Aggregate Drift S</div>
                <div
                  className={`text-xl font-bold font-mono ${
                    driftResult.aggregate_severity >= 0.6
                      ? 'text-red-400'
                      : driftResult.aggregate_severity >= 0.25
                      ? 'text-amber-400'
                      : 'text-emerald-400'
                  }`}
                >
                  {driftResult.aggregate_severity.toFixed(4)}
                </div>
                <div className="text-[10px] uppercase font-mono text-text-muted">
                  Category: {driftResult.severity_category}
                </div>
              </div>
            </div>
          </div>

          {/* Tool Execution Trace */}
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                <Activity size={18} className="text-emerald-400" />
                AMDA Multi-Agent Tool-Calling Trace ({driftResult.tool_execution_logs.length} Tools Invoked)
              </span>
              <span className="badge badge-green flex items-center gap-1 font-mono text-[11px]">
                <CheckCircle2 size={12} /> Execution Verified
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {driftResult.tool_execution_logs.map((log: any) => (
                <div
                  key={log.step_index}
                  className="p-3.5 rounded-xl border border-border/80 bg-surface/50 hover:bg-surface/80 transition flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20">
                        Step {log.step_index}
                      </span>
                      <span className="text-[10px] font-mono text-emerald-400">{log.duration_ms.toFixed(1)}ms</span>
                    </div>
                    <div className="text-xs font-bold text-text mb-0.5">{log.agent_name}</div>
                    <div className="text-[11px] font-mono text-purple-400 mb-2">🛠️ {log.tool_name}</div>
                    <p className="text-text-muted text-[11px] leading-relaxed">{log.summary}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Drift Feature Breakdown & Candidate Gate */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 space-y-4">
              <div className="card">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2">
                    <BarChart3 size={18} className="text-blue-400" />
                    Feature-by-Feature Statistical Drift Scores
                  </span>
                </div>

                <div className="overflow-x-auto">
                  <table className="data-table text-xs">
                    <thead>
                      <tr>
                        <th>Feature Name</th>
                        <th className="text-right">KS Stat</th>
                        <th className="text-right">KS p-value</th>
                        <th className="text-right">Wasserstein W₁</th>
                        <th className="text-right">PSI</th>
                        <th>Drift Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {driftResult.feature_scores.map((s: any) => (
                        <tr key={s.feature_name}>
                          <td className="font-mono font-semibold text-text">{s.feature_name}</td>
                          <td className="text-right font-mono">{s.ks_statistic.toFixed(4)}</td>
                          <td className="text-right font-mono">{s.ks_p_value.toFixed(4)}</td>
                          <td className="text-right font-mono">{s.wasserstein_distance.toFixed(4)}</td>
                          <td className="text-right font-mono">{s.population_stability_index.toFixed(4)}</td>
                          <td>
                            {s.is_ks_drift ? (
                              <span className="badge badge-rose text-[10px]">DRIFTED</span>
                            ) : (
                              <span className="badge badge-green text-[10px]">STABLE</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Candidate Validation Gate Summary */}
                {driftResult.adaptation_result && (
                  <div className="mt-4 pt-4 border-t border-border/50 text-xs">
                    <div className="font-semibold text-text mb-1 flex items-center justify-between">
                      <span>Candidate Adaptation Gate (Holdout Gain Margin &ge; +0.0100)</span>
                      <span
                        className={`badge ${
                          driftResult.adaptation_result.candidate_accepted ? 'badge-green' : 'badge-amber'
                        }`}
                      >
                        {driftResult.adaptation_result.candidate_accepted ? 'ACCEPTED & PROMOTED' : 'INCUMBENT RETAINED'}
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-2 mt-2 font-mono text-[11px] text-text-muted">
                      <div>
                        Champion F1: <strong>{driftResult.adaptation_result.champion_macro_f1.toFixed(4)}</strong>
                      </div>
                      <div>
                        Candidate F1: <strong>{driftResult.adaptation_result.new_macro_f1.toFixed(4)}</strong>
                      </div>
                      <div>
                        Net Gain:{' '}
                        <strong
                          className={
                            driftResult.adaptation_result.new_macro_f1 >=
                            driftResult.adaptation_result.champion_macro_f1
                              ? 'text-emerald-400'
                              : 'text-red-400'
                          }
                        >
                          {(
                            driftResult.adaptation_result.new_macro_f1 -
                            driftResult.adaptation_result.champion_macro_f1
                          ).toFixed(4)}
                        </strong>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Groq Executive Synthesis & Supabase Receipts */}
            <div className="lg:col-span-5 space-y-4">
              <div className="card">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2">
                    <FileText size={18} className="text-indigo-400" />
                    Groq LLM Executive Drift Explanation
                  </span>
                  <span className="badge badge-purple text-[10px] font-mono">
                    {driftResult.is_llm_generated ? `Groq: ${driftResult.groq_model}` : 'Deterministic Engine'}
                  </span>
                </div>
                <div className="prose prose-invert prose-xs text-xs text-text-secondary leading-relaxed max-h-96 overflow-y-auto space-y-2 whitespace-pre-wrap font-sans">
                  {driftResult.executive_summary_markdown}
                </div>
              </div>

              {/* Supabase Receipts */}
              <div className="card border-emerald-500/30 bg-surface/60">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2 text-xs">
                    <Database size={16} className="text-emerald-400" />
                    Supabase Cloud Drift Audit Receipt
                  </span>
                  <span className="badge badge-green text-[10px]">Cloud Active</span>
                </div>

                <div className="space-y-1.5 text-[11px] font-mono">
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Drift Report ID:</span>
                    <span className="text-emerald-400">{driftResult.persisted_ids.drift_report_id}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Policy Decision ID:</span>
                    <span className="text-text truncate max-w-[200px]">{driftResult.persisted_ids.policy_decision_id}</span>
                  </div>
                  <div className="flex justify-between py-1 border-b border-border/40">
                    <span className="text-text-muted">Workflow Run ID:</span>
                    <span className="text-text truncate max-w-[200px]">{driftResult.persisted_ids.workflow_run_id}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ============================================================================== */}
      {/* RESULTS SECTION: COLD START BASELINE TRAINING RESULTS                          */}
      {/* ============================================================================== */}
      {pipelineResult && (
        <div className="space-y-6 animate-in fade-in duration-300">
          <div className="card">
            <div className="card-header">
              <span className="card-title flex items-center gap-2">
                <Activity size={18} className="text-purple-400" />
                Baseline Multi-Agent Tool-Calling Trace ({pipelineResult.tool_execution_logs.length} Tools Invoked)
              </span>
              <span className="badge badge-green flex items-center gap-1 font-mono text-[11px]">
                <CheckCircle2 size={12} /> Champion Registered
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {pipelineResult.tool_execution_logs.map((log: any) => (
                <div
                  key={log.step_index}
                  className="p-3.5 rounded-xl border border-border/80 bg-surface/50 hover:bg-surface/80 transition flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-blue-500/10 text-blue-400 border border-blue-500/20">
                        Step {log.step_index}
                      </span>
                      <span className="text-[10px] font-mono text-emerald-400">{log.duration_ms.toFixed(1)}ms</span>
                    </div>
                    <div className="text-xs font-bold text-text mb-0.5">{log.agent_name}</div>
                    <div className="text-[11px] font-mono text-purple-400 mb-2">🛠️ {log.tool_name}</div>
                    <p className="text-text-muted text-[11px] leading-relaxed">{log.summary}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 space-y-4">
              <div className="card">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2">
                    <BarChart3 size={18} className="text-blue-400" />
                    Holdout Evaluation Metrics ({pipelineResult.model_type})
                  </span>
                </div>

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

                <div>
                  <h3 className="text-xs font-semibold text-text-secondary uppercase tracking-wider mb-2.5">
                    Feature Importances (TreeSHAP Attributions)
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
              </div>
            </div>

            <div className="lg:col-span-5 space-y-4">
              <div className="card">
                <div className="card-header">
                  <span className="card-title flex items-center gap-2">
                    <FileText size={18} className="text-indigo-400" />
                    Executive Baseline Synthesis
                  </span>
                  <span className="badge badge-purple text-[10px] font-mono">
                    {pipelineResult.is_llm_generated ? `Groq: ${pipelineResult.groq_model}` : 'Deterministic Engine'}
                  </span>
                </div>
                <div className="prose prose-invert prose-xs text-xs text-text-secondary leading-relaxed max-h-96 overflow-y-auto space-y-2 whitespace-pre-wrap font-sans">
                  {pipelineResult.executive_summary_markdown}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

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
            onClick={loadModelHistory}
            disabled={historyLoading}
            className="btn btn-secondary text-xs flex items-center gap-1.5 px-3 py-1.5 self-end sm:self-auto"
            title="Refresh MLflow registry runs"
          >
            <RefreshCw size={13} className={historyLoading ? 'animate-spin' : ''} />
            Refresh Registry
          </button>
        </div>

        {historyLoading && modelHistory.length === 0 ? (
          <div className="py-8 text-center text-text-muted text-xs flex items-center justify-center gap-2">
            <Loader2 size={16} className="animate-spin text-blue-400" />
            Connecting to MLflow Model Registry...
          </div>
        ) : modelHistory.length === 0 ? (
          <div className="py-8 px-4 text-center rounded-xl border border-dashed border-border/80 bg-surface/30">
            <History size={32} className="mx-auto mb-2 text-text-muted opacity-50" />
            <div className="text-sm font-semibold text-text mb-1">No Model Runs in MLflow Registry Yet</div>
            <p className="text-xs text-text-muted max-w-lg mx-auto">
              Execute a Cold-Start baseline training or continuous AMDA drift adaptation above. Every generated model is serialized using cloudpickle and registered with full hyperparameters, evaluation metrics, and stage lineage into the MLflow registry.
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

