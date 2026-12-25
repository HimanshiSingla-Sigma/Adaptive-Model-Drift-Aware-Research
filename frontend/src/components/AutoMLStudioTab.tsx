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
  Check,
  TrendingUp,
  SlidersHorizontal,
  Scale,
  ShieldCheck,
  ThumbsUp,
  ThumbsDown,
  PlayCircle,
  XCircle,
  Clock,
  ChevronRight,
  ChevronDown,
} from 'lucide-react';
import { api } from '../api/client';
import { SimpleMarkdown } from './SimpleMarkdown';
import { ConfirmDialog } from './shared/States';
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
  /** Keeps the app-wide active project in sync when the project is switched or created here */
  onProjectChange?: (projectId: string, projectName?: string) => void;
}

export const AutoMLStudioTab: React.FC<AutoMLStudioTabProps> = ({ session, onOpenAuth, onProjectChange }) => {
  // Stepper state: 1 (Dataset) -> 2 (Target & Task) -> 3 (Training Config) -> 4 (Training) -> 5 (Results)
  const [wizardStep, setWizardStep] = useState<number>(1);
  const [datasetTab, setDatasetTab] = useState<'curated' | 'custom'>('curated');

  // Project Lifecycle Status
  const [projectStatus, setProjectStatus] = useState<any>(null);
  const [userProjects, setUserProjects] = useState<any[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string>(session?.project?.id || '');
  const [isCreatingProject, setIsCreatingProject] = useState<boolean>(false);
  const [newProjectName, setNewProjectName] = useState<string>('');
  const [activeMode, setActiveMode] = useState<'cold_start' | 'drift_monitoring'>('cold_start');
  const [statusLoading, setStatusLoading] = useState<boolean>(true);

  // Datasets state
  const [samples, setSamples] = useState<SampleDatasetCatalogItem[]>([]);
  // Nothing is highlighted until a dataset is actually loaded (the side panel reads datasetPreview)
  const [selectedSampleId, setSelectedSampleId] = useState<string>('');
  const [datasetPreview, setDatasetPreview] = useState<DatasetPreview | null>(null);
  const [uploading, setUploading] = useState<boolean>(false);
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);

  // Configuration state (Cold Start)
  const [targetColumn, setTargetColumn] = useState<string>('churn');
  const [selectedModel, setSelectedModel] = useState<string>('random_forest');
  const [testSize, setTestSize] = useState<number>(0.2);
  const [seed, setSeed] = useState<number>(42);
  // Cross-validated hyperparameter search on the training split before the final fit
  const [tuneHyperparams, setTuneHyperparams] = useState<boolean>(true);
  const [cvFolds, setCvFolds] = useState<number>(5);
  const [missingStrategy, setMissingStrategy] = useState<string>('median');
  const [trainingLogs, setTrainingLogs] = useState<string[]>([]);

  // Pipeline Execution state
  const [running, setRunning] = useState<boolean>(false);
  const [pipelineResult, setPipelineResult] = useState<AutoMLPipelineResult | null>(null);
  const [driftResult, setDriftResult] = useState<any | null>(null);
  const [pipelineError, setPipelineError] = useState<string | null>(null);

  // MLflow Model Registry Lineage state
  const [modelHistory, setModelHistory] = useState<MLflowModelVersion[]>([]);
  const [historyLoading, setHistoryLoading] = useState<boolean>(false);

  // Deterministic Adaptation Decision (Stage 4.1) state
  const [adaptationDecision, setAdaptationDecision] = useState<any | null>(null);
  const [decisionLoading, setDecisionLoading] = useState<boolean>(false);
  const [decisionHistory, setDecisionHistory] = useState<any[]>([]);
  const [showDecisionHistory, setShowDecisionHistory] = useState<boolean>(false);
  const [explainingDecision, setExplainingDecision] = useState<boolean>(false);
  const [decisionExplanation, setDecisionExplanation] = useState<string | null>(null);

  // Stage 4.2 Safe Adaptation Execution Engine state
  const [executionPlan, setExecutionPlan] = useState<any | null>(null);
  const [loadingPlan, setLoadingPlan] = useState<boolean>(false);
  const [executionJob, setExecutionJob] = useState<any | null>(null);
  const [executingJob, setExecutingJob] = useState<boolean>(false);
  const [approving, setApproving] = useState<boolean>(false);
  const [rejecting, setRejecting] = useState<boolean>(false);
  const [rejectionReasonInput, setRejectionReasonInput] = useState<string>('');
  const [showRejectForm, setShowRejectForm] = useState<boolean>(false);
  const [promoting, setPromoting] = useState<boolean>(false);
  const [promotionReason, setPromotionReason] = useState<string>('');
  // Project whose evaluation policy must be approved (explicit owner/admin step) before promotion
  const [policyApproval, setPolicyApproval] = useState<{ projectId: string; version: string } | null>(null);
  const [promotionResult, setPromotionResult] = useState<any | null>(null);
  const [executionError, setExecutionError] = useState<string | null>(null);

  // Curated cards come from the backend sample catalogue, so names, sizes and targets describe the data
  // that is actually loaded. Only baseline (training) samples are offered for training.
  const DOMAIN_COLORS = [
    'text-sky-400 bg-sky-500/10 border-sky-500/20',
    'text-rose-400 bg-rose-500/10 border-rose-500/20',
    'text-amber-400 bg-amber-500/10 border-amber-500/20',
    'text-purple-400 bg-purple-500/10 border-purple-500/20',
  ];
  const curatedBenchmarks = samples
    .filter((s) => s.batch_type === 'baseline')
    .map((s, i) => ({
      id: s.id,
      name: s.name,
      domain: s.tags.find((t) => t !== 'Baseline') || 'Sample',
      domainColor: DOMAIN_COLORS[i % DOMAIN_COLORS.length],
      rows: s.row_count,
      cols: s.feature_count,
      target: s.target_column,
      task: s.task_type.replace(/_/g, ' '),
      desc: s.description,
    }));

  const loadExecutionPlan = async (decId: string) => {
    setLoadingPlan(true);
    setExecutionError(null);
    try {
      const plan = await api.getExecutionPlan(decId);
      setExecutionPlan(plan);
      if (plan.existing_execution_id) {
        const job = await api.getExecutionJob(plan.existing_execution_id);
        setExecutionJob(job);
      }
    } catch (err: any) {
      setExecutionError(`Failed to load execution plan: ${err.message}`);
    } finally {
      setLoadingPlan(false);
    }
  };

  const handleApproveRecommendation = async (decId: string, fingerprint?: string) => {
    if (!fingerprint) {
      setExecutionError('Missing evidence fingerprint. Cannot authorize execution with stale or empty fingerprint.');
      return;
    }
    setApproving(true);
    setExecutionError(null);
    try {
      const job = await api.approveRecommendation(decId, { expected_fingerprint: fingerprint });
      setExecutionJob(job);
      await loadExecutionPlan(decId);
    } catch (err: any) {
      setExecutionError(`Approval failed: ${err.message}`);
    } finally {
      setApproving(false);
    }
  };

  const handleRejectRecommendation = async (decId: string, fingerprint?: string) => {
    if (!rejectionReasonInput.trim()) {
      setExecutionError('Please provide a specific audit reason for rejecting this adaptation decision.');
      return;
    }
    if (!fingerprint) {
      setExecutionError('Missing evidence fingerprint. Cannot reject recommendation without fingerprint.');
      return;
    }
    setRejecting(true);
    setExecutionError(null);
    try {
      const job = await api.rejectRecommendation(decId, {
        expected_fingerprint: fingerprint,
        rejection_reason: rejectionReasonInput.trim(),
      });
      setExecutionJob(job);
      setShowRejectForm(false);
      setRejectionReasonInput('');
      await loadExecutionPlan(decId);
    } catch (err: any) {
      setExecutionError(`Rejection failed: ${err.message}`);
    } finally {
      setRejecting(false);
    }
  };

  const handleExecutePlanStep = async (execId: string, _stepId: string) => {
    setExecutingJob(true);
    setExecutionError(null);
    try {
      const job = await api.startExecutionJob(execId);
      setExecutionJob(job);
      if (adaptationDecision?.id) {
        await loadExecutionPlan(adaptationDecision.id);
      }
      await loadProjectAndSamples();
    } catch (err: any) {
      setExecutionError(`Step execution failed: ${err.message}`);
    } finally {
      setExecutingJob(false);
    }
  };

  const handleRunAllSteps = async (execId: string) => {
    setExecutingJob(true);
    setExecutionError(null);
    try {
      const job = await api.startExecutionJob(execId);
      setExecutionJob(job);
      if (adaptationDecision?.id) {
        await loadExecutionPlan(adaptationDecision.id);
      }
      await loadProjectAndSamples();
    } catch (err: any) {
      setExecutionError(`Execution pipeline failed: ${err.message}`);
    } finally {
      setExecutingJob(false);
    }
  };

  // Promotion is a separate, explicit step: the backend re-checks validation, fingerprint,
  // champion identity and policy approval, then swaps atomically.
  const handlePromoteCandidate = async (job: any) => {
    if (!promotionReason.trim()) {
      setExecutionError('Provide a promotion reason for the audit trail.');
      return;
    }
    setPromoting(true);
    setExecutionError(null);
    try {
      // Candidates validated before the gate version was recorded used multi_metric_v1
      const version: string = job.execution_metrics?.evaluation_policy_version || 'multi_metric_v1';
      const approved = await api.getApprovedEvaluationPolicies(job.project_id);
      if (!approved.includes(version)) {
        setPolicyApproval({ projectId: job.project_id, version });
        setExecutionError(
          `Promotion requires the evaluation policy "${version}" to be approved for this project (owner/admin). Approve it below, then promote.`
        );
        return;
      }
      const res = await api.promoteCandidate({
        project_id: job.project_id,
        candidate_model_version_id: job.candidate_model_version_id,
        expected_current_champion_version_id: job.source_champion_version_id,
        expected_evidence_fingerprint: job.evidence_fingerprint,
        promotion_reason: promotionReason.trim(),
      });
      setPromotionResult(res);
      setPromotionReason('');
      await loadProjectAndSamples();
    } catch (err: any) {
      setExecutionError(`Promotion failed: ${err.message}`);
    } finally {
      setPromoting(false);
    }
  };

  const handleApproveEvaluationPolicy = async () => {
    if (!policyApproval) return;
    try {
      await api.approveEvaluationPolicy(policyApproval.projectId, policyApproval.version);
      setPolicyApproval(null);
      setExecutionError(null);
    } catch (err: any) {
      setExecutionError(`Policy approval failed: ${err.message}`);
    }
  };

  // Cancelling an execution is confirmed in a dialog (window.confirm is auto-dismissed in embedded browsers)
  const [cancelTarget, setCancelTarget] = useState<string | null>(null);
  const handleRollback = (execId: string) => setCancelTarget(execId);
  const confirmCancelExecution = async () => {
    const execId = cancelTarget;
    setCancelTarget(null);
    if (!execId) return;
    setExecutingJob(true);
    setExecutionError(null);
    try {
      const job = await api.cancelExecutionJob(execId);
      setExecutionJob(job);
      if (adaptationDecision?.id) {
        await loadExecutionPlan(adaptationDecision.id);
      }
      await loadProjectAndSamples();
    } catch (err: any) {
      setExecutionError(`Rollback failed: ${err.message}`);
    } finally {
      setExecutingJob(false);
    }
  };

  const loadDecisionHistory = async (pid: string) => {
    if (!pid) return;
    try {
      const hist = await api.listAdaptationDecisions(pid);
      setDecisionHistory(hist || []);
    } catch (err) {
      console.warn('Could not load adaptation decisions:', err);
      setDecisionHistory([]);
    }
  };

  const evaluateDecisionForRun = async (pid: string, runId: string) => {
    setDecisionLoading(true);
    setDecisionExplanation(null);
    setExecutionPlan(null);
    setExecutionJob(null);
    setPromotionResult(null);
    setExecutionError(null);
    try {
      const dec = await api.evaluateAdaptationDecision({
        project_id: pid,
        monitoring_run_id: runId,
        policy_version: 'v1.0',
        unsupervised_drift_retrain: false,
      });
      setAdaptationDecision(dec);
      await loadDecisionHistory(pid);
      if (dec?.id) {
        await loadExecutionPlan(dec.id);
      }
    } catch (err) {
      console.error('Failed to evaluate adaptation decision:', err);
    } finally {
      setDecisionLoading(false);
    }
  };

  const handleExplainDecision = async (decId: string) => {
    setExplainingDecision(true);
    try {
      const exp = await api.explainAdaptationDecision(decId);
      setDecisionExplanation(exp.explanation);
    } catch (err: any) {
      setDecisionExplanation(`Explanation failed: ${err.message}`);
    } finally {
      setExplainingDecision(false);
    }
  };

  const loadModelHistory = async (targetPid?: string) => {
    const pid = targetPid || activeProjectId || session?.project?.id;
    setHistoryLoading(true);
    try {
      const hist = await api.getModelHistory(undefined, pid);
      setModelHistory(hist || []);
    } catch (err) {
      console.error('Failed to load MLflow model history:', err);
      setModelHistory([]);
    } finally {
      setHistoryLoading(false);
    }
  };

  const loadProjectAndSamples = async (overridePid?: string, autoLoadBaseline = true) => {
    setStatusLoading(true);
    const pid = overridePid || activeProjectId || session?.project?.id;
    try {
      const [status, cat, projs] = await Promise.all([
        api.getProjectStatus(session?.project?.name, pid).catch(() => null),
        api.getSampleDatasets().catch(() => []),
        session ? api.listProjects().catch(() => []) : Promise.resolve([]),
      ]);

      setProjectStatus(status);
      setSamples(cat);
      setUserProjects(projs);

      if (projs.length > 0 && !activeProjectId) {
        setActiveProjectId(pid || projs[0].id);
      }

      loadModelHistory(pid);
      loadDecisionHistory(pid || '');

      if (autoLoadBaseline && !(status && status.has_champion)) {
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

  const handleCreateProject = async () => {
    if (!newProjectName.trim()) return;
    try {
      const created = await api.createProject({ name: newProjectName.trim() });
      onProjectChange?.(created.id, created.name);
      setNewProjectName('');
      setIsCreatingProject(false);
      setActiveProjectId(created.id);
      await loadProjectAndSamples(created.id);
    } catch (err: any) {
      setPipelineError(`Failed to create project: ${err.message}`);
    }
  };

  const handleSwitchProject = async (pid: string) => {
    setActiveProjectId(pid);
    onProjectChange?.(pid, userProjects.find((p) => String(p.id) === String(pid))?.name);
    setDatasetPreview(null);
    setPipelineResult(null);
    setDriftResult(null);
    setAdaptationDecision(null);
    setDecisionExplanation(null);
    setDecisionHistory([]);
    setModelHistory([]);
    setWizardStep(1);
    await loadProjectAndSamples(pid);
  };

  useEffect(() => {
    if (session?.project?.id) {
      setActiveProjectId(session.project.id);
    }
    loadProjectAndSamples();
  }, [session]);

  // The champion's exact training data (from project status). Monitoring it against itself is meaningless.
  const championReference: { type?: string; sample_id?: string; path?: string } = projectStatus?.reference_source || {};
  const pairedDriftBatches = samples.filter(
    (c) => c.batch_type === 'drifted' && championReference.type === 'sample' && c.baseline_pair_id === championReference.sample_id,
  );
  const fileName = (p?: string) => (p || '').split('/').pop() || '';
  const batchIsTrainingData = !!datasetPreview && (
    (championReference.type === 'sample' && datasetPreview.source_type === 'sample' && datasetPreview.dataset_id === championReference.sample_id) ||
    (championReference.type === 'upload' && datasetPreview.source_type === 'upload' && !!championReference.path &&
      fileName(datasetPreview.dataset_id) === fileName(championReference.path))
  );

  const openDriftMode = () => {
    setActiveMode('drift_monitoring');
    setPipelineResult(null);
    setDriftResult(null);
    setAdaptationDecision(null);
    setDatasetPreview(null);
    setSelectedSampleId('');
    if (pairedDriftBatches.length === 1) loadSample(pairedDriftBatches[0].id);
  };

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

  const handleSelectCurated = async (item: typeof curatedBenchmarks[0]) => {
    setSelectedSampleId(item.id);
    await loadSample(item.id);
    setTargetColumn(item.target);
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setPipelineResult(null);
    setDriftResult(null);
    setSelectedSampleId('');
    try {
      const prev = await api.uploadDataset(file, activeProjectId || session?.project?.id);
      setDatasetPreview(prev);
      setTargetColumn(prev.recommended_target || prev.columns[prev.columns.length - 1].name);
      await loadProjectAndSamples(undefined, false);
    } catch (err: any) {
      setPipelineError(`Upload failed: ${err.message}`);
    } finally {
      setUploading(false);
    }
  };

  // 1. Run Cold-Start Baseline Training Pipeline
  const handleRunColdStartPipeline = async () => {
    if (!datasetPreview || !targetColumn) {
      setPipelineError('Please select a dataset and a valid target feature.');
      return;
    }

    setRunning(true);
    setWizardStep(4);
    setPipelineError(null);
    setPipelineResult(null);
    setDriftResult(null);
    setTrainingLogs([
      `[00:00.08] Initializing supervised AutoML pipeline for ${datasetPreview.dataset_name}...`,
      `[00:00.25] Validating schema: ${datasetPreview.column_count} features, target column "${targetColumn}".`,
      `[00:00.58] Applying ${missingStrategy} imputation and StandardScaling...`,
      `[00:00.95] Splitting dataset: ${(100 - testSize * 100).toFixed(0)}% train, ${(testSize * 100).toFixed(0)}% holdout test (seed ${seed}).`,
      ...(tuneHyperparams ? [`[00:01.10] Grid search: ${cvFolds}-fold stratified cross-validation on the training split (macro-F1)...`] : []),
      `[00:01.40] Fitting ${selectedModel.replace(/_/g, ' ')} and evaluating on the holdout split...`,
    ]);

    const effProjectId = activeProjectId || session?.project?.id;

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
        tune_hyperparameters: tuneHyperparams,
        cv_folds: cvFolds,
        user_id: session?.user?.id,
        project_name: session?.project?.name,
        project_id: effProjectId,
      });

      setPipelineResult(res);
      setTrainingLogs((prev) => [
        ...prev,
        `[00:02.85] Evaluation complete! Holdout Accuracy: ${(res.metrics.accuracy * 100).toFixed(1)}%, Macro-F1: ${res.metrics.macro_f1.toFixed(4)}.`,
        `[00:03.10] Logged model artifact to MLflow: ${res.mlflow_run_id || 'run_active'}.`,
        `[00:03.22] Pipeline execution finished with status SUCCESS.`,
      ]);
      setWizardStep(5);
      await loadProjectAndSamples();
    } catch (err: any) {
      setPipelineError(err.message || 'AutoML baseline execution failed.');
      setTrainingLogs((prev) => [
        ...prev,
        `[ERROR] Pipeline execution failed: ${err.message || 'AutoML baseline execution failed.'}`,
      ]);
    } finally {
      setRunning(false);
    }
  };

  // 2. Run AMDA Continuous Drift Detection & Adaptation Pipeline
  const handleRunDriftPipeline = async () => {
    if (!datasetPreview) {
      setPipelineError('Please upload or select a streaming batch dataset.');
      return;
    }

    const targetPid = activeProjectId || projectStatus?.project_id || session?.project?.id;
    setRunning(true);
    setPipelineError(null);
    setDriftResult(null);
    setPipelineResult(null);

    try {
      const res = await api.runDriftPipeline({
        project_id: targetPid,
        project_name: projectStatus?.project_name || session?.project?.name,
        dataset_id: datasetPreview.source_type === 'upload' ? datasetPreview.dataset_id : undefined,
        sample_id: datasetPreview.source_type === 'sample' ? datasetPreview.dataset_id : undefined,
        target_column: targetColumn || 'churn',
        has_labels: true,
      });

      if (activeProjectId && targetPid && targetPid !== activeProjectId) {
        return;
      }

      setDriftResult(res);
      if (res.monitoring_run_id) {
        evaluateDecisionForRun(targetPid, res.monitoring_run_id);
      }
      loadProjectAndSamples();
    } catch (err: any) {
      if (activeProjectId && targetPid && targetPid !== activeProjectId) return;
      setPipelineError(err.message || 'AMDA drift monitoring execution failed.');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      {/* Top Workspace Header */}
      <div className="card bg-[#0e1422] border border-white/[0.08] p-6 rounded-2xl shadow-xl">
        <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-2.5">
              {session ? (
                <div className="flex items-center gap-2">
                  {userProjects.length > 0 ? (
                    <label className="amda-select-wrap">
                    <span className="sr-only">Project</span>
                    <select
                      value={activeProjectId}
                      onChange={(e) => handleSwitchProject(e.target.value)}
                      className="amda-select"
                    >
                      {userProjects.map((p) => (
                        <option key={p.id} value={p.id} className="bg-[#111728] text-white">
                          {p.name}
                        </option>
                      ))}
                    </select>
                    <ChevronDown size={12} className="amda-select-caret" aria-hidden="true" />
                    </label>
                  ) : (
                    <span className="badge badge-blue text-xs font-mono py-1 px-2.5">
                      {session.project.name}
                    </span>
                  )}
                  <button
                    onClick={() => setIsCreatingProject(!isCreatingProject)}
                    className="p-1 rounded-lg bg-white/5 border border-white/10 text-text-muted hover:text-text hover:border-indigo-500/40 transition text-xs font-semibold px-2 flex items-center gap-1"
                    title="Create New Project"
                  >
                    <span>+ New</span>
                  </button>
                </div>
              ) : (
                <button
                  onClick={onOpenAuth}
                  className="badge badge-purple text-xs py-1 px-2.5 hover:underline cursor-pointer"
                >
                  Sign In / Register Account
                </button>
              )}

              {projectStatus?.has_champion ? (
                <span className="badge badge-green text-xs font-semibold py-1 px-2.5 flex items-center gap-1.5">
                  <Award size={13} /> Active Champion: {projectStatus.champion_model.name} (v{projectStatus.champion_model.version_number})
                </span>
              ) : (
                <span className="badge badge-purple text-xs font-semibold py-1 px-2.5 flex items-center gap-1.5">
                  <Sparkles size={13} /> Ready: Configure Dataset & Baseline
                </span>
              )}
            </div>

            {isCreatingProject && (
              <div className="flex items-center gap-2 mb-3 p-2 bg-[#111728] border border-indigo-500/30 rounded-xl max-w-md">
                <input
                  type="text"
                  placeholder="New Project Name..."
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  className="bg-transparent border border-white/10 px-2.5 py-1 text-xs rounded-lg text-white flex-1 outline-none focus:border-indigo-500"
                />
                <button
                  onClick={handleCreateProject}
                  disabled={!newProjectName.trim()}
                  className="px-3 py-1 bg-indigo-600 hover:bg-indigo-500 text-white font-semibold text-xs rounded-lg disabled:opacity-50"
                >
                  Create
                </button>
                <button
                  onClick={() => setIsCreatingProject(false)}
                  className="px-2 py-1 text-xs text-text-muted hover:text-white"
                >
                  Cancel
                </button>
              </div>
            )}

            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-400 flex items-center justify-center font-bold flex-shrink-0">
                <Bot size={22} />
              </div>
              <div>
                <h1 className="text-xl font-bold text-white tracking-tight">AutoML Studio</h1>
                <p className="text-xs text-text-muted leading-relaxed">
                  {activeMode === 'cold_start'
                    ? 'Supervised training pipeline with automated preprocessing, model evaluation, and MLflow registry.'
                    : 'Continuous drift monitoring, Algorithm 1 adaptation decider, and holdout gain verification (+0.0100).'}
                </p>
              </div>
            </div>
          </div>

          {/* Mode Switcher Toggle */}
          <div className="flex items-center gap-1.5 bg-black/40 p-1.5 rounded-xl border border-white/10 flex-shrink-0">
            <button
              onClick={() => {
                setActiveMode('cold_start');
                setPipelineResult(null);
                setDriftResult(null);
                setWizardStep(1);
                const baselineSample = samples.find((c: any) => c.batch_type === 'baseline') || samples[0];
                if (baselineSample) loadSample(baselineSample.id);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 ${
                activeMode === 'cold_start'
                  ? 'bg-indigo-600 text-white shadow-sm'
                  : 'text-text-secondary hover:text-white hover:bg-white/5'
              }`}
            >
              <Bot size={13} />
              <span>1. Train Baseline</span>
            </button>

            <button
              onClick={openDriftMode}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 ${
                activeMode === 'drift_monitoring'
                  ? 'bg-emerald-600 text-white shadow-sm'
                  : 'text-text-secondary hover:text-white hover:bg-white/5'
              }`}
            >
              <Zap size={13} />
              <span>2. Continuous Drift</span>
            </button>
          </div>
        </div>

        {/* 5-Step Stepper Navigation Bar */}
        {pipelineError && (
          <div className="amda-state amda-state--error" role="alert">
            <div className="amda-state-title">{pipelineError}</div>
            <button type="button" className="amda-button" onClick={() => setPipelineError(null)}>Dismiss</button>
          </div>
        )}
        <ConfirmDialog
          open={cancelTarget !== null}
          title="Cancel this execution?"
          body="The execution stops and is recorded as CANCELLED. You can approve the decision again to start a new attempt."
          confirmLabel="Cancel execution"
          danger
          onConfirm={confirmCancelExecution}
          onCancel={() => setCancelTarget(null)}
        />
        {activeMode === 'cold_start' && (
          <div className="flex items-center justify-between overflow-x-auto pt-5 mt-5 border-t border-white/[0.06] text-xs">
            {[
              { num: 1, title: 'Dataset', desc: 'Select or upload' },
              { num: 2, title: 'Target & Task', desc: 'Define problem' },
              { num: 3, title: 'Training Config', desc: 'Models & tuning' },
              { num: 4, title: 'Training', desc: 'Model fit & logs' },
              { num: 5, title: 'Results', desc: 'Metrics & champion' },
            ].map((step, idx) => {
              const isCompleted = wizardStep > step.num || (step.num === 1 && datasetPreview) || (step.num === 5 && pipelineResult);
              const isActive = wizardStep === step.num;
              return (
                <React.Fragment key={step.num}>
                  <div
                    onClick={() => {
                      if (isCompleted || step.num < wizardStep) {
                        setWizardStep(step.num);
                      }
                    }}
                    className={`flex items-center gap-2.5 cursor-pointer select-none transition ${
                      isActive ? 'opacity-100' : isCompleted ? 'opacity-85' : 'opacity-40'
                    }`}
                  >
                    <div
                      className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold transition ${
                        isActive
                          ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/40 ring-2 ring-indigo-400/40'
                          : isCompleted
                          ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                          : 'bg-white/[0.04] text-text-muted border border-white/10'
                      }`}
                    >
                      {isCompleted && !isActive ? '✓' : step.num}
                    </div>
                    <div className="hidden sm:block">
                      <div className={`text-xs font-semibold ${isActive ? 'text-white' : 'text-text-secondary'}`}>
                        {step.num}. {step.title}
                      </div>
                      <div className="text-[10px] text-text-muted">{step.desc}</div>
                    </div>
                  </div>
                  {idx < 4 && (
                    <div
                      className={`flex-1 h-[2px] mx-2 sm:mx-4 transition ${
                        wizardStep > step.num ? 'bg-indigo-600' : 'bg-white/[0.07]'
                      }`}
                    />
                  )}
                </React.Fragment>
              );
            })}
          </div>
        )}
      </div>

      {/* COLD START WORKFLOW STEPPER CONTENT */}
      {activeMode === 'cold_start' && (
        <div className="space-y-6">
          {/* STEP 1: Choose a Dataset */}
          {wizardStep === 1 && (
            <div className="space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-bold text-white tracking-tight">Choose a Dataset</h2>
                  <p className="text-xs text-text-muted mt-0.5">
                    Select a curated benchmark dataset or upload your own CSV file.
                  </p>
                </div>

                {/* Subtabs: Curated Datasets | Upload Custom */}
                <div className="flex items-center gap-1.5 p-1 rounded-xl bg-white/[0.03] border border-white/10 w-fit">
                  <button
                    onClick={() => setDatasetTab('curated')}
                    className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                      datasetTab === 'curated'
                        ? 'bg-indigo-600 text-white shadow-sm'
                        : 'text-text-muted hover:text-white'
                    }`}
                  >
                    Curated Datasets
                  </button>
                  <button
                    onClick={() => setDatasetTab('custom')}
                    className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
                      datasetTab === 'custom'
                        ? 'bg-indigo-600 text-white shadow-sm'
                        : 'text-text-muted hover:text-white'
                    }`}
                  >
                    Upload Custom
                  </button>
                </div>
              </div>

              {datasetTab === 'curated' ? (
                <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                  {/* Curated sample cards from the backend catalogue (8 cols) */}
                  <div className="lg:col-span-8 grid grid-cols-1 md:grid-cols-2 gap-4">
                    {curatedBenchmarks.map((item) => {
                      const isSelected = selectedSampleId === item.id;
                      return (
                        <div
                          key={item.id}
                          onClick={() => handleSelectCurated(item)}
                          className={`card p-4 rounded-2xl cursor-pointer transition flex flex-col justify-between border ${
                            isSelected
                              ? 'bg-[#12182c] border-indigo-500 shadow-lg shadow-indigo-500/10'
                              : 'bg-[#0d1220] border-white/[0.07] hover:border-white/20'
                          }`}
                        >
                          <div>
                            <div className="flex items-center justify-between gap-2 mb-2">
                              <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-md border ${item.domainColor}`}>
                                {item.domain}
                              </span>
                              {isSelected && (
                                <span className="flex items-center gap-1 text-[11px] font-bold text-indigo-400">
                                  <CheckCircle2 size={13} /> Selected
                                </span>
                              )}
                            </div>
                            <h3 className="font-bold text-white text-sm mb-1">{item.name}</h3>
                            <p className="text-xs text-text-muted line-clamp-2 leading-relaxed mb-3">
                              {item.desc}
                            </p>
                          </div>

                          <div>
                            <div className="flex items-center justify-between text-[11px] font-mono text-text-muted py-2 border-t border-white/[0.05] mb-3">
                              <span>{item.rows.toLocaleString()} rows • {item.cols} features</span>
                              <span className="text-text-secondary capitalize">{item.task}</span>
                            </div>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleSelectCurated(item);
                              }}
                              className={`w-full py-1.5 rounded-xl text-xs font-semibold transition ${
                                isSelected
                                  ? 'bg-indigo-600 text-white shadow-sm'
                                  : 'bg-white/[0.04] text-text-secondary hover:text-white hover:bg-white/[0.08] border border-white/10'
                              }`}
                            >
                              {isSelected ? 'Selected' : 'Select'}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Selected Dataset Summary Card (4 cols) */}
                  <div className="lg:col-span-4">
                    <div className="card p-5 rounded-2xl bg-[#0e1424] border border-white/10 space-y-4 sticky top-6">
                      <div className="flex items-center justify-between border-b border-white/[0.07] pb-3">
                        <span className="text-xs font-bold uppercase tracking-wider text-text-muted">
                          Selected Dataset
                        </span>
                        <span className="status-dot status-dot-emerald" />
                      </div>

                      {datasetPreview ? (
                        <div className="space-y-4">
                          <div>
                            <h3 className="text-base font-bold text-white">{datasetPreview.dataset_name}</h3>
                            <div className="text-xs text-text-muted mt-0.5">Ready for supervised AutoML training</div>
                          </div>

                          <div className="space-y-2 p-3 rounded-xl bg-black/30 border border-white/[0.05] text-xs">
                            <div className="flex justify-between">
                              <span className="text-text-muted">Row Count:</span>
                              <span className="font-mono text-white font-semibold">{datasetPreview.row_count.toLocaleString()}</span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-text-muted">Columns (incl. target):</span>
                              <span className="font-mono text-white font-semibold">{datasetPreview.column_count}</span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-text-muted">Target Column:</span>
                              <span className="font-mono text-indigo-400 font-semibold">{targetColumn || datasetPreview.recommended_target}</span>
                            </div>
                            <div className="flex justify-between">
                              <span className="text-text-muted">Task Type:</span>
                              <span className="text-emerald-400 font-semibold">Classification</span>
                            </div>
                          </div>

                          <button
                            onClick={() => setWizardStep(2)}
                            className="btn btn-primary w-full py-2.5 text-xs font-bold flex items-center justify-center gap-2"
                          >
                            <span>Continue to Target & Task</span>
                            <ArrowRight size={14} />
                          </button>
                        </div>
                      ) : (
                        <div className="text-center py-6 text-xs text-text-muted">
                          Please pick a dataset card on the left to inspect and continue.
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ) : (
                /* Custom Upload Zone */
                <div className="card p-8 rounded-2xl bg-[#0d1220] border border-white/[0.08] text-center max-w-2xl mx-auto space-y-4">
                  <input
                    type="file"
                    accept=".csv"
                    id="custom-csv-upload"
                    className="hidden"
                    onChange={handleFileUpload}
                  />
                  <label htmlFor="custom-csv-upload" className="cursor-pointer block space-y-3">
                    <div className="w-14 h-14 rounded-2xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center mx-auto hover:scale-105 transition">
                      <UploadCloud size={28} />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-white">
                        {uploading ? 'Analyzing CSV Schema & Data Types...' : 'Upload your custom dataset'}
                      </h3>
                      <p className="text-xs text-text-muted mt-1">
                        Drag & drop or <span className="text-indigo-400 font-semibold underline underline-offset-2">Browse Files</span>
                      </p>
                    </div>
                    <p className="text-[11px] text-text-muted">
                      Supported format: CSV • Max size: 50 MB
                    </p>
                  </label>

                  {datasetPreview && (
                    <div className="pt-4 border-t border-white/[0.06] flex items-center justify-between">
                      <span className="text-xs text-emerald-400 font-semibold">
                        ✓ Loaded: {datasetPreview.dataset_name} ({datasetPreview.row_count} rows)
                      </span>
                      <button
                        onClick={() => setWizardStep(2)}
                        className="btn btn-primary text-xs px-4 py-2 flex items-center gap-1.5"
                      >
                        <span>Continue →</span>
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Dataset Preview (First 5 Rows) Table */}
              {datasetPreview && (
                <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <FileSpreadsheet size={16} className="text-indigo-400" />
                      <span className="text-xs font-bold text-white uppercase tracking-wider">
                        Dataset Preview (First 5 Rows)
                      </span>
                    </div>
                    <span className="text-xs font-mono text-text-muted">
                      Showing 5 of {datasetPreview.row_count.toLocaleString()} rows
                    </span>
                  </div>

                  <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
                    <table className="w-full text-left text-xs border-collapse">
                      <thead>
                        <tr className="bg-[#121728] border-b border-white/[0.08] text-[11px] font-mono text-text-muted">
                          {datasetPreview.columns.map((c) => (
                            <th key={c.name} className="py-2.5 px-3 whitespace-nowrap">
                              <div className="font-semibold text-white">{c.name}</div>
                              <div className="text-[9px] text-text-muted font-normal lowercase">{c.dtype}</div>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.04]">
                        {datasetPreview.preview_rows.map((row, idx) => (
                          <tr key={idx} className="hover:bg-white/[0.02] text-[11px] font-mono">
                            {datasetPreview.columns.map((c) => {
                              const val = row[c.name];
                              const isNull = val === null || val === undefined || val === '';
                              return (
                                <td key={c.name} className="py-2 px-3 text-text-secondary whitespace-nowrap">
                                  {isNull ? <span className="text-text-muted">—</span> : String(val)}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* STEP 2: Target & Task */}
          {wizardStep === 2 && (
            <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-6">
              <div className="flex items-center justify-between border-b border-white/[0.07] pb-4">
                <div>
                  <h2 className="text-lg font-bold text-white tracking-tight">Target Feature & Problem Framing</h2>
                  <p className="text-xs text-text-muted mt-0.5">
                    Select the prediction objective, task classification type, and missing-value imputation strategy.
                  </p>
                </div>
                <span className="badge badge-purple text-xs font-mono">
                  Step 2 of 5
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                      Target Column (Prediction Label) *
                    </label>
                    <select
                      value={targetColumn}
                      onChange={(e) => setTargetColumn(e.target.value)}
                      className="w-full bg-[#111728] border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-white font-mono outline-none focus:border-indigo-500 transition"
                    >
                      {datasetPreview?.columns.map((c) => (
                        <option key={c.name} value={c.name} className="bg-[#111728] text-white">
                          {c.name} ({c.dtype}, {c.unique_count} distinct values)
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                      Task Type
                    </label>
                    <div className="w-full bg-[#111728] border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-text-secondary">
                      Classification. Binary or multi-class is inferred from the target's distinct values; regression is not supported.
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                      Missing Value Strategy *
                    </label>
                    <select
                      value={missingStrategy}
                      onChange={(e) => setMissingStrategy(e.target.value)}
                      className="w-full bg-[#111728] border border-white/10 rounded-xl px-3.5 py-2.5 text-xs text-white outline-none focus:border-indigo-500 transition"
                    >
                      <option value="median">Median Imputation (Preserves distribution medians)</option>
                      <option value="mean">Mean Imputation (Arithmetic mean)</option>
                      <option value="most_frequent">Mode Imputation (Most frequent categorical class)</option>
                    </select>
                  </div>
                </div>

                <div className="space-y-2">
                  <label className="block text-xs font-semibold text-text-secondary mb-1.5">
                    Feature Attribute Summary ({datasetPreview?.columns.length || 0} features)
                  </label>
                  <div className="p-3.5 rounded-xl bg-black/30 border border-white/[0.05] max-h-56 overflow-y-auto space-y-2">
                    {datasetPreview?.columns.map((c) => {
                      const isTarget = c.name === targetColumn;
                      return (
                        <div key={c.name} className="flex items-center justify-between text-xs py-1 border-b border-white/[0.03]">
                          <div className="flex items-center gap-2">
                            <span className={`font-mono ${isTarget ? 'text-indigo-400 font-bold' : 'text-white'}`}>
                              {c.name}
                            </span>
                            {isTarget && (
                              <span className="badge badge-purple text-[9px] py-0 px-1.5">TARGET</span>
                            )}
                          </div>
                          <div className="flex items-center gap-3 text-[11px] font-mono text-text-muted">
                            <span className="capitalize">{c.dtype}</span>
                            <span>{c.missing_count > 0 ? `${c.missing_count} nulls` : '0 nulls'}</span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between pt-4 border-t border-white/[0.07]">
                <button
                  onClick={() => setWizardStep(1)}
                  className="btn btn-secondary text-xs px-4 py-2 flex items-center gap-1.5"
                >
                  <span>← Back to Datasets</span>
                </button>

                <button
                  onClick={() => setWizardStep(3)}
                  className="btn btn-primary text-xs px-5 py-2 flex items-center gap-1.5"
                >
                  <span>Continue to Training Config</span>
                  <ArrowRight size={14} />
                </button>
              </div>
            </div>
          )}

          {/* STEP 3: Training Config */}
          {wizardStep === 3 && (
            <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-6">
              <div className="flex items-center justify-between border-b border-white/[0.07] pb-4">
                <div>
                  <h2 className="text-lg font-bold text-white tracking-tight">Training Configuration</h2>
                  <p className="text-xs text-text-muted mt-0.5">
                    Select the algorithm, holdout split and random seed.
                  </p>
                </div>
                <span className="badge badge-purple text-xs font-mono">
                  Step 3 of 5
                </span>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <div className="lg:col-span-7 space-y-3">
                  <label className="block text-xs font-bold uppercase tracking-wider text-text-secondary">
                    Supervised ML Algorithm (one model per run)
                  </label>

                  <div className="space-y-2.5">
                    {[
                      {
                        id: 'random_forest',
                        name: 'Random Forest Classifier',
                        desc: 'Ensemble of 100 decision trees with feature bagging. Highly robust to tabular noise.',
                        badge: 'Robust Baseline',
                      },
                      {
                        id: 'gradient_boosting',
                        name: 'Gradient Boosting Classifier',
                        desc: 'Sequentially boosted shallow trees optimizing log-loss. High predictive accuracy.',
                        badge: 'High Accuracy',
                      },
                      {
                        id: 'logistic_regression',
                        name: 'Logistic Regression',
                        desc: 'Fast convex linear classifier with L2 weight regularization.',
                        badge: 'Linear Baseline',
                      },
                      {
                        id: 'decision_tree',
                        name: 'Decision Tree Classifier',
                        desc: 'Single interpretable decision tree with Gini impurity splitting.',
                        badge: 'Interpretable',
                      },
                    ].map((algo) => {
                      const isChecked = selectedModel === algo.id;
                      return (
                        <div
                          key={algo.id}
                          onClick={() => setSelectedModel(algo.id)}
                          className={`p-3.5 rounded-xl border cursor-pointer transition flex items-start gap-3 ${
                            isChecked
                              ? 'border-indigo-500 bg-[#12182c]'
                              : 'border-white/[0.06] bg-black/20 hover:border-white/10'
                          }`}
                        >
                          <input
                            type="radio"
                            name="automl-algorithm"
                            checked={isChecked}
                            onChange={() => setSelectedModel(algo.id)}
                            className="mt-0.5 rounded border-white/20 text-indigo-600 focus:ring-0 cursor-pointer"
                          />
                          <div className="flex-1">
                            <div className="flex items-center justify-between">
                              <span className="text-xs font-bold text-white">{algo.name}</span>
                              <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-white/[0.04] border border-white/[0.08] text-text-muted">
                                {algo.badge}
                              </span>
                            </div>
                            <p className="text-[11px] text-text-muted mt-0.5 leading-relaxed">
                              {algo.desc}
                            </p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <div className="lg:col-span-5 space-y-4">
                  <label className="block text-xs font-bold uppercase tracking-wider text-text-secondary">
                    Validation & Tuning Settings
                  </label>

                  <div className="card p-4 rounded-xl bg-black/30 border border-white/[0.06] space-y-4">
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-text-secondary">Holdout Test Split</span>
                        <span className="font-mono text-indigo-400 font-bold">{(testSize * 100).toFixed(0)}% Test / {(100 - testSize * 100).toFixed(0)}% Train</span>
                      </div>
                      <input
                        type="range"
                        min="0.1"
                        max="0.4"
                        step="0.05"
                        value={testSize}
                        onChange={(e) => setTestSize(parseFloat(e.target.value))}
                        className="w-full accent-indigo-500 cursor-pointer"
                      />
                    </div>

                    <div>
                      <label className="block text-xs font-semibold text-text-secondary mb-1">
                        Random Seed (Deterministic)
                      </label>
                      <input
                        type="number"
                        value={seed}
                        onChange={(e) => setSeed(parseInt(e.target.value) || 42)}
                        className="w-full bg-[#111728] border border-white/10 rounded-xl px-3 py-1.5 text-xs text-white font-mono outline-none focus:border-indigo-500 transition"
                      />
                    </div>

                    <div className="space-y-2">
                      <label className="flex items-center gap-2 text-xs font-semibold text-text-secondary cursor-pointer">
                        <input
                          type="checkbox"
                          checked={tuneHyperparams}
                          onChange={(e) => setTuneHyperparams(e.target.checked)}
                          className="accent-indigo-500"
                        />
                        Tune hyperparameters with cross-validation
                      </label>
                      {tuneHyperparams && (
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-text-secondary">Stratified folds (k)</span>
                          <select
                            value={cvFolds}
                            onChange={(e) => setCvFolds(parseInt(e.target.value))}
                            className="bg-[#111728] border border-white/10 rounded-lg px-2 py-1 text-xs text-white font-mono outline-none focus:border-indigo-500"
                          >
                            {[3, 5, 10].map((k) => <option key={k} value={k}>{k}</option>)}
                          </select>
                        </div>
                      )}
                    </div>

                    <p className="text-[11px] text-text-muted leading-relaxed">
                      {tuneHyperparams
                        ? `A grid search scores each setting by macro-F1 with ${cvFolds}-fold stratified cross-validation on the training split only (preprocessing is refitted inside every fold); the best setting is then trained and evaluated once on the untouched holdout.`
                        : 'Default hyperparameters; evaluation uses a single stratified holdout split.'}
                    </p>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between pt-4 border-t border-white/[0.07]">
                <button
                  onClick={() => setWizardStep(2)}
                  className="btn btn-secondary text-xs px-4 py-2 flex items-center gap-1.5"
                >
                  <span>← Back to Target & Task</span>
                </button>

                <button
                  onClick={handleRunColdStartPipeline}
                  disabled={running || !datasetPreview || !targetColumn}
                  className="btn btn-primary text-xs px-6 py-2.5 flex items-center gap-2 font-bold shadow-lg shadow-indigo-600/30"
                >
                  <Play size={14} fill="currentColor" />
                  <span>Start AutoML Training</span>
                </button>
              </div>
            </div>
          )}

          {/* STEP 4: Training Pipeline Execution */}
          {wizardStep === 4 && (
            <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-6 max-w-4xl mx-auto">
              <div className="flex items-center justify-between border-b border-white/[0.07] pb-4">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-400 flex items-center justify-center">
                    <Loader2 size={20} className="animate-spin" />
                  </div>
                  <div>
                    <h2 className="text-lg font-bold text-white tracking-tight">AutoML Pipeline Executing</h2>
                    <p className="text-xs text-text-muted mt-0.5">
                      Preprocessing dataset, fitting supervised models, and evaluating holdout test metrics...
                    </p>
                  </div>
                </div>
                <span className="badge badge-purple text-xs font-mono">
                  Step 4 of 5
                </span>
              </div>

              <div className="space-y-4">
                <div className="w-full bg-white/[0.04] rounded-full h-2.5 overflow-hidden border border-white/10">
                  <div className="bg-gradient-to-r from-indigo-500 via-purple-500 to-emerald-400 h-2.5 rounded-full animate-pulse w-4/5 transition-all duration-500" />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                  <div className="p-3 rounded-xl bg-black/30 border border-white/[0.05] flex items-center gap-2.5">
                    <CheckCircle2 size={16} className="text-emerald-400 shrink-0" />
                    <span>1. Schema & Imputation</span>
                  </div>
                  <div className="p-3 rounded-xl bg-black/30 border border-indigo-500/30 flex items-center gap-2.5">
                    <Loader2 size={16} className="animate-spin text-indigo-400 shrink-0" />
                    <span>2. Model Optimization</span>
                  </div>
                  <div className="p-3 rounded-xl bg-black/30 border border-white/[0.05] flex items-center gap-2.5 text-text-muted">
                    <span className="w-4 h-4 rounded-full border border-white/20 flex items-center justify-center text-[10px]">3</span>
                    <span>3. MLflow Registration</span>
                  </div>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-[#090d16] border border-white/10 font-mono text-xs space-y-1.5 max-h-64 overflow-y-auto">
                <div className="text-text-muted text-[11px] pb-1 border-b border-white/[0.06] flex items-center justify-between">
                  <span>Execution Terminal</span>
                  <span className="text-emerald-400">● Live Session</span>
                </div>
                {trainingLogs.map((log, idx) => (
                  <div key={idx} className="text-text-secondary text-[11px] leading-relaxed">
                    {log}
                  </div>
                ))}
                {running && (
                  <div className="flex items-center gap-2 text-indigo-400 text-[11px]">
                    <span className="animate-pulse">▶</span>
                    <span>Running autonomous optimization agents...</span>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* STEP 5: Results & Champion Promotion */}
          {wizardStep === 5 && pipelineResult && (
            <div className="space-y-6">
              {/* Champion Highlight Card */}
              <div className="card p-6 rounded-2xl bg-gradient-to-r from-[#111936] via-[#0d1428] to-[#0a0f1d] border border-indigo-500/30 flex flex-col md:flex-row justify-between items-start md:items-center gap-6">
                <div className="flex items-center gap-4">
                  <div className="w-14 h-14 rounded-2xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-400 flex items-center justify-center font-bold">
                    <Award size={32} />
                  </div>
                  <div>
                    <div className="flex items-center gap-2 mb-1">
                      <span className="badge badge-purple text-[10px] font-mono font-bold">
                        NEW EVALUATION LEADER
                      </span>
                      <span className="badge badge-green text-[10px] font-mono">
                        Run ID: {(pipelineResult.persisted_ids?.model_version_id || pipelineResult.persisted_ids?.run_id || 'active').slice(0, 8)}...
                      </span>
                    </div>
                    <h2 className="text-xl font-bold text-white tracking-tight">{pipelineResult.model_type}</h2>
                    <p className="text-xs text-text-muted mt-0.5">
                      Trained on {datasetPreview?.dataset_name || 'dataset'} with seed {seed} • Holdout N={pipelineResult.metrics.test_samples}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <button
                    onClick={() => setWizardStep(1)}
                    className="btn btn-secondary text-xs px-4 py-2"
                  >
                    Train Another Model
                  </button>
                  <button
                    onClick={openDriftMode}
                    className="btn btn-primary text-xs px-5 py-2 flex items-center gap-1.5"
                  >
                    <Activity size={14} />
                    <span>Go to Drift Monitor</span>
                  </button>
                </div>
              </div>

              {/* Registration outcome (decision U10): bootstrap gate or candidate evaluation, from the backend */}
              {pipelineResult.champion_status && (() => {
                const status: string = pipelineResult.champion_status;
                const gate = pipelineResult.bootstrap_gate;
                const ev = pipelineResult.candidate_evaluation;
                const good = status === 'CHAMPION_BOOTSTRAPPED' || status === 'CANDIDATE_VALIDATED';
                const label: Record<string, string> = {
                  CHAMPION_BOOTSTRAPPED: 'Registered as the project champion (passed bootstrap gate)',
                  BOOTSTRAP_REJECTED: 'Not registered: failed the bootstrap gate (does not beat the majority-class baseline)',
                  CANDIDATE_VALIDATED: 'Candidate passed the promotion gate against the current champion. Promotion is a separate step.',
                  CANDIDATE_REJECTED: 'Candidate rejected by the promotion gate. The current champion is unchanged.',
                  CANDIDATE_INCOMPATIBLE: 'Candidate cannot be compared: feature schema or classes differ from the champion.',
                };
                return (
                  <div className={`p-4 rounded-xl border text-xs space-y-2 ${good ? 'bg-emerald-500/[0.05] border-emerald-500/25' : 'bg-amber-500/[0.05] border-amber-500/25'}`}>
                    <div className={`font-bold ${good ? 'text-emerald-300' : 'text-amber-200'}`}>{label[status] || status}</div>
                    {gate && typeof gate.model_macro_f1 === 'number' && (
                      <div className="text-text-muted font-mono">
                        Macro-F1 {gate.model_macro_f1.toFixed(4)} vs majority baseline {gate.baseline_macro_f1.toFixed(4)} · 95% CI of gain [
                        {gate.ci_lower.toFixed(4)}, {gate.ci_upper.toFixed(4)}]
                      </div>
                    )}
                    {Array.isArray(gate?.rejection_reasons) && gate.rejection_reasons.length > 0 && (
                      <ul className="list-disc pl-5 text-text-muted">{gate.rejection_reasons.map((r: string) => <li key={r}>{r}</li>)}</ul>
                    )}
                    {ev && Array.isArray(ev.rejection_reasons) && ev.rejection_reasons.length > 0 && (
                      <ul className="list-disc pl-5 text-text-muted">{ev.rejection_reasons.map((r: string) => <li key={r}>{r}</li>)}</ul>
                    )}
                    {status === 'CANDIDATE_VALIDATED' && ev && !promotionResult && (
                      <div className="flex flex-col sm:flex-row gap-2 pt-1">
                        <input
                          value={promotionReason}
                          onChange={(e) => setPromotionReason(e.target.value)}
                          placeholder="Promotion reason (recorded in audit trail)"
                          className="flex-1 bg-black/30 border border-white/10 rounded-lg px-2 py-1.5 text-xs text-white outline-none focus:border-emerald-400"
                        />
                        <button
                          className="btn btn-primary text-xs px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500"
                          disabled={promoting}
                          onClick={() => handlePromoteCandidate(ev)}
                        >
                          {promoting ? 'Promoting...' : 'Promote to champion'}
                        </button>
                      </div>
                    )}
                    {promotionResult && <div className="text-emerald-400">Promoted at {promotionResult.promoted_at}</div>}
                    {executionError && <div className="text-rose-300">{executionError}</div>}
                  </div>
                );
              })()}

              {/* Cross-validated hyperparameter tuning (training split only) */}
              {pipelineResult.hyperparameter_tuning?.tuned && (() => {
                const t = pipelineResult.hyperparameter_tuning;
                const fmt = (v: any) => (v === null ? 'None' : String(v));
                return (
                  <div className="p-4 rounded-xl border border-indigo-500/25 bg-indigo-500/[0.05] text-xs space-y-2">
                    <div className="font-bold text-indigo-200">
                      Hyperparameter tuning: {t.cv_folds}-fold stratified cross-validation over {t.candidates_evaluated} settings
                    </div>
                    <div className="font-mono text-text-secondary">
                      Selected: {Object.entries(t.best_params || {}).map(([k, v]) => `${k}=${fmt(v)}`).join(', ') || 'defaults'}
                    </div>
                    <div className="text-text-muted font-mono">
                      CV macro-F1 {Number(t.best_cv_macro_f1_mean).toFixed(4)} ± {Number(t.best_cv_macro_f1_std).toFixed(4)}
                      {typeof t.default_cv_macro_f1_mean === 'number' && <> · default hyperparameters {t.default_cv_macro_f1_mean.toFixed(4)}</>}
                    </div>
                  </div>
                );
              })()}
              {pipelineResult.hyperparameter_tuning && pipelineResult.hyperparameter_tuning.tuned === false && tuneHyperparams && (
                <div className="p-3 rounded-xl border border-white/10 text-xs text-text-muted">
                  Hyperparameter tuning skipped: {pipelineResult.hyperparameter_tuning.reason}. Default hyperparameters were used.
                </div>
              )}

              {/* Holdout Metric Leaderboard */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <div className="card p-4 rounded-xl bg-[#0c101c] border border-white/[0.07]">
                  <div className="text-xs text-text-muted mb-1">Holdout Accuracy</div>
                  <div className="text-2xl font-bold text-blue-400 font-mono">
                    {(pipelineResult.metrics.accuracy * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="card p-4 rounded-xl bg-[#0c101c] border border-white/[0.07]">
                  <div className="text-xs text-text-muted mb-1">Macro-F1 Score</div>
                  <div className="text-2xl font-bold text-emerald-400 font-mono">
                    {pipelineResult.metrics.macro_f1.toFixed(4)}
                  </div>
                </div>
                <div className="card p-4 rounded-xl bg-[#0c101c] border border-white/[0.07]">
                  <div className="text-xs text-text-muted mb-1">Precision</div>
                  <div className="text-2xl font-bold text-purple-400 font-mono">
                    {pipelineResult.metrics.precision.toFixed(4)}
                  </div>
                </div>
                <div className="card p-4 rounded-xl bg-[#0c101c] border border-white/[0.07]">
                  <div className="text-xs text-text-muted mb-1">Recall</div>
                  <div className="text-2xl font-bold text-amber-400 font-mono">
                    {pipelineResult.metrics.recall.toFixed(4)}
                  </div>
                </div>
              </div>

              {/* Feature Importances & LLM Synthesis */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <div className="lg:col-span-7 card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
                  <div className="flex items-center justify-between border-b border-white/[0.07] pb-3">
                    <span className="text-xs font-bold text-white uppercase tracking-wider flex items-center gap-2">
                      <BarChart3 size={16} className="text-indigo-400" />
                      Feature Importances
                    </span>
                    <span className="text-[11px] font-mono text-text-muted">Top Predictors</span>
                  </div>

                  <div className="space-y-3">
                    {Object.entries(pipelineResult.feature_importances)
                      .slice(0, 6)
                      .map(([feat, score]) => (
                        <div key={feat} className="text-xs">
                          <div className="flex justify-between mb-1">
                            <span className="font-mono text-white font-semibold">{feat}</span>
                            <span className="font-mono text-text-muted">{(score * 100).toFixed(1)}%</span>
                          </div>
                          <div className="w-full bg-black/40 rounded-full h-2 overflow-hidden border border-white/10">
                            <div
                              className="bg-gradient-to-r from-blue-500 to-indigo-500 h-2 rounded-full"
                              style={{ width: `${Math.min(100, Math.max(5, score * 100))}%` }}
                            />
                          </div>
                        </div>
                      ))}
                  </div>
                </div>

                <div className="lg:col-span-5 card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-3">
                  <div className="flex items-center justify-between border-b border-white/[0.07] pb-3">
                    <span className="text-xs font-bold text-white uppercase tracking-wider flex items-center gap-2">
                      <FileText size={16} className="text-purple-400" />
                      Executive Synthesis
                    </span>
                    <span className="badge badge-purple text-[10px] font-mono">
                      {pipelineResult.is_llm_generated ? 'Groq Llama 3' : 'Deterministic Engine'}
                    </span>
                  </div>

                  <div className="text-xs text-text-secondary leading-relaxed max-h-72 overflow-y-auto font-sans">
                    <SimpleMarkdown text={pipelineResult.executive_summary_markdown || ''} />
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* CONTINUOUS DRIFT MONITORING (STAGE 4.0 - 4.2) */}
      {activeMode === 'drift_monitoring' && (
        <div className="space-y-6">
          <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
            <div>
              <h2 className="text-base font-bold text-white">Continuous Drift Monitoring & Adaptation Engine</h2>
              <p className="text-xs text-text-muted mt-0.5">
                Evaluates streaming batch distribution shifts, triggers Algorithm 1 policy decider, and enforces human-in-the-loop approvals.
              </p>
            </div>
            <button
              onClick={handleRunDriftPipeline}
              disabled={running || !datasetPreview || batchIsTrainingData}
              className="btn btn-primary text-xs px-5 py-2.5 flex items-center gap-2 font-bold shadow-md shadow-emerald-600/30 bg-emerald-600 hover:bg-emerald-500"
            >
              {running ? (
                <>
                  <Loader2 size={15} className="animate-spin" />
                  <span>Evaluating Drift Metrics...</span>
                </>
              ) : (
                <>
                  <Play size={14} fill="currentColor" />
                  <span>Run Drift Evaluation</span>
                </>
              )}
            </button>
          </div>

          {/* Batch to monitor: a new labelled batch, never the champion's training data */}
          <div className="card p-4 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-3">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div>
                <div className="text-xs font-bold text-white">Batch to monitor</div>
                <div className="text-[11px] text-text-muted">
                  {datasetPreview
                    ? `${datasetPreview.dataset_name} · ${datasetPreview.row_count.toLocaleString()} rows`
                    : 'No batch selected. Upload a new batch with the same columns as the training data.'}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {pairedDriftBatches.map((b) => (
                  <button
                    key={b.id}
                    onClick={() => loadSample(b.id)}
                    className={`btn text-xs px-3 py-1.5 ${selectedSampleId === b.id ? 'btn-primary' : 'btn-secondary'}`}
                  >
                    {b.name}
                  </button>
                ))}
                <input type="file" accept=".csv" id="drift-batch-upload" className="hidden" onChange={handleFileUpload} />
                <label htmlFor="drift-batch-upload" className="btn btn-secondary text-xs px-3 py-1.5 cursor-pointer flex items-center gap-1.5">
                  <UploadCloud size={13} />
                  <span>{uploading ? 'Uploading...' : 'Upload batch CSV'}</span>
                </label>
              </div>
            </div>
            {batchIsTrainingData && (
              <div className="text-[11px] text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-lg px-3 py-2">
                This is the champion's training data. Monitoring it against itself always reports no drift and an inflated score; choose a new batch.
              </div>
            )}
          </div>

          {/* AMDA Stage 4.0: Continuous Drift Monitoring Results */}
          {driftResult && (
            <div className="card border border-emerald-500/30 p-5 rounded-2xl bg-surface/80 space-y-5">
              <div className="card-header pb-3 border-b border-border/60 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <Activity size={22} className="text-emerald-400" />
                  <div>
                    <span className="card-title text-base font-bold text-text">
                      Continuous Drift Monitoring Report
                    </span>
                    <p className="text-xs text-text-muted">
                      Batch: <span className="font-mono text-emerald-400">{driftResult.batch_name}</span> • Stream Window: <span className="font-mono text-text">{driftResult.sample_count} rows</span>
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`badge ${
                      driftResult.drift_report?.severity_category === 'high'
                        ? 'badge-red'
                        : driftResult.drift_report?.severity_category === 'moderate'
                        ? 'badge-yellow'
                        : 'badge-green'
                    } text-xs font-mono font-bold py-1 px-3`}
                  >
                    Drift: {driftResult.drift_report?.severity_category?.toUpperCase() || 'LOW'}
                  </span>
                  <span className="badge badge-blue text-xs font-mono py-1 px-2.5">
                    Champion v{driftResult.champion_model?.version_number || 1}
                  </span>
                </div>
              </div>

              {/* 4 Summary Stat Cards */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-3.5 rounded-xl bg-background/60 border border-border/60">
                  <div className="stat-label text-xs text-text-muted">Aggregate Drift Severity (S)</div>
                  <div className="stat-value text-amber-400 text-lg font-bold">
                    {driftResult.drift_report?.aggregate_severity !== undefined
                      ? driftResult.drift_report.aggregate_severity.toFixed(4)
                      : '0.0000'}
                  </div>
                  <div className="text-[10px] text-text-muted mt-0.5">KS, W₁ and JS</div>
                </div>

                <div className="p-3.5 rounded-xl bg-background/60 border border-border/60">
                  <div className="stat-label text-xs text-text-muted">Severity Category</div>
                  <div className="stat-value text-purple-400 text-lg font-bold font-mono">
                    {driftResult.drift_report?.severity_category?.toUpperCase() || 'LOW'}
                  </div>
                </div>

                <div className="p-3.5 rounded-xl bg-background/60 border border-border/60">
                  <div className="stat-label text-xs text-text-muted">Stream Sample Coverage</div>
                  <div className="stat-value text-blue-400 text-lg font-bold font-mono">
                    {driftResult.sample_count} rows
                  </div>
                  <div className="text-[10px] text-text-muted mt-0.5">Ref: {driftResult.reference_sample_count} rows</div>
                </div>

                <div className="p-3.5 rounded-xl bg-background/60 border border-border/60">
                  <div className="stat-label text-xs text-text-muted">Observed Performance</div>
                  <div className="stat-value text-emerald-400 text-lg font-bold">
                    {driftResult.performance?.labels_available && driftResult.performance?.current_metrics
                      ? `F1: ${driftResult.performance.current_metrics.macro_f1?.toFixed(4) ?? 'N/A'}`
                      : 'Unavailable'}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Stage 4.1: Deterministic Adaptation Decision Engine Card */}
          {adaptationDecision && (
            <div className="card border border-border/80 p-5 rounded-2xl bg-surface/40 space-y-4">
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 pb-3 border-b border-border/60">
                <div className="flex items-center gap-3">
                  <div className={`p-2.5 rounded-xl border ${
                    adaptationDecision.selected_action === 'REUSE'
                      ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400'
                      : adaptationDecision.selected_action === 'RETRAIN'
                      ? 'bg-red-500/10 border-red-500/20 text-red-400'
                      : adaptationDecision.selected_action === 'UPDATE'
                      ? 'bg-amber-500/10 border-amber-500/20 text-amber-400'
                      : 'bg-slate-500/10 border-slate-500/20 text-slate-400'
                  }`}>
                    <Scale size={22} />
                  </div>
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="card-title text-base font-bold">Deterministic Adaptation Decision</span>
                      <span className="badge badge-purple text-[10px] font-mono">Stage 4.1</span>
                      <span className="badge badge-green text-[10px] font-mono">Stage 4.2 Safe Execution Engine</span>
                    </div>
                    <p className="text-xs text-text-muted mt-0.5">
                      Algorithmically evaluated from authoritative monitoring evidence · Human-in-the-loop approval gate
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 self-end sm:self-auto">
                  <span className={`badge ${
                    adaptationDecision.selected_action === 'REUSE'
                      ? 'badge-green'
                      : adaptationDecision.selected_action === 'RETRAIN'
                      ? 'badge-red'
                      : adaptationDecision.selected_action === 'UPDATE'
                      ? 'badge-yellow'
                      : 'badge-secondary'
                  } text-sm font-mono font-bold py-1 px-3.5`}>
                    Action: {adaptationDecision.selected_action}
                  </span>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-background/60 border border-border/60 space-y-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-xs font-semibold text-text">Deterministic Decision Reason:</span>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {adaptationDecision.reason_codes?.map((rc: string) => (
                      <span key={rc} className="badge badge-purple text-[10px] font-mono">
                        {rc}
                      </span>
                    ))}
                  </div>
                </div>
                <p className="text-xs text-text-muted leading-relaxed font-mono">
                  {adaptationDecision.decision_reason}
                </p>
              </div>

              {/* Human Approval Gate Controls (SKIP keeps the champion; there is nothing to authorize) */}
              {adaptationDecision.selected_action === 'SKIP' && (
                <div className="p-3 rounded-xl bg-white/[0.02] border border-white/[0.08] text-[11px] text-text-muted">
                  SKIP keeps the current champion. Nothing to authorize; monitoring continues with the next batch.
                </div>
              )}
              {executionPlan && adaptationDecision.selected_action !== 'SKIP' &&
                (!executionJob || ['FAILED', 'CANCELLED'].includes(executionJob.status)) && (
                <div className="p-4 rounded-xl bg-white/[0.02] border border-white/[0.08] flex items-center justify-between gap-4">
                  <div>
                    <div className="text-xs font-bold text-white">Execution Authorization Gate</div>
                    <div className="text-[11px] text-text-muted">Fingerprint: <code className="text-indigo-400">{executionPlan.evidence_fingerprint?.slice(0, 12)}...</code></div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleApproveRecommendation(adaptationDecision.id, executionPlan.evidence_fingerprint)}
                      disabled={approving}
                      className="btn btn-primary text-xs px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500"
                    >
                      {approving ? 'Approving...' : 'Authorize Action'}
                    </button>
                    <button
                      onClick={() => setShowRejectForm(true)}
                      className="btn btn-secondary text-xs px-3 py-1.5 text-rose-300 hover:text-rose-200"
                    >
                      Reject
                    </button>
                  </div>
                </div>
              )}

              {showRejectForm && executionPlan && adaptationDecision.selected_action !== 'SKIP' && (
                <div className="p-4 rounded-xl bg-rose-500/[0.04] border border-rose-500/20 space-y-2">
                  <div className="text-xs font-bold text-white">Reject recommendation</div>
                  <textarea
                    value={rejectionReasonInput}
                    onChange={(e) => setRejectionReasonInput(e.target.value)}
                    placeholder="Audit reason for rejecting this decision"
                    className="w-full bg-black/30 border border-white/10 rounded-lg p-2 text-xs text-white outline-none focus:border-rose-400"
                    rows={2}
                  />
                  <div className="flex gap-2 justify-end">
                    <button className="btn btn-secondary text-xs px-3 py-1.5" onClick={() => setShowRejectForm(false)}>
                      Cancel
                    </button>
                    <button
                      className="btn btn-primary text-xs px-3 py-1.5 bg-rose-600 hover:bg-rose-500"
                      disabled={rejecting}
                      onClick={() => handleRejectRecommendation(adaptationDecision.id, executionPlan.evidence_fingerprint)}
                    >
                      {rejecting ? 'Rejecting...' : 'Confirm rejection'}
                    </button>
                  </div>
                </div>
              )}

              {executionError && (
                <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <span>{executionError}</span>
                  {policyApproval && (
                    <button
                      onClick={handleApproveEvaluationPolicy}
                      className="btn btn-secondary text-xs px-3 py-1.5 shrink-0"
                    >
                      Approve {policyApproval.version}
                    </button>
                  )}
                </div>
              )}

              {/* Execution result, candidate validation and explicit promotion (all values from the backend) */}
              {executionJob && (
                <div className="p-4 rounded-xl bg-white/[0.02] border border-white/[0.08] space-y-3">
                  <div className="flex items-center justify-between gap-3">
                    <div className="text-xs font-bold text-white">
                      Execution <code className="text-indigo-400">{String(executionJob.id).slice(0, 8)}</code> · {executionJob.action_type}
                    </div>
                    <span
                      className={`badge text-[10px] font-mono ${
                        executionJob.status === 'SUCCEEDED'
                          ? 'badge-green'
                          : executionJob.status === 'FAILED' || executionJob.status === 'REJECTED'
                          ? 'badge-red'
                          : 'badge-yellow'
                      }`}
                    >
                      {executionJob.status}
                    </span>
                  </div>

                  {executionJob.status === 'APPROVED' && (
                    <div className="flex gap-2">
                      <button
                        className="btn btn-primary text-xs px-4 py-1.5"
                        disabled={executingJob}
                        onClick={() => handleRunAllSteps(executionJob.id)}
                      >
                        {executingJob ? 'Running...' : 'Run approved action'}
                      </button>
                      <button
                        className="btn btn-secondary text-xs px-3 py-1.5"
                        disabled={executingJob}
                        onClick={() => handleRollback(executionJob.id)}
                      >
                        Cancel
                      </button>
                    </div>
                  )}

                  {executionJob.status === 'FAILED' && (
                    <div className="text-xs text-rose-300 font-mono break-words">{executionJob.error_details}</div>
                  )}

                  {executionJob.status === 'SUCCEEDED' && executionJob.execution_metrics && (() => {
                    const m = executionJob.execution_metrics;
                    const passed = m.passed_validation === true;
                    return (
                      <div className="space-y-2 text-xs">
                        {m.candidate_model_version_id ? (
                          <>
                            <div className="text-text-secondary">
                              Candidate <code className="text-indigo-400">{String(m.candidate_model_version_id).slice(0, 8)}</code> ·
                              Macro-F1 gain {typeof m.gain === 'number' ? m.gain.toFixed(4) : '—'} ·{' '}
                              <span className={passed ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                                {passed ? 'PASSED candidate gate' : 'REJECTED by candidate gate'}
                              </span>
                            </div>
                            {!passed && Array.isArray(m.rejection_reasons) && m.rejection_reasons.length > 0 && (
                              <ul className="list-disc pl-5 text-text-muted space-y-1">
                                {m.rejection_reasons.map((r: string) => (
                                  <li key={r}>{r}</li>
                                ))}
                              </ul>
                            )}
                            {passed && !promotionResult && (
                              <div className="flex flex-col sm:flex-row gap-2 pt-1">
                                <input
                                  value={promotionReason}
                                  onChange={(e) => setPromotionReason(e.target.value)}
                                  placeholder="Promotion reason (recorded in audit trail)"
                                  className="flex-1 bg-black/30 border border-white/10 rounded-lg px-2 py-1.5 text-xs text-white outline-none focus:border-emerald-400"
                                />
                                <button
                                  className="btn btn-primary text-xs px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500"
                                  disabled={promoting}
                                  onClick={() => handlePromoteCandidate(executionJob)}
                                >
                                  {promoting ? 'Promoting...' : 'Promote to champion'}
                                </button>
                              </div>
                            )}
                          </>
                        ) : (
                          <div className="text-text-muted">{m.message || 'Action completed; no candidate was produced.'}</div>
                        )}
                        {promotionResult && (
                          <div className="text-emerald-400">
                            Promoted: new champion <code>{String(promotionResult.new_champion_version_id).slice(0, 8)}</code> at{' '}
                            {promotionResult.promoted_at}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
