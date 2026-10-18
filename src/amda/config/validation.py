"""AMDA Typed Configuration Validation Models."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional


@dataclass(frozen=True)
class KolmogorovSmirnovConfig:
    weight: float = 0.40
    alpha_significance: float = 0.05
    description: str = "Two-sample supremum CDF distance"


@dataclass(frozen=True)
class WassersteinConfig:
    weight: float = 0.30
    normalization_method: str = "pooled_range"
    description: str = "Scaled Earth Mover's Distance"


@dataclass(frozen=True)
class JensenShannonConfig:
    weight: float = 0.30
    logarithm_base: int = 2
    laplace_smoothing: float = 1e-7
    binning_strategy: str = "quantile"
    bin_count: int = 10
    description: str = "Symmetric bounded divergence over empirical feature histograms"


@dataclass(frozen=True)
class PSIConfig:
    bin_count: int = 10
    zero_smoothing: float = 1e-4
    threshold_stable: float = 0.10
    threshold_moderate: float = 0.25
    description: str = "Population Stability Index"


@dataclass(frozen=True)
class DriftConfig:
    kolmogorov_smirnov: KolmogorovSmirnovConfig = field(default_factory=KolmogorovSmirnovConfig)
    wasserstein_1: WassersteinConfig = field(default_factory=WassersteinConfig)
    jensen_shannon: JensenShannonConfig = field(default_factory=JensenShannonConfig)
    population_stability_index: PSIConfig = field(default_factory=PSIConfig)


@dataclass(frozen=True)
class SeverityConfig:
    formula: str = "S = alpha * d_KS + beta * d_W + gamma * d_JS"
    alpha: float = 0.40
    beta: float = 0.30
    gamma: float = 0.30
    theta_1: float = 0.05
    theta_2: float = 0.10
    alternative_theta_2: float = 0.15


@dataclass(frozen=True)
class CostConfig:
    c_retrain: float = 1.00
    c_update: float = 0.30
    c_reuse: float = 0.10
    c_skip: float = 0.00
    c_stale: float = 0.20
    lambda_tradeoff: float = 0.50


@dataclass(frozen=True)
class ProtocolConfig:
    version: str
    name: str
    seeds: List[int]
    drift: DriftConfig
    severity: SeverityConfig
    costs: CostConfig
    actions: List[str]
    scenarios: List[Dict[str, Any]]
    policy_variants: List[Dict[str, Any]]
    min_sample_count: int = 50
    min_update_sample_count: int = 30
    tau_perf_moderate: float = 0.05
    tau_perf_severe: float = 0.10
    min_performance_gain_margin: float = 0.01

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ProtocolConfig:
        proto = data.get("protocol", {})
        repro = data.get("reproducibility", {})
        drift_data = data.get("drift_detection", {})
        sev_data = data.get("severity_assessment", {})
        cost_data = data.get("adaptation_costs", {})
        perf_data = data.get("predictive_performance", {})
        cand_data = data.get("candidate_validation", {})
        win_data = data.get("data_windows", {})

        ks_cfg = KolmogorovSmirnovConfig(
            weight=float(drift_data.get("kolmogorov_smirnov", {}).get("weight", 0.40)),
            alpha_significance=float(drift_data.get("kolmogorov_smirnov", {}).get("alpha_significance", 0.05)),
        )
        w_cfg = WassersteinConfig(
            weight=float(drift_data.get("wasserstein_1", {}).get("weight", 0.30)),
            normalization_method=str(drift_data.get("wasserstein_1", {}).get("normalization_method", "pooled_range")),
        )
        js_cfg = JensenShannonConfig(
            weight=float(drift_data.get("jensen_shannon", {}).get("weight", 0.30)),
            logarithm_base=int(drift_data.get("jensen_shannon", {}).get("logarithm_base", 2)),
            laplace_smoothing=float(drift_data.get("jensen_shannon", {}).get("laplace_smoothing", 1e-7)),
            bin_count=int(drift_data.get("jensen_shannon", {}).get("bin_count", 10)),
        )
        psi_cfg = PSIConfig(
            bin_count=int(drift_data.get("population_stability_index", {}).get("bin_count", 10)),
            zero_smoothing=float(drift_data.get("population_stability_index", {}).get("zero_smoothing", 1e-4)),
            threshold_stable=float(drift_data.get("population_stability_index", {}).get("threshold_stable", 0.10)),
            threshold_moderate=float(drift_data.get("population_stability_index", {}).get("threshold_moderate", 0.25)),
        )

        weights = sev_data.get("weights", {})
        thresholds = sev_data.get("thresholds", {})
        sev_cfg = SeverityConfig(
            alpha=float(weights.get("alpha", 0.40)),
            beta=float(weights.get("beta", 0.30)),
            gamma=float(weights.get("gamma", 0.30)),
            theta_1=float(thresholds.get("theta_1", 0.05)),
            theta_2=float(thresholds.get("theta_2", 0.10)),
            alternative_theta_2=float(sev_data.get("alternative_theta_2_caption", 0.15)),
        )

        cost_cfg = CostConfig(
            c_retrain=float(cost_data.get("c_retrain", 1.00)),
            c_update=float(cost_data.get("c_update", 0.30)),
            c_reuse=float(cost_data.get("c_reuse", 0.10)),
            c_skip=float(cost_data.get("c_skip", 0.00)),
            c_stale=float(cost_data.get("c_stale", 0.20)),
            lambda_tradeoff=float(cost_data.get("lambda_tradeoff", 0.50)),
        )

        deg_thresh = perf_data.get("degradation_thresholds", {})

        return cls(
            version=str(proto.get("version", "1.0.0")),
            name=str(proto.get("name", "AMDA_Standard_Research_Protocol")),
            seeds=[int(s) for s in repro.get("seeds", [42, 123, 456, 789, 1024])],
            drift=DriftConfig(ks_cfg, w_cfg, js_cfg, psi_cfg),
            severity=sev_cfg,
            costs=cost_cfg,
            actions=[str(a) for a in data.get("actions", ["RETRAIN", "UPDATE", "REUSE", "SKIP"])],
            scenarios=data.get("scenarios", []),
            policy_variants=data.get("policy_variants", []),
            min_sample_count=int(win_data.get("min_sample_count", 50)),
            min_update_sample_count=int(win_data.get("min_update_sample_count", 30)),
            tau_perf_moderate=float(deg_thresh.get("tau_perf_moderate", 0.05)),
            tau_perf_severe=float(deg_thresh.get("tau_perf_severe", 0.10)),
            min_performance_gain_margin=float(cand_data.get("min_performance_gain_margin", 0.01)),
        )


@dataclass(frozen=True)
class DatasetConfig:
    name: str
    display_name: str
    task_type: str
    source_file: str
    target_column: str
    positive_class: Any
    negative_class: Any
    class_mapping: Dict[str, int]
    raw_columns: List[Dict[str, Any]]
    preprocessing: Dict[str, Any]
    split_strategy: Dict[str, Any]
    evaluation: Dict[str, Any]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> DatasetConfig:
        ds = data.get("dataset", {})
        tgt = data.get("target", {})
        feats = data.get("features", {})
        return cls(
            name=str(ds.get("name", "unnamed_dataset")),
            display_name=str(ds.get("display_name", "")),
            task_type=str(ds.get("task_type", "binary_classification")),
            source_file=str(ds.get("source_file", "")),
            target_column=str(tgt.get("name", "target")),
            positive_class=tgt.get("positive_class"),
            negative_class=tgt.get("negative_class"),
            class_mapping=tgt.get("class_mapping", {}),
            raw_columns=feats.get("raw_columns", []),
            preprocessing=data.get("preprocessing", {}),
            split_strategy=data.get("split_strategy", {}),
            evaluation=data.get("evaluation", {}),
        )


@dataclass(frozen=True)
class PolicyConfig:
    variant: str
    name: str
    version: str
    description: str
    weights: Dict[str, Any]
    thresholds: Dict[str, Any]
    costs: Dict[str, float]
    constraints: Dict[str, Any]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> PolicyConfig:
        p = data.get("policy", {})
        return cls(
            variant=str(p.get("variant", "A0")),
            name=str(p.get("name", "AMDA_FULL")),
            version=str(p.get("version", "1.0.0")),
            description=str(p.get("description", "")),
            weights=data.get("weights", {}),
            thresholds=data.get("thresholds", {}),
            costs=data.get("costs", {}),
            constraints=data.get("constraints", {}),
        )
