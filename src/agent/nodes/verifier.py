"""Verifier node (guardrail) for the support agent.

Checks that required artifacts (Jira ticket, PR) were created.
Routes back to Engineer on failure, up to max_retries.
"""

import logging
from typing import Literal

from agent.state import AgentState

logger = logging.getLogger(__name__)

VerifierDecision = Literal["PASS", "RETRY", "FAIL"]

DEFAULT_MAX_RETRIES = 2


def verify_fix(
    state: AgentState,
    max_retries: int | None = None,
) -> AgentState:
    """Verifier node: checks artifacts and decides next step.

    Args:
        state: Current agent state with jira_key, pr_url, retry_count
        max_retries: Override max retry attempts (default: 3)

    Returns:
        Updated state with verification_passed and possibly incremented retry_count
    """
    tools_called = list(state.get("tools_called", []))
    tools_called.append("verify_fix")

    retry_count = state.get("retry_count", 0)
    max_tries = max_retries if max_retries is not None else state.get("max_retries", DEFAULT_MAX_RETRIES)
    
    logger.debug(f"verify_fix: retry_count={retry_count}, max_tries={max_tries}")

    jira_key = state.get("jira_key", "")
    pr_url = state.get("pr_url", "")

    # Check required artifacts
    missing_artifacts: list[str] = []
    if not jira_key:
        missing_artifacts.append("jira_key")
    if not pr_url:
        missing_artifacts.append("pr_url")

    if not missing_artifacts:
        # Success - all artifacts present
        return {
            **state,
            "verification_passed": True,
            "tools_called": tools_called,
            "final_summary": _generate_success_summary(state),
        }

    # Failure - missing artifacts
    errors = list(state.get("errors", []))
    errors.append(f"Verification failed: missing {', '.join(missing_artifacts)}")

    if retry_count < max_tries:
        # Can retry - increment counter and signal retry
        return {
            **state,
            "verification_passed": False,
            "retry_count": retry_count + 1,
            "errors": errors,
            "tools_called": tools_called,
        }
    else:
        # Max retries exceeded - fail permanently
        return {
            **state,
            "verification_passed": False,
            "errors": errors + [f"Max retries ({max_tries}) exceeded"],
            "tools_called": tools_called,
            "final_summary": _generate_failure_summary(state, missing_artifacts),
        }


def get_verifier_decision(state: AgentState) -> VerifierDecision:
    """Router function: determines next step based on verification result.

    Use this as the conditional edge function in the graph.

    Args:
        state: Current agent state after verify_fix

    Returns:
        "PASS" - verification succeeded, proceed to end
        "RETRY" - verification failed but can retry, go back to engineer
        "FAIL" - verification failed and max retries exceeded, go to end
    """
    if state.get("verification_passed"):
        logger.debug("get_verifier_decision: PASS (verification_passed=True)")
        return "PASS"

    retry_count = state.get("retry_count", 0)
    max_retries = state.get("max_retries", DEFAULT_MAX_RETRIES)
    
    logger.debug(f"get_verifier_decision: retry_count={retry_count}, max_retries={max_retries}")

    if retry_count < max_retries:
        logger.debug("get_verifier_decision: RETRY")
        return "RETRY"

    logger.debug("get_verifier_decision: FAIL (max retries exceeded)")
    return "FAIL"


def _generate_success_summary(state: AgentState) -> str:
    """Generate success message for user."""
    jira_key = state.get("jira_key", "")
    pr_url = state.get("pr_url", "")
    hypothesis = state.get("hypothesis", "")

    parts = ["✅ I've analyzed your issue and created the following:"]

    if hypothesis:
        parts.append(f"\n**Analysis:** {hypothesis}")

    if jira_key:
        parts.append(f"\n**Jira Ticket:** {jira_key}")

    if pr_url:
        parts.append(f"\n**Pull Request:** {pr_url}")

    return "".join(parts)


def _generate_failure_summary(state: AgentState, missing: list[str]) -> str:
    """Generate failure message for user."""
    errors = state.get("errors", [])
    retry_count = state.get("retry_count", 0)

    parts = [
        f"❌ I encountered issues after {retry_count} attempts.",
        f"\n**Missing:** {', '.join(missing)}",
    ]

    if errors:
        parts.append(f"\n**Last error:** {errors[-1]}")

    parts.append("\n\nPlease check the logs or try again later.")

    return "".join(parts)
