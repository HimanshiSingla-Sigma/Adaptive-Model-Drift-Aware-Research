"""Compiled LangGraph Agentic Workflow for AMDA."""

from __future__ import annotations
from typing import Dict, Any, Literal
from langgraph.graph import StateGraph, START, END

from .state import AgentState
from .nodes import (
    validate_data_node,
    calculate_drift_node,
    evaluate_performance_node,
    evaluate_policy_node,
    execute_action_node,
    validate_candidate_node,
    generate_xai_node,
    groq_explanation_node,
    audit_persistence_node,
)


def route_after_validation(state: AgentState) -> Literal["calculate_drift", "audit_persistence"]:
    """Routes based on data quality validation status."""
    if state.get("data_quality_valid", False):
        return "calculate_drift"
    return "audit_persistence"


def route_after_policy(state: AgentState) -> Literal["execute_action", "generate_xai"]:
    """Routes based on deterministic policy decision."""
    action = state.get("selected_action", "SKIP")
    if action in ("RETRAIN", "UPDATE", "REUSE"):
        return "execute_action"
    return "generate_xai"


def route_after_execution(state: AgentState) -> Literal["validate_candidate", "generate_xai"]:
    """Routes based on whether a candidate model was generated for validation."""
    if state.get("candidate_model") is not None:
        return "validate_candidate"
    return "generate_xai"


def create_amda_graph() -> Any:
    """Builds and compiles the complete AMDA LangGraph workflow."""
    builder = StateGraph(AgentState)

    # Register Nodes
    builder.add_node("validate_data", validate_data_node)
    builder.add_node("calculate_drift", calculate_drift_node)
    builder.add_node("evaluate_performance", evaluate_performance_node)
    builder.add_node("evaluate_policy", evaluate_policy_node)
    builder.add_node("execute_action", execute_action_node)
    builder.add_node("validate_candidate", validate_candidate_node)
    builder.add_node("generate_xai", generate_xai_node)
    builder.add_node("groq_explanation", groq_explanation_node)
    builder.add_node("audit_persistence", audit_persistence_node)

    # Define Linear & Conditional Edges
    builder.add_edge(START, "validate_data")

    builder.add_conditional_edges(
        "validate_data",
        route_after_validation,
        {
            "calculate_drift": "calculate_drift",
            "audit_persistence": "audit_persistence",
        },
    )

    builder.add_edge("calculate_drift", "evaluate_performance")
    builder.add_edge("evaluate_performance", "evaluate_policy")

    builder.add_conditional_edges(
        "evaluate_policy",
        route_after_policy,
        {
            "execute_action": "execute_action",
            "generate_xai": "generate_xai",
        },
    )

    builder.add_conditional_edges(
        "execute_action",
        route_after_execution,
        {
            "validate_candidate": "validate_candidate",
            "generate_xai": "generate_xai",
        },
    )

    builder.add_edge("validate_candidate", "generate_xai")
    builder.add_edge("generate_xai", "groq_explanation")
    builder.add_edge("groq_explanation", "audit_persistence")
    builder.add_edge("audit_persistence", END)

    # Compile the graph
    graph = builder.compile()
    return graph
