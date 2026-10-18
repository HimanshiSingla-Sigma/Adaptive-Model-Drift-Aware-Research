# AMDA — SYSTEM ARCHITECTURE SPECIFICATION

**Document Version:** 1.0.0  
**Phase:** 1 (Architecture & System Design)  
**Date:** October 18, 2026  

---

## 1. System Overview

AMDA (Adaptive Model Drift-Aware Autonomous MLOps Platform) is a mathematically grounded, dataset-agnostic adaptive machine learning operations framework. The system combines multi-criteria distributional drift detection, predictive-performance tracking, deterministic 4-action adaptation policies, candidate model validation, LangGraph workflow orchestration, Groq LLM natural language interpretation, and Supabase PostgreSQL persistence.

### Fundamental Separation of Concerns
1. **Mathematical Authority:** Python, NumPy, SciPy, and scikit-learn compute all numerical drift metrics (KS, Wasserstein, JS, PSI), performance metrics, and degradation calculations.
2. **Decision Authority:** The deterministic AMDA policy engine—**not the LLM**—evaluates evidence and determines the authoritative action among `RETRAIN`, `UPDATE`, `REUSE`, and `SKIP`.
3. **Execution Layer:** The ML execution engine carries out and validates the permitted action against holdout data and compatibility constraints before promotion.
4. **Agent Orchestration:** LangGraph coordinates pipeline nodes, state transitions, tool calls, and conditional branches.
5. **LLM Role:** Groq (via LangChain) interprets verified evidence, summarizes monitoring results, and generates human-readable decision explanations. The LLM cannot alter policy thresholds, invent evidence, bypass validation gates, or alter research table values.
6. **Persistence:** Supabase PostgreSQL maintains immutable lineage, monitoring history, policy versions, decisions, executions, and security audit logs.
7. **Research Reporting:** A specialized reporting pipeline reconciles raw experiment artifacts into LaTeX, Markdown, and CSV tables for publication.

---

## 2. Global Architecture Diagram

```mermaid
flowchart TD
    subgraph Client["Presentation & Client Layer"]
        UI["React + TypeScript Dashboard"]
        CLI["AMDA Research CLI / Scripts"]
    end

    subgraph API["Backend API Layer (FastAPI)"]
        RouterProjects["/api/v1/projects"]
        RouterDatasets["/api/v1/datasets"]
        RouterModels["/api/v1/models"]
        RouterMonitoring["/api/v1/monitoring"]
        RouterPolicy["/api/v1/policies"]
        RouterWorkflows["/api/v1/workflows"]
        RouterResearch["/api/v1/research"]
    end

    subgraph CoreEngine["Core Mathematical & Operational Engine"]
        Ingest["Dataset Profiling & Schema Validator"]
        MLTrain["Supervised ML Lifecycle (CV, Tuning, Eval)"]
        DriftMon["Multi-Criteria Drift Engine (KS, W1, JS, PSI)"]
        PerfMon["Predictive Performance Monitor"]
        Severity["Severity Aggregator (Shakhovska & Pukach 2025)"]
        DetPolicy["Authoritative Deterministic Policy Engine"]
        CandVal["Candidate Validator & Holdout Gate"]
    end

    subgraph Orchestration["Agentic Orchestration Layer"]
        LG["LangGraph StateGraph Engine"]
        Groq["Groq LLM Integration (Llama-3.3-70B)"]
        Tools["Typed Toolset (Drift, Policy, Registry, XAI)"]
    end

    subgraph Persistence["Persistence & Storage Layer"]
        SupabaseDB[(Supabase PostgreSQL 24 Tables)]
        RLS["Row-Level Security Policies"]
        Storage["Supabase / Artifact Storage (Joblib, CSV)"]
        MLflow["MLflow Tracking & Model Registry"]
        DVC["DVC Data & Pipeline Versioning"]
    end

    Client --> API
    API --> CoreEngine
    API --> Orchestration
    CoreEngine --> Persistence
    Orchestration --> CoreEngine
    Orchestration --> Persistence
    Orchestration --> Groq
```

---

## 3. Component Responsibilities

| Subsystem | Primary Python Package | Responsibilities | Dependencies |
|---|---|---|---|
| **Configuration** | `src/amda/config/` | Immutable `protocol_v1.yaml`, dataset configs, policy configs, validation models | None (zero-dependency fallback) |
| **Data Engine** | `src/amda/data/` | Ingestion, profiling, leakage-safe preprocessing, feature selection, PCA | pandas, numpy, scikit-learn |
| **Model Engine** | `src/amda/models/` | Baseline and tuned training, CV, holdout evaluation, packaging | scikit-learn, xgboost, joblib |
| **Monitoring** | `src/amda/monitoring/` | KS, Wasserstein-1, JS, PSI, aggregate severity, degradation $\Delta_t$ | scipy, numpy |
| **Policy Engine** | `src/amda/policy/` | 4-action logic (`RETRAIN`, `UPDATE`, `REUSE`, `SKIP`), utility, compatibility | Python standard library |
| **Agent Layer** | `src/amda/agents/` | LangGraph StateGraph, tool nodes, Groq interpretation, fallback | langgraph, langchain-groq |
| **Explainability** | `src/amda/explainability/` | SHAP, permutation importance, class error analysis, decision explanations | shap, scikit-learn |
| **Research Reporting** | `src/amda/reporting/` | Artifact discovery, run reconciliation, statistical tests, LaTeX/CSV export | scipy, pandas, numpy |
| **API Layer** | `src/amda/api/` | REST API routes, Pydantic validation, dependency injection, auth verification | fastapi, pydantic |
| **Persistence** | `src/amda/persistence/` | Supabase repositories, audit logging, model lineage | supabase-py |
