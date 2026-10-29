"""AMDA Stage 4.0: Project-Scoped Deterministic Drift Monitoring Service.

Provides verified, project-isolated drift calculations, model artifact loading,
performance evaluation, and persistent lineage without automatic retraining or adaptation.
"""

from __future__ import annotations
import uuid
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import joblib
import numpy as np
import pandas as pd
from fastapi import HTTPException
from scipy.spatial.distance import jensenshannon
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score

from ..monitoring.drift_metrics import calculate_feature_drift, FeatureDriftScore
from ..monitoring.severity import calculate_drift_severity, SeverityAssessment
from ..monitoring.performance_metrics import calculate_performance_degradation
from ..persistence.repository import AMDARepository
from ..models.artifacts import safe_load_artifact, file_sha256
from ..storage import ensure_local
from ..monitoring.calibration import calibrated_severity_thresholds
from .candidate_evaluation_policy import bootstrap_degradation
from ..api.security import AuthUser, verify_project_ownership, resolve_secure_dataset_path
from ..data.samples import load_sample_dataset, list_sample_catalogue

logger = logging.getLogger("amda.services.monitoring")


class DriftMonitoringService:
    """Core service for Stage 4.0 deterministic drift monitoring and lineage tracking."""

    def __init__(self, repo: Optional[AMDARepository] = None):
        self.repo = repo or AMDARepository()

    def check_project_monitoring_readiness(
        self,
        project_id: str,
        user: AuthUser,
    ) -> Dict[str, Any]:
        """Inspects project to determine if champion model, preprocessor, and reference state exist."""
        verify_project_ownership(project_id, user, required_role="viewer")
        proj = self.repo.get_by_id("projects", project_id)
        if not proj:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")

        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            return {
                "project_id": str(project_id),
                "project_name": proj.get("name"),
                "is_ready_for_monitoring": False,
                "reason": "NO_CHAMPION_MODEL",
                "message": "Project has no champion model. Complete initial AutoML cold-start training before monitoring.",
                "champion_model": None,
                "reference_state": None,
            }

        model_rec, mv_rec = champ_tuple
        # Each champion has its own reference; never borrow another version's reference state
        ref_state = self.repo.get_reference_state(project_id, model_version_id=str(mv_rec["id"]))

        if not ref_state:
            return {
                "project_id": str(project_id),
                "project_name": proj.get("name"),
                "is_ready_for_monitoring": False,
                "reason": "NO_REFERENCE_STATE",
                "message": "Champion model exists but reference distribution state is missing.",
                "champion_model": {
                    "id": str(model_rec["id"]),
                    "name": model_rec.get("name"),
                    "version_number": mv_rec.get("version_number"),
                    "model_type": mv_rec.get("model_type"),
                },
                "reference_state": None,
            }

        # Check physical artifact existence
        model_raw = mv_rec.get("storage_path", "") or ref_state.get("model_artifact_path", "")
        prep_raw = mv_rec.get("preprocessor_path", "") or ref_state.get("preprocessor_path", "")
        model_path = ensure_local(model_raw) if model_raw else Path("")
        prep_path = ensure_local(prep_raw) if prep_raw else Path("")
        artifacts_exist = model_path.is_file() and prep_path.is_file()

        if not artifacts_exist:
            return {
                "project_id": str(project_id),
                "project_name": proj.get("name"),
                "is_ready_for_monitoring": False,
                "reason": "MISSING_ARTIFACT_FILES",
                "message": "Model or preprocessor artifact files are not accessible on disk.",
                "champion_model": {
                    "id": str(model_rec["id"]),
                    "name": model_rec.get("name"),
                    "version_number": mv_rec.get("version_number"),
                },
                "reference_state": {
                    "id": str(ref_state["id"]),
                    "sample_count": ref_state.get("sample_count", 0),
                },
            }

        return {
            "project_id": str(project_id),
            "project_name": proj.get("name"),
            "is_ready_for_monitoring": True,
            "reason": "READY",
            "message": "Project is ready for continuous drift monitoring.",
            "champion_model": {
                "id": str(model_rec["id"]),
                "name": model_rec.get("name"),
                "version_number": mv_rec.get("version_number"),
                "model_type": mv_rec.get("model_type"),
                "metrics": mv_rec.get("metrics"),
            },
            "reference_state": {
                "id": str(ref_state["id"]),
                "sample_count": ref_state.get("sample_count", 0),
                "target_column": ref_state.get("target_column"),
                "feature_count": len(ref_state.get("feature_schema", {}).get("features", [])),
                "features": ref_state.get("feature_schema", {}).get("features", []),
            },
        }

    def evaluate_project_monitoring(
        self,
        project_id: str,
        user: AuthUser,
        dataset_id: Optional[str] = None,
        dataset_version_id: Optional[str] = None,
        sample_id: Optional[str] = None,
        raw_df: Optional[pd.DataFrame] = None,
        alpha_ks: float = 0.40,
        beta_w1: float = 0.30,
        gamma_js: float = 0.30,
        theta_1: Optional[float] = None,
        theta_2: Optional[float] = None,
        ks_significance: float = 0.05,
    ) -> Dict[str, Any]:
        """Executes project-isolated, deterministic drift calculation and persists monitoring lineage.

        theta_1/theta_2 default to null-calibrated thresholds for this batch size (protocol v1.1, U1);
        explicit values are honoured and recorded as method "explicit".
        alpha_ks/beta_w1/gamma_js are severity aggregation WEIGHTS. ks_significance is the KS test
        significance level (protocol_v1.yaml: drift_detection.kolmogorov_smirnov.alpha_significance).
        """
        verify_project_ownership(project_id, user, required_role="editor")
        # monitoring_runs.id is a UUID column (migration 20261025000003); non-UUID ids were rejected by Postgres
        run_id = str(uuid.uuid4())

        # 1. Resolve Active Champion Model & Version
        champ_tuple = self.repo.get_champion_model_version(project_id)
        if not champ_tuple:
            self._record_failed_run(project_id, user.id, run_id, "No active champion model in project.")
            raise HTTPException(
                status_code=400,
                detail=f"Project '{project_id}' does not have an active champion model. Initial training required.",
            )
        model_rec, mv_rec = champ_tuple
        model_id = str(model_rec["id"])
        model_version_id = str(mv_rec["id"])

        # 2. Resolve Reference State Contract
        # Each champion has its own reference; never borrow another version's reference state
        ref_state = self.repo.get_reference_state(project_id, model_version_id=model_version_id)
        if not ref_state:
            self._record_failed_run(project_id, user.id, run_id, "Reference baseline state missing in project.")
            raise HTTPException(
                status_code=400,
                detail=f"No baseline reference state found for project '{project_id}'. Cannot evaluate drift.",
            )

        if str(ref_state.get("project_id")) != str(project_id):
            self._record_failed_run(project_id, user.id, run_id, "Reference state cross-project mismatch.")
            raise HTTPException(
                status_code=403,
                detail="Security violation: Reference state does not belong to authorized project.",
            )

        reference_state_id = str(ref_state["id"])
        feature_schema = ref_state.get("feature_schema", {})
        expected_features: List[str] = feature_schema.get("features", [])
        target_column: str = ref_state.get("target_column", "churn")

        # 3. Load Model and Preprocessor Artifacts (Fail Closed)
        model_path_str = mv_rec.get("storage_path") or ref_state.get("model_artifact_path")
        prep_path_str = mv_rec.get("preprocessor_path") or ref_state.get("preprocessor_path")

        if not model_path_str or not ensure_local(model_path_str).is_file():
            self._record_failed_run(project_id, user.id, run_id, f"Model artifact missing at {model_path_str}")
            raise HTTPException(
                status_code=500,
                detail=f"Champion model artifact missing on disk at '{model_path_str}'. Failing closed.",
            )
        if not prep_path_str or not ensure_local(prep_path_str).is_file():
            self._record_failed_run(project_id, user.id, run_id, f"Preprocessor artifact missing at {prep_path_str}")
            raise HTTPException(
                status_code=500,
                detail=f"Fitted preprocessor artifact missing on disk at '{prep_path_str}'. Failing closed.",
            )

        try:
            model = safe_load_artifact(model_path_str)
            preprocessor = safe_load_artifact(prep_path_str)
        except Exception as exc:
            self._record_failed_run(project_id, user.id, run_id, f"Artifact deserialization error: {exc}")
            raise HTTPException(status_code=500, detail=f"Failed to load fitted model/preprocessor: {exc}")

        # 4. Resolve Incoming Monitoring Data Batch
        cur_df: Optional[pd.DataFrame] = raw_df
        resolved_ds_id: Optional[str] = dataset_id
        resolved_dv_id: Optional[str] = dataset_version_id
        batch_name = "monitoring_batch"
        # Exact provenance of the batch; RETRAIN trains on reference + this batch (protocol v1.1, U9)
        batch_source: Dict[str, Any] = {"type": "in_memory"}

        if cur_df is None:
            if sample_id:
                catalog = {item["id"]: item for item in list_sample_catalogue()}
                if sample_id not in catalog:
                    raise HTTPException(status_code=404, detail=f"Sample batch '{sample_id}' not found.")
                cur_df = load_sample_dataset(sample_id)
                batch_name = catalog[sample_id].get("name", sample_id)
                batch_source = {"type": "sample", "sample_id": sample_id}
            elif dataset_id:
                # Check if dataset_id is a registered dataset UUID
                ds_rec = self.repo.get_by_id("datasets", dataset_id)
                if ds_rec:
                    if str(ds_rec.get("project_id")) != str(project_id):
                        raise HTTPException(status_code=403, detail="Dataset does not belong to authorized project.")
                    dvs = self.repo.select("dataset_versions", filters={"dataset_id": dataset_id})
                    if not dvs or not dvs[0].get("storage_path"):
                        raise HTTPException(status_code=404, detail="Dataset version file path not found.")
                    file_path = ensure_local(dvs[0]["storage_path"])
                    resolved_dv_id = str(dvs[0].get("id", ""))
                else:
                    # Treat dataset_id as a storage path within project uploads
                    file_path = resolve_secure_dataset_path(dataset_id, user, project_id=project_id)

                if not file_path.is_file():
                    raise HTTPException(status_code=404, detail=f"Dataset file '{file_path}' not found on disk.")
                try:
                    cur_df = pd.read_csv(file_path)
                    batch_name = file_path.stem
                    batch_source = {"type": "upload", "path": str(file_path), "sha256": file_sha256(file_path)}
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=f"Failed to parse CSV dataset: {exc}")
            else:
                raise HTTPException(status_code=400, detail="Must provide 'dataset_id' or 'sample_id'.")

        if cur_df is None or len(cur_df) == 0:
            raise HTTPException(status_code=400, detail="Monitoring dataset contains 0 rows.")
        if len(cur_df) < 5:
            raise HTTPException(
                status_code=400,
                detail=f"Monitoring dataset has only {len(cur_df)} rows. Minimum 5 rows required for statistical drift monitoring.",
            )

        # 5. Validate Feature Schema Alignment
        missing_features = [f for f in expected_features if f not in cur_df.columns]
        if missing_features:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Schema incompatibility: Monitoring batch is missing {len(missing_features)} expected features: "
                    f"{missing_features[:10]}. Expected {len(expected_features)} features: {expected_features[:10]}..."
                ),
            )

        # 6. Resolve Reference Baseline Data
        ref_df, ref_reason = self._resolve_reference_dataframe(ref_state, project_id)
        if ref_df is None or len(ref_df) == 0:
            self._record_failed_run(project_id, user.id, run_id, f"REFERENCE_UNAVAILABLE: {ref_reason}")
            raise HTTPException(status_code=409, detail=f"REFERENCE_UNAVAILABLE: {ref_reason}")
        missing_ref_features = [f for f in expected_features if f not in ref_df.columns]
        if missing_ref_features:
            reason = f"Reference data lacks expected features {missing_ref_features[:10]}."
            self._record_failed_run(project_id, user.id, run_id, f"REFERENCE_UNAVAILABLE: {reason}")
            raise HTTPException(status_code=409, detail=f"REFERENCE_UNAVAILABLE: {reason}")

        # 7. Compute Per-Feature Distribution Comparison and Missingness Shift
        scores: List[FeatureDriftScore] = []
        feature_metrics_dict: Dict[str, Any] = {}
        feature_severities: Dict[str, float] = {}

        for f in expected_features:
            ref_s = ref_df[f]
            cur_s = cur_df[f]

            # Original row counts and missingness metrics (before dropna)
            ref_missing = int(ref_s.isna().sum())
            ref_missing_pct = round(ref_missing / len(ref_s), 4) if len(ref_s) > 0 else 0.0

            cur_missing = int(cur_s.isna().sum())
            cur_missing_pct = round(cur_missing / len(cur_s), 4) if len(cur_s) > 0 else 0.0

            missingness_delta = round(cur_missing_pct - ref_missing_pct, 4)
            abs_missingness_delta = round(abs(missingness_delta), 4)
            is_missingness_drift = bool(missingness_delta >= 0.15) # Provisional missingness shift flag

            ref_clean = ref_s.dropna().values
            cur_clean = cur_s.dropna().values
            is_cat = not (pd.api.types.is_numeric_dtype(ref_s) and pd.api.types.is_numeric_dtype(cur_s))

            if len(ref_clean) < 5 or len(cur_clean) < 5:
                feature_metrics_dict[f] = {
                    "feature_name": f,
                    "feature_type": "categorical" if is_cat else "numeric",
                    "status": "INSUFFICIENT_SAMPLES",
                    "missing_count": cur_missing,
                    "missing_pct": cur_missing_pct,
                    "cur_missing_pct": cur_missing_pct,
                    "ref_missing_pct": ref_missing_pct,
                    "missingness_delta": missingness_delta,
                    "abs_missingness_delta": abs_missingness_delta,
                    "is_missingness_drift": is_missingness_drift,
                    "drift_detected": is_missingness_drift,
                }
                continue

            # Numeric Feature Drift
            if not is_cat:
                ref_num = pd.to_numeric(ref_clean, errors="coerce")
                cur_num = pd.to_numeric(cur_clean, errors="coerce")
                ref_num = ref_num[~np.isnan(ref_num)]
                cur_num = cur_num[~np.isnan(cur_num)]

                if len(ref_num) < 5 or len(cur_num) < 5:
                    feature_metrics_dict[f] = {
                        "feature_name": f,
                        "feature_type": "numeric",
                        "status": "INSUFFICIENT_NUMERIC_SAMPLES",
                        "missing_count": cur_missing,
                        "missing_pct": cur_missing_pct,
                        "cur_missing_pct": cur_missing_pct,
                        "ref_missing_pct": ref_missing_pct,
                        "missingness_delta": missingness_delta,
                        "abs_missingness_delta": abs_missingness_delta,
                        "is_missingness_drift": is_missingness_drift,
                        "drift_detected": is_missingness_drift,
                    }
                    continue

                # The KS flag uses the significance level, never the KS aggregation weight
                score = calculate_feature_drift(
                    ref_num, cur_num, feature_name=f, alpha_ks=ks_significance, psi_threshold=0.10
                )
                scores.append(score)

                # Continuous numeric severity: all 3 continuous metrics are applicable
                s_j = float(alpha_ks * score.ks_statistic + beta_w1 * score.wasserstein_distance + gamma_js * score.jensen_shannon_divergence)
                feature_severities[f] = s_j

                s_dict = score.to_dict()
                s_dict["feature_type"] = "numeric"
                s_dict["severity"] = round(s_j, 4)
                s_dict["missing_count"] = cur_missing
                s_dict["missing_pct"] = cur_missing_pct
                s_dict["cur_missing_pct"] = cur_missing_pct
                s_dict["ref_missing_pct"] = ref_missing_pct
                s_dict["missingness_delta"] = missingness_delta
                s_dict["abs_missingness_delta"] = abs_missingness_delta
                s_dict["is_missingness_drift"] = is_missingness_drift
                s_dict["status"] = "CALCULATED"
                feature_metrics_dict[f] = s_dict

            # Categorical Feature Distribution Drift (JS divergence + PSI across categories)
            else:
                cat_dict = self._calculate_categorical_drift(ref_clean, cur_clean, feature_name=f)

                # Re-normalize configured weights over applicable metrics:
                # For categorical features, JS divergence is the only applicable continuous divergence metric.
                # Normalizing gamma over applicable metrics yields an effective weight of 1.0 (s_j = JS).
                s_j = float(cat_dict["jensen_shannon_divergence"])
                feature_severities[f] = s_j

                cat_dict["severity"] = round(s_j, 4)
                cat_dict["missing_count"] = cur_missing
                cat_dict["missing_pct"] = cur_missing_pct
                cat_dict["cur_missing_pct"] = cur_missing_pct
                cat_dict["ref_missing_pct"] = ref_missing_pct
                cat_dict["missingness_delta"] = missingness_delta
                cat_dict["abs_missingness_delta"] = abs_missingness_delta
                cat_dict["is_missingness_drift"] = is_missingness_drift
                cat_dict["calculation_note"] = "Categorical feature evaluated via normalized JS divergence (weight=1.0). KS and Wasserstein are not applicable."
                feature_metrics_dict[f] = cat_dict

                # Represent as FeatureDriftScore for database contract compatibility
                score = FeatureDriftScore(
                    feature_name=f,
                    ks_statistic=0.0,
                    ks_p_value=1.0,
                    wasserstein_distance=0.0,
                    jensen_shannon_divergence=cat_dict["jensen_shannon_divergence"],
                    population_stability_index=cat_dict["population_stability_index"],
                    is_ks_drift=False,
                    is_psi_drift=cat_dict["is_psi_drift"],
                )
                scores.append(score)

        # 8. Compute Multi-Metric Severity Assessment and Operational Classification
        if feature_severities:
            aggregate_dist_severity = float(np.mean(list(feature_severities.values())))
        else:
            aggregate_dist_severity = 0.0

        # Severity thresholds: null-calibrated for these sample sizes unless explicitly supplied
        if theta_1 is None or theta_2 is None:
            calibration = calibrated_severity_thresholds(
                n_reference=len(ref_df), n_current=len(cur_df), weights=(alpha_ks, beta_w1, gamma_js),
            )
            theta_1 = float(calibration["theta_1"]) if theta_1 is None else theta_1
            theta_2 = float(calibration["theta_2"]) if theta_2 is None else theta_2
            threshold_method = calibration
        else:
            threshold_method = {"method": "explicit"}

        # Classify distribution severity category
        if aggregate_dist_severity < theta_1:
            dist_category = "low"
        elif aggregate_dist_severity < theta_2:
            dist_category = "moderate"
        else:
            dist_category = "high"

        # Rank top drifting features by per-feature severity s_j
        sorted_features = sorted(feature_severities.items(), key=lambda x: x[1], reverse=True)
        top_drifting = [
            {"feature": name, "severity": round(sev, 4)}
            for name, sev in sorted_features[:5]
        ]

        severity = SeverityAssessment(
            aggregate_severity=round(aggregate_dist_severity, 4),
            severity_category=dist_category,
            feature_severities=feature_severities,
            top_drifting_features=top_drifting,
            weights_used={"alpha": alpha_ks, "beta": beta_w1, "gamma": gamma_js, "normalized_categorical": True},
            thresholds_used={"theta_1": theta_1, "theta_2": theta_2, "calibration": threshold_method},
        )

        # FK target is monitoring_windows: use the champion's reference window, never the reference_state id
        ref_windows = self.repo.select(
            "monitoring_windows", filters={"model_version_id": model_version_id, "window_type": "reference"}
        )
        reference_window_id = str(ref_windows[-1]["id"]) if ref_windows else None

        # Window-level missingness assessment
        all_missing_deltas = [
            v["missingness_delta"] for v in feature_metrics_dict.values() if "missingness_delta" in v
        ]
        max_missing_delta = max(all_missing_deltas) if all_missing_deltas else 0.0
        mean_missing_delta = float(np.mean(all_missing_deltas)) if all_missing_deltas else 0.0
        has_missingness_warning = any(v.get("is_missingness_drift", False) for v in feature_metrics_dict.values())

        # Provisional missingness severity category (moderate >= 0.15, high >= 0.40)
        if max_missing_delta >= 0.40:
            missingness_category = "high"
        elif max_missing_delta >= 0.15:
            missingness_category = "moderate"
        else:
            missingness_category = "low"

        # Overall operational severity: conservative rule takes the more severe of distribution and missingness
        tier_order = {"low": 0, "moderate": 1, "high": 2}
        overall_category = dist_category if tier_order[dist_category] >= tier_order[missingness_category] else missingness_category

        # 9. Model Predictions & Performance Monitoring (When Labels Exist)
        perf_result = self._evaluate_performance(
            model=model,
            preprocessor=preprocessor,
            cur_df=cur_df,
            expected_features=expected_features,
            target_column=target_column,
            baseline_metrics=mv_rec.get("metrics"),
            target_classes=(ref_state.get("metadata") or {}).get("target_classes"),
        )

        # 10. Persist Monitoring Lineage (Never mutate champion or reference baseline)
        ref_samples = int(ref_state.get("sample_count", len(ref_df)))
        cur_samples = len(cur_df)

        cur_win = self.repo.store_monitoring_window(
            model_version_id=model_version_id,
            window_type="current",
            sample_count=cur_samples,
            start_idx=0,
            end_idx=cur_samples,
            project_id=project_id,
            summary_stats={
                "batch_name": batch_name,
                "sample_count": cur_samples,
                "missing_features": 0,
            },
        )
        cur_win_id = str(cur_win.get("id", uuid.uuid4()))

        drift_rep = self.repo.store_drift_report(
            reference_window_id=reference_window_id,
            current_window_id=cur_win_id,
            aggregate_severity=severity.aggregate_severity,
            severity_category=overall_category,
            top_drifting_features=severity.top_drifting_features,
        )
        drift_report_id = str(drift_rep.get("id", uuid.uuid4()))

        for s in scores:
            self.repo.store_feature_drift_score(
                drift_report_id=drift_report_id,
                feature_name=s.feature_name,
                ks_statistic=s.ks_statistic,
                ks_p_value=s.ks_p_value,
                wasserstein_distance=s.wasserstein_distance,
                jensen_shannon_divergence=s.jensen_shannon_divergence,
                population_stability_index=s.population_stability_index,
                is_drift_detected=s.is_ks_drift or s.is_psi_drift,
            )

        if perf_result.get("labels_available") and perf_result.get("current_metrics"):
            m = perf_result["current_metrics"]
            self.repo.store_performance_report(
                monitoring_window_id=cur_win_id,
                model_version_id=model_version_id,
                macro_f1=m.get("macro_f1"),
                accuracy=m.get("accuracy"),
                roc_auc=m.get("roc_auc"),
                precision=m.get("precision"),
                recall=m.get("recall"),
                performance_degradation=perf_result.get("degradation", {}).get("macro_f1", 0.0),
                labels_available=True,
            )

        drift_summary_payload = severity.to_dict()
        drift_summary_payload["distribution_severity"] = round(severity.aggregate_severity, 4)
        drift_summary_payload["distribution_severity_category"] = severity.severity_category
        drift_summary_payload["missingness_severity_category"] = missingness_category
        drift_summary_payload["has_missingness_warning"] = has_missingness_warning
        drift_summary_payload["max_missingness_delta"] = max_missing_delta
        drift_summary_payload["severity_category"] = overall_category

        self.repo.store_monitoring_run(
            project_id=project_id,
            user_id=user.id,
            monitoring_dataset_id=resolved_ds_id,
            monitoring_dataset_version_id=resolved_dv_id,
            reference_state_id=reference_state_id,
            model_id=model_id,
            model_version_id=model_version_id,
            reference_window_id=reference_window_id,
            current_window_id=cur_win_id,
            drift_report_id=drift_report_id,
            status="COMPLETED",
            sample_count=cur_samples,
            drift_summary=drift_summary_payload,
            feature_metrics=feature_metrics_dict,
            performance_metrics=perf_result,
            labels_available=perf_result.get("labels_available", False),
            calculation_config={
                "ks_significance": ks_significance,
                "alpha_ks": alpha_ks,
                "beta_w1": beta_w1,
                "gamma_js": gamma_js,
                "theta_1": theta_1,
                "theta_2": theta_2,
                "threshold_method": threshold_method.get("method"),
                "batch_source": batch_source,
            },
            run_id=run_id,
        )

        return {
            "status": "success",
            "monitoring_run_id": run_id,
            "project_id": project_id,
            "batch_name": batch_name,
            "sample_count": cur_samples,
            "reference_sample_count": ref_samples,
            "champion_model": {
                "id": model_id,
                "version_number": mv_rec.get("version_number"),
                "model_type": mv_rec.get("model_type"),
            },
            "reference_state": {
                "id": reference_state_id,
                "sample_count": ref_samples,
                "target_column": target_column,
            },
            "drift_report": {
                "aggregate_severity": round(severity.aggregate_severity, 4),
                "severity_category": overall_category,
                "distribution_severity": round(severity.aggregate_severity, 4),
                "distribution_severity_category": severity.severity_category,
                "missingness_severity_category": missingness_category,
                "has_missingness_warning": has_missingness_warning,
                "max_missingness_delta": max_missing_delta,
                "top_drifting_features": severity.top_drifting_features,
                "feature_metrics": feature_metrics_dict,
                "weights_used": severity.weights_used,
                "thresholds_used": severity.thresholds_used,
                "missingness_thresholds": {
                    "moderate": 0.15,
                    "high": 0.40,
                },
            },
            "performance": perf_result,
            "lineage": {
                "model_version_id": model_version_id,
                "reference_state_id": reference_state_id,
                "monitoring_window_id": cur_win_id,
                "drift_report_id": drift_report_id,
            },
        }

    # --------------------------------------------------------------------------
    # Internal Helpers
    # --------------------------------------------------------------------------

    def _resolve_reference_dataframe(
        self,
        ref_state: Dict[str, Any],
        project_id: str,
    ) -> Tuple[Optional[pd.DataFrame], str]:
        """Resolves the exact training data recorded for this reference state.

        Returns (dataframe, reason). Never substitutes another file or a bundled sample:
        if the recorded source is missing or modified, the dataframe is None and the
        reason explains why, so the caller can report an explicit unavailable state.
        """
        meta = ref_state.get("metadata") or {}
        source = meta.get("reference_source") or {}

        if source.get("type") == "upload":
            raw = str(source.get("path") or "")
            path = ensure_local(raw) if raw else Path("")
            if not path.is_file():
                return None, f"Recorded reference training file is missing: '{path.name}'."
            recorded_hash = source.get("sha256")
            if recorded_hash and file_sha256(path) != recorded_hash:
                return None, "Recorded reference training file was modified after training (sha256 mismatch)."
            return pd.read_csv(path), "reference_source:upload"

        if source.get("type") == "sample":
            sample_id = source.get("sample_id")
            try:
                return load_sample_dataset(sample_id), "reference_source:sample"
            except Exception as exc:
                return None, f"Recorded reference sample '{sample_id}' could not be loaded: {exc}"

        # Legacy reference states (before provenance was recorded): accept only a real
        # dataset-version file of this project's reference dataset, verified by its hash.
        dataset_id = ref_state.get("dataset_id")
        if dataset_id:
            dataset = self.repo.get_by_id("datasets", str(dataset_id))
            if dataset and str(dataset.get("project_id")) == str(project_id):
                for dv in self.repo.select("dataset_versions", filters={"dataset_id": str(dataset_id)}):
                    raw_sp = dv.get("storage_path")
                    sp = ensure_local(raw_sp) if raw_sp else None
                    if sp is None or not sp.is_file():
                        continue
                    recorded_hash = dv.get("sha256_hash")
                    if recorded_hash and len(str(recorded_hash)) == 64 and file_sha256(sp) != recorded_hash:
                        continue
                    return pd.read_csv(sp), "legacy_dataset_version"

        return None, (
            "No recorded training data for this project's reference state. Retrain the champion so its "
            "reference data is recorded; AMDA does not substitute other files or bundled samples."
        )

    def load_batch_dataframe(self, batch_source: Optional[Dict[str, Any]]) -> Tuple[Optional[pd.DataFrame], str]:
        """Reloads a monitoring batch from its recorded source, verifying uploads by SHA-256."""
        source = batch_source or {}
        if source.get("type") == "upload":
            raw = str(source.get("path") or "")
            path = ensure_local(raw) if raw else Path("")
            if not path.is_file():
                return None, f"Monitoring batch file is missing: '{path.name}'."
            if source.get("sha256") and file_sha256(path) != source["sha256"]:
                return None, "Monitoring batch file was modified after monitoring (sha256 mismatch)."
            return pd.read_csv(path), "batch_source:upload"
        if source.get("type") == "sample":
            try:
                return load_sample_dataset(source.get("sample_id")), "batch_source:sample"
            except Exception as exc:
                return None, f"Monitoring sample '{source.get('sample_id')}' could not be loaded: {exc}"
        return None, "Monitoring run has no reloadable batch source (recorded before protocol v1.1)."

    def compute_distribution_distance(
        self,
        ref_df: pd.DataFrame,
        cur_df: pd.DataFrame,
        features: List[str],
        weights: Tuple[float, float, float] = (0.40, 0.30, 0.30),
    ) -> Optional[float]:
        """D(X_cur, X_ref): the same mean per-feature severity s_j used by monitoring (regime distance)."""
        w_ks, w_w, w_js = weights
        severities: List[float] = []
        for f in features:
            if f not in ref_df.columns or f not in cur_df.columns:
                return None
            ref_s, cur_s = ref_df[f].dropna(), cur_df[f].dropna()
            if len(ref_s) < 5 or len(cur_s) < 5:
                continue
            if pd.api.types.is_numeric_dtype(ref_s) and pd.api.types.is_numeric_dtype(cur_s):
                s = calculate_feature_drift(ref_s.to_numpy(dtype=float), cur_s.to_numpy(dtype=float), feature_name=f)
                severities.append(w_ks * s.ks_statistic + w_w * s.wasserstein_distance + w_js * s.jensen_shannon_divergence)
            else:
                cat = self._calculate_categorical_drift(ref_s.to_numpy(), cur_s.to_numpy(), feature_name=f)
                severities.append(float(cat["jensen_shannon_divergence"]))
        return float(np.mean(severities)) if severities else None

    def _calculate_categorical_drift(
        self,
        ref_clean: np.ndarray,
        cur_clean: np.ndarray,
        feature_name: str,
        psi_threshold: float = 0.10,
    ) -> Dict[str, Any]:
        """Calculates mathematical Jensen-Shannon divergence and PSI for categorical features."""
        ref_vals = [str(x) for x in ref_clean]
        cur_vals = [str(x) for x in cur_clean]

        ref_categories = set(ref_vals)
        cur_categories = set(cur_vals)
        all_categories = sorted(list(ref_categories.union(cur_categories)))
        unseen_categories = sorted(list(cur_categories - ref_categories))

        ref_series = pd.Series(ref_vals)
        cur_series = pd.Series(cur_vals)

        ref_counts = np.array([ref_series.value_counts().get(c, 0) for c in all_categories], dtype=float)
        cur_counts = np.array([cur_series.value_counts().get(c, 0) for c in all_categories], dtype=float)

        smoothing = 1e-4
        ref_pct = (ref_counts + smoothing) / np.sum(ref_counts + smoothing)
        cur_pct = (cur_counts + smoothing) / np.sum(cur_counts + smoothing)

        psi_val = float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))
        psi_val = max(0.0, psi_val)
        js_val = float(jensenshannon(ref_pct, cur_pct, base=2))

        is_psi_drift = bool(psi_val >= psi_threshold)

        return {
            "feature_name": feature_name,
            "feature_type": "categorical",
            "ks_statistic": 0.0,
            "ks_p_value": 1.0,
            "wasserstein_distance": 0.0,
            "jensen_shannon_divergence": round(js_val, 4),
            "population_stability_index": round(psi_val, 4),
            "is_ks_drift": False,
            "is_psi_drift": is_psi_drift,
            "drift_detected": is_psi_drift,
            "unseen_categories": unseen_categories,
            "category_count": len(all_categories),
            "status": "CALCULATED",
            "calculation_note": "Categorical feature evaluated via JS divergence and PSI. KS/Wasserstein marked 0.0.",
        }

    def _evaluate_performance(
        self,
        model: Any,
        preprocessor: Any,
        cur_df: pd.DataFrame,
        expected_features: List[str],
        target_column: str,
        baseline_metrics: Optional[Dict[str, float]],
        target_classes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Runs predictions through fitted preprocessor and model, computing performance if labels exist.

        The model predicts label-encoded class indices, so raw ground-truth labels are mapped through
        the training-time class list (target_classes) before any metric is computed.
        """
        X_cur = cur_df[expected_features]

        # Apply saved fitted preprocessor
        try:
            if hasattr(preprocessor, "transform"):
                X_trans = preprocessor.transform(X_cur)
            else:
                X_trans = X_cur.values
        except Exception as prep_exc:
            return {
                "labels_available": False,
                "status": "PREPROCESSING_ERROR",
                "error": str(prep_exc),
            }

        try:
            y_pred = model.predict(X_trans)
            y_proba = model.predict_proba(X_trans) if hasattr(model, "predict_proba") else None
        except Exception as pred_exc:
            return {
                "labels_available": False,
                "status": "PREDICTION_ERROR",
                "error": str(pred_exc),
            }

        # Check ground-truth label presence
        if target_column not in cur_df.columns:
            return {
                "labels_available": False,
                "status": "UNAVAILABLE_LABELS",
                "message": f"Target column '{target_column}' is absent in monitoring batch.",
                "current_metrics": None,
                "degradation": None,
            }

        y_raw = cur_df[target_column]
        encoded, label_status = _encode_labels(y_raw, target_classes, model)
        if encoded is None:
            return {
                "labels_available": False,
                "status": label_status,
                "message": "Ground-truth labels could not be mapped to the model's training classes; performance not evaluated.",
                "current_metrics": None,
                "degradation": None,
            }
        valid_mask = ~np.isnan(encoded)
        excluded_count = int((~valid_mask).sum())
        y_true = encoded[valid_mask].astype(int)

        if len(y_true) < 5:
            return {
                "labels_available": False,
                "status": "INSUFFICIENT_LABELS",
                "message": f"Only {len(y_true)} non-null labels found. Minimum 5 required for evaluation.",
                "evaluated_samples": len(y_true),
                "excluded_missing_labels": excluded_count,
                "current_metrics": None,
                "degradation": None,
            }

        y_eval_pred = y_pred[valid_mask]
        unique_classes = np.unique(y_true)

        # Single-class evaluation window handling
        if len(unique_classes) < 2:
            acc = float(accuracy_score(y_true, y_eval_pred))
            f1 = float(f1_score(y_true, y_eval_pred, average="macro", zero_division=0))
            prec = float(precision_score(y_true, y_eval_pred, average="macro", zero_division=0))
            rec = float(recall_score(y_true, y_eval_pred, average="macro", zero_division=0))
            curr = {
                "accuracy": round(acc, 4),
                "macro_f1": round(f1, 4),
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "roc_auc": None,
            }
            clean_curr = {k: v for k, v in curr.items() if v is not None and isinstance(v, (int, float))}
            clean_base = {k: v for k, v in (baseline_metrics or {}).items() if v is not None and isinstance(v, (int, float))}
            deg = calculate_performance_degradation(clean_base, clean_curr) if clean_base else {}
            # U3: resamplable evidence for the decision's confidence (bootstrap of absolute macro-F1 degradation)
            deg_boot = (
                bootstrap_degradation(y_true, y_eval_pred, clean_base["macro_f1"])
                if clean_base.get("macro_f1") else None
            )
            return {
                "labels_available": True,
                "status": "EVALUATED_SINGLE_CLASS",
                "evaluated_samples": len(y_true),
                "excluded_missing_labels": excluded_count,
                "current_metrics": curr,
                "baseline_metrics": baseline_metrics,
                "degradation": {k: round(v, 4) for k, v in deg.items()},
            "degradation_bootstrap": deg_boot,
                "warning": "Only 1 class observed in evaluation window; ROC-AUC is statistically undefined.",
            }

        # Multi-class or binary evaluation
        acc = float(accuracy_score(y_true, y_eval_pred))
        f1 = float(f1_score(y_true, y_eval_pred, average="macro", zero_division=0))
        prec = float(precision_score(y_true, y_eval_pred, average="macro", zero_division=0))
        rec = float(recall_score(y_true, y_eval_pred, average="macro", zero_division=0))

        roc_auc = None
        if y_proba is not None:
            try:
                y_eval_proba = y_proba[valid_mask]
                if len(unique_classes) == 2 and y_eval_proba.shape[1] >= 2:
                    roc_auc = float(roc_auc_score(y_true, y_eval_proba[:, 1]))
                elif len(unique_classes) > 2:
                    roc_auc = float(roc_auc_score(y_true, y_eval_proba, multi_class="ovr"))
            except Exception:
                roc_auc = None

        curr = {
            "accuracy": round(acc, 4),
            "macro_f1": round(f1, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
        }
        if roc_auc is not None:
            curr["roc_auc"] = round(roc_auc, 4)

        clean_curr = {k: v for k, v in curr.items() if v is not None and isinstance(v, (int, float))}
        clean_base = {k: v for k, v in (baseline_metrics or {}).items() if v is not None and isinstance(v, (int, float))}
        deg = calculate_performance_degradation(clean_base, clean_curr) if clean_base else {}
        # U3: resamplable evidence for the decision's confidence (bootstrap of absolute macro-F1 degradation)
        deg_boot = (
            bootstrap_degradation(y_true, y_eval_pred, clean_base["macro_f1"])
            if clean_base.get("macro_f1") else None
        )

        return {
            "labels_available": True,
            "status": "EVALUATED",
            "evaluated_samples": len(y_true),
            "excluded_missing_labels": excluded_count,
            "current_metrics": curr,
            "baseline_metrics": baseline_metrics,
            "degradation": {k: round(v, 4) for k, v in deg.items()},
            "degradation_bootstrap": deg_boot,
        }

    def _record_failed_run(
        self,
        project_id: str,
        user_id: str,
        run_id: str,
        error_message: str,
    ) -> None:
        """Audits failed monitoring attempts in repository without marking them completed."""
        try:
            self.repo.store_monitoring_run(
                project_id=project_id,
                user_id=user_id,
                status="FAILED",
                error_message=error_message,
                run_id=run_id,
            )
        except Exception as exc:
            logger.warning(f"Failed to record monitoring run audit: {exc}")



def _canonical_label(value: Any) -> str:
    """Canonical string form so 1, 1.0 and "1" compare equal, matching LabelEncoder class strings."""
    try:
        f = float(value)
        if np.isfinite(f) and f == int(f):
            return str(int(f))
        return repr(f)
    except (TypeError, ValueError):
        return str(value).strip()


def _encode_labels(
    y_raw: pd.Series,
    target_classes: Optional[List[str]],
    model: Any,
) -> Tuple[Optional[np.ndarray], str]:
    """Maps raw labels to the model's encoded class indices; unknown or missing labels become NaN.

    Returns (encoded_array_or_None, status). None means labels cannot be trusted for evaluation.
    """
    if target_classes:
        lookup = {_canonical_label(c): i for i, c in enumerate(target_classes)}
        encoded = np.array(
            [lookup.get(_canonical_label(v), np.nan) if pd.notna(v) else np.nan for v in y_raw],
            dtype=float,
        )
        if np.all(np.isnan(encoded)) and y_raw.notna().any():
            return None, "LABELS_UNMAPPABLE"
        return encoded, "MAPPED_VIA_TRAINING_CLASSES"

    # Legacy champions without a recorded class list: raw labels are usable only if they are
    # already the encoded integers 0..k-1 the model predicts.
    model_classes = getattr(model, "classes_", None)
    numeric = pd.to_numeric(y_raw, errors="coerce")
    if model_classes is not None and numeric[y_raw.notna()].notna().all():
        allowed = {int(c) for c in np.asarray(model_classes).ravel() if float(c) == int(c)}
        values = numeric.dropna()
        if len(values) and (values == values.round()).all() and set(values.astype(int)).issubset(allowed):
            return numeric.to_numpy(dtype=float), "LEGACY_ASSUMED_ENCODED"
    return None, "LABELS_UNMAPPABLE"

# Global monitoring service singleton
monitoring_service = DriftMonitoringService()
