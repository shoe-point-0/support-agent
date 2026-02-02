"""Agent state definition for LangGraph.

This TypedDict defines all fields tracked across graph nodes.
"""

from typing import Any, Literal, TypedDict


class AgentState(TypedDict, total=False):
    """State object passed between graph nodes.
    
    All fields are optional (total=False) to allow incremental building.
    """
    
    # -------------------------------------------------------------------------
    # Intake / Conversation Context
    # -------------------------------------------------------------------------
    user_input: str
    """Original user message text."""
    
    channel_id: str
    """Slack channel ID where message originated."""
    
    thread_ts: str
    """Slack thread timestamp for replies."""
    
    user_id: str
    """Slack user ID of the requester."""
    
    messages: list[dict[str, Any]]
    """Conversation history for LLM context."""

    # -------------------------------------------------------------------------
    # Classification
    # -------------------------------------------------------------------------
    triage_type: Literal["URGENT", "STANDARD", "NEEDS_INFO"]
    """Classification result from router node."""
    
    confidence: float
    """Classifier confidence score (0.0-1.0)."""
    
    missing_info: list[str]
    """What information is missing (for NEEDS_INFO)."""
    
    clarifying_question: str
    """Question asked to user for clarification."""

    # -------------------------------------------------------------------------
    # Outage Protocol (URGENT path)
    # -------------------------------------------------------------------------
    outage_alert_ts: str
    """Timestamp of posted outage alert."""
    
    incident_channel_id: str
    """ID of created incident channel."""
    
    incident_channel_name: str
    """Name of created incident channel."""

    # -------------------------------------------------------------------------
    # Agentic Coding Mode
    # -------------------------------------------------------------------------
    log_query: str
    """Search query for log retrieval."""
    
    log_snippets: str
    """Retrieved log content."""
    
    hypothesis: str
    """LLM's hypothesis about the issue."""
    
    plan: str
    """Proposed fix plan."""
    
    code_change_summary: str
    """Summary of code changes made."""
    
    jira_key: str
    """Created Jira ticket key (e.g., 'SUP-123')."""
    
    pr_url: str
    """Created pull request URL."""

    # -------------------------------------------------------------------------
    # Control / Reliability
    # -------------------------------------------------------------------------
    retry_count: int
    """Current retry attempt for engineer/verifier loop."""
    
    max_retries: int
    """Maximum retry attempts before giving up."""
    
    clarification_count: int
    """Current clarification attempt count."""
    
    max_clarifications: int
    """Maximum clarification attempts before defaulting."""
    
    tools_called: list[str]
    """List of tools invoked during this run (for eval)."""
    
    errors: list[str]
    """Accumulated error messages."""

    # -------------------------------------------------------------------------
    # Finalization
    # -------------------------------------------------------------------------
    verification_passed: bool
    """Whether final verification succeeded."""
    
    final_summary: str
    """Final message to send back to user."""
