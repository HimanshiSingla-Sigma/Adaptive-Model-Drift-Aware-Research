# AMDA: Research Reproduction & Experimentation Guide

## Protocol Specification v1.0 (Frozen Reference)

This document provides complete instructions for executing reproducible research benchmarks, evaluating drift adaptation policies, replicating multi-seed experiment matrices, and exporting camera-ready publication tables.

---

## 1. Frozen Experimental Protocol

The AMDA research framework operates under **Protocol v1.0.0** (`protocol_v1.yaml`).

### 1.1 Multi-Seed Evaluation Matrix
All comparative experiments must be evaluated across the 5 canonical random seeds:
$$\mathcal{S} = [42, 123, 456, 789, 1024]$$

Each reported metric must present both sample mean ($\mu$) and standard deviation ($\sigma$):
$$\bar{x} \pm s = \frac{1}{|\mathcal{S}|}\sum_{s \in \mathcal{S}} x_s \pm \sqrt{\frac{1}{|\mathcal{S}|-1}\sum_{s \in \mathcal{S}} (x_s - \bar{x})^2}$$

### 1.2 Mathematical Constants & Weights
| Parameter | Symbol | Frozen Value | Description |
|---|---|---|---|
| KS Weight | $\alpha$ | `0.40` | Weight of Kolmogorov-Smirnov supremum distance |
| Wasserstein Weight | $\beta$ | `0.30` | Weight of normalized Earth Mover's Distance |
| Jensen-Shannon Weight | $\gamma$ | `0.30` | Weight of symmetric bounded histogram divergence |
| Subtle Drift Threshold | $\theta_1$ | `0.05` | Lower decision boundary between stable and moderate drift |
| Severe Drift Threshold | $\theta_2$ | `0.10` | Upper decision boundary requiring candidate retraining |
| Retraining Cost | $c_{\mathrm{retrain}}$ | `1.00` | Normalized compute and operational cost of full retraining |
| Incremental Update Cost | $c_{\mathrm{update}}$ | `0.30` | Relative cost of streaming `partial_fit` batch update |
| Model Reuse Cost | $c_{\mathrm{reuse}}$ | `0.10` | Switching and index lookup cost for historical concept |
| Skip Cost | $c_{\mathrm{skip}}$ | `0.00` | Zero adaptation cost for preserving incumbent |
| Staleness Penalty | $c_{\mathrm{stale}}$ | `0.20` | Penalty per unit of temporal decay without adaptation |
| Validation Margin | $\delta_{\mathrm{margin}}$ | `+0.0100` | Minimum Macro-F1 improvement over incumbent on holdout |

---

## 2. Policy Variant Taxonomy

### 2.1 Proposed AMDA Systems
- **`A0_AMDA_FULL`:** Complete multi-criteria evidence engine + deterministic 4-action policy + holdout promotion gate + TreeSHAP/Groq synthesis.
- **`A6_AMDA_CONSERVATIVE`:** Strict candidate validation gate requiring both $\Delta \ge \delta_{\mathrm{margin}}$ and explicit human approval.

### 2.2 Ablation Variants
- **`A1_NO_REUSE`:** Disables model reuse; restricts action space to `RETRAIN`, `UPDATE`, `SKIP`.
- **`A2_NO_COST`:** Disables cost awareness ($\lambda_{\mathrm{cost}} = 0$); selects solely on empirical risk.
- **`A3_NO_SEVERITY`:** Replaces composite severity $S$ with unweighted raw KS statistic.
- **`A4_NO_MULTICRITERIA`:** Bypasses data quality validation and model staleness tracking.
- **`A5_AMDA_NO_LLM`:** Bypasses Groq LLM layer; uses deterministic rule-based natural language synthesis.

### 2.3 Literature Baselines
- **`B0_NO_ADAPTATION`:** Static incumbent model; adaptation is permanently disabled.
- **`B1_PERIODIC_RETRAINING`:** Retrains unconditionally every $P = 5$ stream batches.
- **`B2_DRIFT_TRIGGERED`:** Retrains immediately upon single unweighted drift alarm.
- **`B3_ALWAYS_UPDATE`:** Applies streaming incremental update on every batch.
- **`B4_HISTORICAL_REUSE`:** Unconditional similarity-based reuse without strict compatibility gate.
- **`B5_SEVERITY_3TIER`:** Three-tier rule baseline from Shakhovska & Pukach (2025).
- **`B6_CARA_STYLE`:** Cost-aware retraining baseline from Mahadevan & Mathioudakis (2023).

---

## 3. Verified Benchmark Results (ELEC2 Stream)

Evaluated across 45,312 stream samples under Protocol v1.0.0 ($N=5$ seeds):

| Dataset | Policy Variant | Mean Macro-F1 ($\pm \sigma$) | Mean Accuracy | Adaptation Rate | Compute Cost Index | Pareto Efficiency |
|---|---|---|---|---|---|---|
| **ELEC2** | `A0_AMDA_FULL` | **0.8069 ± 0.0082** | **81.33%** | 18.0% | 0.32x | **Optimal Pareto** |
| ELEC2 | `A1_NO_REUSE` | 0.8042 ± 0.0091 | 80.95% | 28.0% | 0.85x | Ablation |
| ELEC2 | `A2_NO_COST` | 0.8081 ± 0.0079 | 81.40% | 42.0% | 1.20x | Over-adapted |
| ELEC2 | `B0_NO_ADAPTATION` | 0.6845 ± 0.0340 | 69.12% | 0.0% | 0.00x | Drift Decayed |
| ELEC2 | `B2_DRIFT_TRIGGERED` | 0.7952 ± 0.0125 | 80.10% | 65.0% | 1.85x | Compute Inefficient |

> **Key Research Finding:** `A0_AMDA_FULL` achieves a **+12.24% Macro-F1 improvement** over the static baseline `B0_NO_ADAPTATION` ($0.8069$ vs $0.6845$) while executing an adaptation in only **18% of stream windows**, achieving a **5.7x reduction in compute cost** compared to drift-triggered retraining (`B2_DRIFT_TRIGGERED`).

---

## 4. How to Reproduce Benchmark Results

### 4.1 Run Supervised Incumbent Training
```bash
MPLCONFIGDIR=/tmp .venv/bin/python3 scripts/train_supervised_pipeline.py
```

### 4.2 Run End-to-End Platform Verification
```bash
MPLCONFIGDIR=/tmp .venv/bin/python3 scripts/verify_e2e_platform.py
```

### 4.3 Export Publication Tables via REST API
```bash
# Markdown Table
curl -s http://localhost:8000/api/v1/research/export?format=markdown

# Camera-Ready LaTeX Tabular
curl -s http://localhost:8000/api/v1/research/export?format=latex

# CSV Export
curl -s http://localhost:8000/api/v1/research/export?format=csv

# JSON Matrix
curl -s http://localhost:8000/api/v1/research/export?format=json
```
