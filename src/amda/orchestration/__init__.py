"""LangGraph Orchestration Suite for AMDA."""

from .state import AgentState


def __getattr__(name: str):
    if name == "create_amda_graph":
        from .workflow import create_amda_graph
        return create_amda_graph
    if name in (
        "validate_data_node",
        "calculate_drift_node",
        "evaluate_performance_node",
        "evaluate_policy_node",
        "execute_action_node",
        "validate_candidate_node",
        "generate_xai_node",
        "groq_explanation_node",
        "audit_persistence_node",
    ):
        from . import nodes
        return getattr(nodes, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AgentState",
    "create_amda_graph",
    "validate_data_node",
    "calculate_drift_node",
    "evaluate_performance_node",
    "evaluate_policy_node",
    "execute_action_node",
    "validate_candidate_node",
    "generate_xai_node",
    "groq_explanation_node",
    "audit_persistence_node",
]
