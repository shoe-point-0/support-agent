"""Unit tests for the verifier node.

Tests the guardrail logic that checks artifacts and handles retries.
"""

import pytest

from src.agent.nodes.verifier import (
    verify_fix,
    get_verifier_decision,
    DEFAULT_MAX_RETRIES,
)
from src.agent.state import AgentState


class TestVerifyFix:
    """Tests for the verify_fix node function."""

    def test_passes_with_both_artifacts(self):
        """Should pass when both jira_key and pr_url exist."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "https://bitbucket.org/repo/pr/1",
        }

        result = verify_fix(state)

        assert result["verification_passed"] is True

    def test_fails_without_jira_key(self):
        """Should fail when jira_key is missing."""
        state: AgentState = {
            "pr_url": "https://bitbucket.org/repo/pr/1",
        }

        result = verify_fix(state)

        assert result["verification_passed"] is False
        assert "jira_key" in str(result.get("errors", []))

    def test_fails_without_pr_url(self):
        """Should fail when pr_url is missing."""
        state: AgentState = {
            "jira_key": "SUP-123",
        }

        result = verify_fix(state)

        assert result["verification_passed"] is False
        assert "pr_url" in str(result.get("errors", []))

    def test_fails_with_empty_jira_key(self):
        """Should fail when jira_key is empty string."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "https://bitbucket.org/repo/pr/1",
        }

        result = verify_fix(state)

        assert result["verification_passed"] is False

    def test_fails_with_empty_pr_url(self):
        """Should fail when pr_url is empty string."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "",
        }

        result = verify_fix(state)

        assert result["verification_passed"] is False

    def test_increments_retry_count_on_failure(self):
        """Should increment retry_count when verification fails."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "retry_count": 0,
        }

        result = verify_fix(state)

        assert result["retry_count"] == 1

    def test_increments_from_existing_retry_count(self):
        """Should increment from existing retry_count."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "retry_count": 2,
        }

        result = verify_fix(state)

        assert result["retry_count"] == 3

    def test_does_not_increment_on_success(self):
        """Should not change retry_count on success."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "https://bitbucket.org/repo/pr/1",
            "retry_count": 1,
        }

        result = verify_fix(state)

        assert result.get("retry_count", 1) == 1

    def test_adds_max_retries_error_when_exceeded(self):
        """Should add error when max retries exceeded."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "retry_count": 3,
            "max_retries": 3,
        }

        result = verify_fix(state)

        assert any("Max retries" in e for e in result.get("errors", []))

    def test_tracks_tools_called(self):
        """Should add verify_fix to tools_called."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "https://bitbucket.org/repo/pr/1",
        }

        result = verify_fix(state)

        assert "verify_fix" in result["tools_called"]

    def test_appends_to_existing_tools_called(self):
        """Should append to existing tools_called list."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "https://bitbucket.org/repo/pr/1",
            "tools_called": ["classify_request", "engineer_fix"],
        }

        result = verify_fix(state)

        assert result["tools_called"] == ["classify_request", "engineer_fix", "verify_fix"]

    def test_generates_success_summary(self):
        """Should generate final_summary on success."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "https://bitbucket.org/repo/pr/1",
            "hypothesis": "Connection timeout issue",
        }

        result = verify_fix(state)

        assert "final_summary" in result
        assert "SUP-123" in result["final_summary"]
        assert "Connection timeout" in result["final_summary"]

    def test_generates_failure_summary_when_max_retries(self):
        """Should generate final_summary when max retries exceeded."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "retry_count": 3,
            "max_retries": 3,
        }

        result = verify_fix(state)

        assert "final_summary" in result
        assert "❌" in result["final_summary"]

    def test_no_final_summary_when_can_retry(self):
        """Should not generate final_summary when retry is possible."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "retry_count": 0,
        }

        result = verify_fix(state)

        assert "final_summary" not in result

    def test_respects_custom_max_retries(self):
        """Should use custom max_retries parameter."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "retry_count": 1,
        }

        result = verify_fix(state, max_retries=1)

        assert any("Max retries" in e for e in result.get("errors", []))

    def test_preserves_existing_state_fields(self):
        """Should not overwrite unrelated state fields."""
        state: AgentState = {
            "jira_key": "SUP-123",
            "pr_url": "https://bitbucket.org/repo/pr/1",
            "channel_id": "C123",
            "user_input": "Bug report",
        }

        result = verify_fix(state)

        assert result["channel_id"] == "C123"
        assert result["user_input"] == "Bug report"

    def test_accumulates_errors(self):
        """Should append to existing errors list."""
        state: AgentState = {
            "jira_key": "",
            "pr_url": "",
            "errors": ["Previous error"],
        }

        result = verify_fix(state)

        assert "Previous error" in result["errors"]
        assert len(result["errors"]) > 1


class TestGetVerifierDecision:
    """Tests for the router function."""

    def test_returns_pass_when_verified(self):
        """Should return PASS when verification_passed is True."""
        state: AgentState = {"verification_passed": True}

        assert get_verifier_decision(state) == "PASS"

    def test_returns_retry_when_can_retry(self):
        """Should return RETRY when under max retries."""
        state: AgentState = {
            "verification_passed": False,
            "retry_count": 1,
            "max_retries": 3,
        }

        assert get_verifier_decision(state) == "RETRY"

    def test_returns_fail_when_max_retries_exceeded(self):
        """Should return FAIL when max retries exceeded."""
        state: AgentState = {
            "verification_passed": False,
            "retry_count": 4,
            "max_retries": 3,
        }

        assert get_verifier_decision(state) == "FAIL"

    def test_uses_default_max_retries(self):
        """Should use DEFAULT_MAX_RETRIES when not specified."""
        state: AgentState = {
            "verification_passed": False,
            "retry_count": DEFAULT_MAX_RETRIES + 1,
        }

        assert get_verifier_decision(state) == "FAIL"

    def test_retry_at_boundary(self):
        """Should return FAIL when retry_count equals max_retries."""
        state: AgentState = {
            "verification_passed": False,
            "retry_count": 3,
            "max_retries": 3,
        }

        # At boundary (count == max), no more retries allowed
        assert get_verifier_decision(state) == "FAIL"
