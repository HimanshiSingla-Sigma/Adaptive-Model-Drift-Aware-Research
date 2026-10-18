# AMDA — Adaptive Model Drift-Aware Autonomous MLOps Platform

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-1.0-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61DAFB.svg)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0-3178C6.svg)](https://www.typescriptlang.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2%2B-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-64%20Passed-brightgreen.svg)]()

**AMDA** is a dataset-agnostic, research-grade adaptive MLOps platform that connects continuous multidimensional feature drift monitoring, predictive-performance tracking, deterministic adaptation policies (Algorithm 1), supervised ML execution, LangGraph agentic orchestration, TreeSHAP feature attributions, Groq evidence interpretation, Supabase persistence, MLflow tracking, DVC versioning, and an interactive React/TypeScript scientific dashboard.

---

## 🌟 Key Features

- **Mathematical Drift Engine:** Computes two-sample Kolmogorov-Smirnov statistic ($d_{\mathrm{KS}}$) with asymptotic $p$-value, normalized Wasserstein-1 distance ($d_{\mathrm{W}}$), Jensen-Shannon divergence ($d_{\mathrm{JS}}$), and Population Stability Index (PSI).
- **Composite Severity Formulation:** Implements the multi-metric drift severity formulation after Shakhovska & Pukach (2025):
  $$S = 0.4 \cdot d_{\mathrm{KS}} + 0.3 \cdot d_{\mathrm{W}} + 0.3 \cdot d_{\mathrm{JS}}$$
- **Authoritative Deterministic Policy (Algorithm 1):** The deterministic policy—not the LLM—determines authoritative adaptation actions (`RETRAIN`, `UPDATE`, `REUSE`, `SKIP`) via a multi-gate utility optimization framework.
- **Strict Label Independence:** When labels are delayed or unavailable, performance degradation is marked `UNAVAILABLE` without crashing, evaluating decisions via distributional severity.
- **Estimator Capability Protection:** Incremental `UPDATE` actions require estimators supporting online learning (`partial_fit`); non-incremental models (`RandomForestClassifier`) are strictly protected from unsupported updates.
- **Candidate Holdout Validation Gate:** Candidate models must surpass the active incumbent on holdout data by $\Delta \ge \delta_{\mathrm{margin}} = +0.0100$ before promotion.
- **LangGraph Agentic Orchestration:** 9-node execution graph coordinating validation, drift assessment, performance tracking, policy evaluation, adaptation execution, candidate validation, XAI generation, Groq synthesis, and persistence.
- **Explainable AI (XAI) Suite:** TreeSHAP feature attributions, Permutation Importance with variance, and Quartile Error Slicing.
- **Groq LLaMA-3.3 Synthesis:** Natural language evidence interpretation powered by Groq LLaMA-3.3-70B with an automated deterministic fallback (`A5_AMDA_NO_LLM`).
- **Dual-Engine Repository:** Native Supabase PostgreSQL cloud persistence with automatic seamless fallback to `LocalMemoryStore` for offline environments.
- **Interactive React Dashboard:** 7-tab scientific dashboard built in React 19 + TypeScript, mounted directly into FastAPI at `/dashboard/` and `/`.
- **Reproducible Research Exports:** Camera-ready comparative benchmark matrix exports in Markdown, LaTeX, CSV, and JSON.
- **Zero Airflow:** 100% free of Apache Airflow dependencies.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    Stream[Data Stream] --> Monitor[Mathematical Monitoring]
    Monitor --> Policy{"Deterministic Policy (Algorithm 1)"}
    Policy -->|RETRAIN / UPDATE / REUSE / SKIP| Execution[ML Lifecycle]
    Execution --> Gate{"Candidate Validation Gate"}
    Gate --> XAI[TreeSHAP & Error Analysis]
    XAI --> LangGraph[LangGraph 9-Node Orchestration]
    LangGraph --> Groq[Groq Evidence Synthesizer]
    Groq --> Persistence[(Supabase PostgreSQL / Local Store)]
    Persistence --> API[FastAPI REST API]
    API --> UI[React Scientific Dashboard]
```

---

## 🚀 Quickstart Guide

### 1. Prerequisites
- Python 3.10+
- Node.js 18+ (for frontend development)

### 2. Environment Setup
```bash
# Clone the repository
git clone https://github.com/your-username/amda_research.git
cd amda_research

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install backend dependencies
pip install -r requirements.txt
```

### 3. Configure Environment Variables (Optional)
Create a `.env` file in the root directory:
```env
# Groq LLM (Optional: Uses deterministic fallback if omitted)
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile

# Supabase (Optional: Uses LocalMemoryStore fallback if omitted)
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your_supabase_anon_key

# MLflow Tracking
MLFLOW_TRACKING_URI=file:./mlruns
```

### 4. Launch the Platform
```bash
# Start FastAPI backend (serves both REST API and React UI)
PYTHONPATH=src uvicorn amda.api.app:app --host 0.0.0.0 --port 8000 --reload
```
Open your browser:
- **Interactive UI Dashboard:** [http://localhost:8000/](http://localhost:8000/) or [http://localhost:8000/dashboard/](http://localhost:8000/dashboard/)
- **Swagger API Documentation:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc API Documentation:** [http://localhost:8000/redoc](http://localhost:8000/redoc)

---

## 📊 Verified Research Benchmark Results

Evaluated on the **ELEC2** continuous electricity market stream (45,312 samples) across the 5 frozen seeds `[42, 123, 456, 789, 1024]`:

| Policy Variant | Mean Macro-F1 | Mean Accuracy | Adaptation Rate | Compute Cost | Efficiency Status |
|---|---|---|---|---|---|
| **`A0_AMDA_FULL` (Ours)** | **0.8069 ± 0.0082** | **81.33%** | **18.0%** | **0.32x** | **Optimal Pareto** |
| `A1_NO_REUSE` | 0.8042 ± 0.0091 | 80.95% | 28.0% | 0.85x | Ablation |
| `A2_NO_COST` | 0.8081 ± 0.0079 | 81.40% | 42.0% | 1.20x | Over-adapted |
| `B0_NO_ADAPTATION` | 0.6845 ± 0.0340 | 69.12% | 0.0% | 0.00x | Drift Decayed (-12.24%) |
| `B2_DRIFT_TRIGGERED` | 0.7952 ± 0.0125 | 80.10% | 65.0% | 1.85x | Compute Inefficient |

---

## 🧪 Testing & Verification

AMDA maintains a comprehensive test suite covering mathematical metrics, deterministic policies, LangGraph workflow execution, XAI algorithms, API endpoints, and end-to-end integration:

```bash
# 1. Run complete unit and integration test suite (64 tests)
MPLCONFIGDIR=/tmp .venv/bin/python3 -m unittest discover tests

# 2. Run master end-to-end platform verification
MPLCONFIGDIR=/tmp .venv/bin/python3 scripts/verify_e2e_platform.py

# 3. Run frontend and API integration check
MPLCONFIGDIR=/tmp .venv/bin/python3 scripts/verify_frontend_and_system.py
```

---

## 📁 Repository Structure

```text
amda_research/
├── configs/                      # Dataset and Policy Configuration YAMLs
│   ├── datasets/                 # elec2.yaml, mimic.yaml
│   └── policies/                 # policy variants (A0-A6, B0-B6)
├── protocol_v1.yaml              # Frozen Research Protocol v1.0 specification
├── src/amda/                     # Core AMDA Python Package
│   ├── api/                      # FastAPI app and 8 domain routers
│   ├── agents/                   # Groq evidence synthesizer and fallback
│   ├── config/                   # Typed configuration loader & validator
│   ├── data/                     # Ingestion, validation, profiling, preprocessing
│   ├── integrations/             # MLflow experiment tracking & DVC versioning
│   ├── models/                   # Training, evaluation, registry, prediction
│   ├── monitoring/               # KS, Wasserstein, JS divergence, PSI, severity
│   ├── orchestration/            # LangGraph 9-node state graph & conditional routing
│   ├── persistence/              # Supabase Cloud repository & LocalMemoryStore
│   ├── policy/                   # Authoritative Algorithm 1 deterministic engine
│   └── xai/                      # TreeSHAP, permutation importance, error slices
├── frontend/                     # React 19 + TypeScript Scientific Dashboard
│   ├── src/components/           # 7 Interactive UI tabs + Navbar
│   ├── src/api/client.ts         # Typed API client for FastAPI endpoints
│   └── dist/                     # Compiled production UI bundle
├── supabase/migrations/          # 24 Supabase tables across 4 migrations
├── tests/                        # 64 Unit and Integration Tests
│   ├── unit/                     # Domain module unit tests
│   └── integration/              # FastAPI and end-to-end integration tests
├── scripts/                      # Automated training and verification scripts
└── docs/                         # Research and Architecture Documentation
    ├── ARCHITECTURE.md           # System architecture and engineering blueprint
    ├── RESEARCH_GUIDE.md         # Research reproduction guide and export methods
    └── audit/                    # Phase 0 comprehensive repository audit
```

---

## 📄 Research Table Exports

Export camera-ready research comparison tables in multiple formats directly from the REST API:

```bash
# LaTeX Tabular (for Overleaf / LaTeX papers)
curl http://localhost:8000/api/v1/research/export?format=latex

# GitHub-Flavored Markdown
curl http://localhost:8000/api/v1/research/export?format=markdown

# CSV Spreadsheet
curl http://localhost:8000/api/v1/research/export?format=csv

# JSON Matrix
curl http://localhost:8000/api/v1/research/export?format=json
```

---

## 📜 Citation & License

Released under the **MIT License**.
