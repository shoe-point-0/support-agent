"""LangGraph definition for the bug triage support agent.

Assembles nodes into a stateful graph with conditional routing:
- URGENT → outage_protocol (post alert) → engineer → verifier (loop)
- STANDARD → engineer → verifier (loop)
- NEEDS_INFO → clarify → END
"""

from typing import Any, Callable, Literal

from langgraph.graph import END, StateGraph

from agent.state import AgentState
from agent.nodes.classifier import classify_request
from agent.nodes.engineer import engineer_fix
from agent.nodes.verifier import verify_fix, get_verifier_decision


# Type aliases for routing
ClassifierRoute = Literal["URGENT", "STANDARD", "NEEDS_INFO"]
VerifierRoute = Literal["PASS", "RETRY", "FAIL"]


def route_after_classifier(state: AgentState) -> ClassifierRoute:
    """Route based on classifier's triage_type."""
    triage = state.get("triage_type", "NEEDS_INFO")
    if triage == "URGENT":
        return "URGENT"
    elif triage == "STANDARD":
        return "STANDARD"
    return "NEEDS_INFO"


def route_after_verifier(state: AgentState) -> VerifierRoute:
    """Route based on verifier's decision."""
    return get_verifier_decision(state)


def handle_clarification(state: AgentState) -> AgentState:
    """NEEDS_INFO terminal node: prepares clarifying response."""
    tools_called = list(state.get("tools_called", []))
    tools_called.append("ask_user")

    clarifying_question = state.get(
        "clarifying_question",
        "Could you please provide more details about the issue?",
    )

    return {
        **state,
        "tools_called": tools_called,
        "final_summary": clarifying_question,
    }


def handle_outage_protocol(state: AgentState) -> AgentState:
    """URGENT path: posts alert and creates incident channel.

    Note: Actual Slack posting happens in main.py integration.
    This node prepares the state for those actions.
    """
    tools_called = list(state.get("tools_called", []))
    tools_called.append("post_outage_alert")
    tools_called.append("create_incident_channel")

    user_input = state.get("user_input", "Unknown issue")

    # Generate incident channel name
    import re
    import time

    timestamp = int(time.time())
    clean_input = re.sub(r"[^a-z0-9]", "-", user_input.lower()[:20])
    incident_channel_name = f"incident-{clean_input}-{timestamp}"

    return {
        **state,
        "tools_called": tools_called,
        "incident_channel_name": incident_channel_name,
        # These would be set by actual Slack integration:
        "outage_alert_ts": f"alert-{timestamp}",
        "incident_channel_id": f"C-{timestamp}",
    }


def build_graph(
    classifier_fn: Callable[[AgentState], AgentState] | None = None,
    engineer_fn: Callable[[AgentState], AgentState] | None = None,
    verifier_fn: Callable[[AgentState], AgentState] | None = None,
    outage_fn: Callable[[AgentState], AgentState] | None = None,
    clarify_fn: Callable[[AgentState], AgentState] | None = None,
) -> StateGraph:
    """Build the agent graph with optional node overrides for testing.

    Args:
        classifier_fn: Override classifier node
        engineer_fn: Override engineer node
        verifier_fn: Override verifier node
        outage_fn: Override outage protocol node
        clarify_fn: Override clarification node

    Returns:
        Compiled StateGraph ready for invoke()
    """
    graph = StateGraph(AgentState)

    # Add nodes (use provided functions or defaults)
    graph.add_node("classifier", classifier_fn or classify_request)
    graph.add_node("engineer", engineer_fn or engineer_fix)
    graph.add_node("verifier", verifier_fn or verify_fix)
    graph.add_node("outage_protocol", outage_fn or handle_outage_protocol)
    graph.add_node("clarify", clarify_fn or handle_clarification)

    # Set entry point
    graph.set_entry_point("classifier")

    # Classifier routes to different paths
    graph.add_conditional_edges(
        "classifier",
        route_after_classifier,
        {
            "URGENT": "outage_protocol",
            "STANDARD": "engineer",
            "NEEDS_INFO": "clarify",
        },
    )

    # URGENT path: outage_protocol → engineer (alert first, then fix)
    graph.add_edge("outage_protocol", "engineer")

    # Engineer always goes to verifier
    graph.add_edge("engineer", "verifier")

    # Verifier routes based on result
    graph.add_conditional_edges(
        "verifier",
        route_after_verifier,
        {
            "PASS": END,
            "RETRY": "engineer",
            "FAIL": END,
        },
    )

    # Clarify ends the graph
    graph.add_edge("clarify", END)

    return graph.compile()


# Default compiled graph for import
def get_graph() -> StateGraph:
    """Get the default compiled graph."""
    return build_graph()
