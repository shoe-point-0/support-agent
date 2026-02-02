"""Unit tests for the agent graph.

Tests routing logic and node composition using mock nodes.
"""

import pytest

from src.agent.graph import (
    build_graph,
    route_after_classifier,
    route_after_verifier,
    handle_clarification,
    handle_outage_protocol,
)
from src.agent.state import AgentState


class TestRouteAfterClassifier:
    """Tests for classifier routing function."""

    def test_routes_urgent(self):
        state: AgentState = {"triage_type": "URGENT"}
        assert route_after_classifier(state) == "URGENT"

    def test_routes_standard(self):
        state: AgentState = {"triage_type": "STANDARD"}
        assert route_after_classifier(state) == "STANDARD"

    def test_routes_needs_info(self):
        state: AgentState = {"triage_type": "NEEDS_INFO"}
        assert route_after_classifier(state) == "NEEDS_INFO"

    def test_defaults_to_needs_info(self):
        state: AgentState = {}
        assert route_after_classifier(state) == "NEEDS_INFO"


class TestRouteAfterVerifier:
    """Tests for verifier routing function."""

    def test_routes_pass(self):
        state: AgentState = {"verification_passed": True}
        assert route_after_verifier(state) == "PASS"

    def test_routes_retry(self):
        state: AgentState = {
            "verification_passed": False,
            "retry_count": 1,
            "max_retries": 3,
        }
        assert route_after_verifier(state) == "RETRY"

    def test_routes_fail(self):
        state: AgentState = {
            "verification_passed": False,
            "retry_count": 5,
            "max_retries": 3,
        }
        assert route_after_verifier(state) == "FAIL"


class TestHandleClarification:
    """Tests for the clarification node."""

    def test_adds_ask_user_to_tools(self):
        state: AgentState = {"user_input": "something broken"}
        result = handle_clarification(state)
        assert "ask_user" in result["tools_called"]

    def test_uses_existing_clarifying_question(self):
        state: AgentState = {
            "clarifying_question": "What page is broken?",
        }
        result = handle_clarification(state)
        assert result["final_summary"] == "What page is broken?"

    def test_uses_default_question_if_missing(self):
        state: AgentState = {}
        result = handle_clarification(state)
        assert "more details" in result["final_summary"].lower()

    def test_appends_to_existing_tools(self):
        state: AgentState = {"tools_called": ["classify_request"]}
        result = handle_clarification(state)
        assert result["tools_called"] == ["classify_request", "ask_user"]


class TestHandleOutageProtocol:
    """Tests for the outage protocol node."""

    def test_adds_outage_tools(self):
        state: AgentState = {"user_input": "Production down"}
        result = handle_outage_protocol(state)
        assert "post_outage_alert" in result["tools_called"]
        assert "create_incident_channel" in result["tools_called"]

    def test_generates_incident_channel_name(self):
        state: AgentState = {"user_input": "Database connection failed"}
        result = handle_outage_protocol(state)
        assert "incident-" in result["incident_channel_name"]
        assert "database" in result["incident_channel_name"]

    def test_sets_placeholder_ids(self):
        state: AgentState = {"user_input": "Outage"}
        result = handle_outage_protocol(state)
        assert result["outage_alert_ts"]
        assert result["incident_channel_id"]


class TestBuildGraph:
    """Tests for the graph builder and execution."""

    def _mock_classifier(self, triage_type: str):
        """Create a mock classifier that returns fixed triage."""
        def classifier(state: AgentState) -> AgentState:
            return {
                **state,
                "triage_type": triage_type,
                "tools_called": state.get("tools_called", []) + ["classify_request"],
            }
        return classifier

    def _mock_engineer(self, success: bool = True):
        """Create a mock engineer that sets artifacts."""
        def engineer(state: AgentState) -> AgentState:
            result: AgentState = {
                **state,
                "tools_called": state.get("tools_called", []) + ["search_logs", "create_jira_ticket", "create_pr"],
            }
            if success:
                result["jira_key"] = "SUP-123"
                result["pr_url"] = "https://example.com/pr/1"
            else:
                result["jira_key"] = ""
                result["pr_url"] = ""
            return result
        return engineer

    def _mock_verifier(self):
        """Create a mock verifier that checks artifacts."""
        def verifier(state: AgentState) -> AgentState:
            jira_key = state.get("jira_key", "")
            pr_url = state.get("pr_url", "")
            passed = bool(jira_key and pr_url)

            result: AgentState = {
                **state,
                "verification_passed": passed,
                "tools_called": state.get("tools_called", []) + ["verify_fix"],
            }
            if passed:
                result["final_summary"] = "Success!"
            else:
                retry_count = state.get("retry_count", 0) + 1
                max_retries = state.get("max_retries", 3)
                result["retry_count"] = retry_count
                if retry_count >= max_retries:
                    result["final_summary"] = "Failed after retries"
            return result
        return verifier

    def test_standard_path_success(self):
        """STANDARD path should go classifier → engineer → verifier → END."""
        graph = build_graph(
            classifier_fn=self._mock_classifier("STANDARD"),
            engineer_fn=self._mock_engineer(success=True),
            verifier_fn=self._mock_verifier(),
        )

        result = graph.invoke({"user_input": "Fix the typo"})

        assert result["triage_type"] == "STANDARD"
        assert result["jira_key"] == "SUP-123"
        assert result["pr_url"] == "https://example.com/pr/1"
        assert result["verification_passed"] is True
        assert "classify_request" in result["tools_called"]
        assert "create_jira_ticket" in result["tools_called"]
        assert "verify_fix" in result["tools_called"]

    def test_needs_info_path(self):
        """NEEDS_INFO path should go classifier → clarify → END."""
        graph = build_graph(
            classifier_fn=self._mock_classifier("NEEDS_INFO"),
        )

        result = graph.invoke({
            "user_input": "something broken",
            "clarifying_question": "What exactly is broken?",
        })

        assert result["triage_type"] == "NEEDS_INFO"
        assert "ask_user" in result["tools_called"]
        assert result["final_summary"] == "What exactly is broken?"

    def test_urgent_path_goes_through_outage_protocol(self):
        """URGENT path should go classifier → outage_protocol → engineer → verifier."""
        graph = build_graph(
            classifier_fn=self._mock_classifier("URGENT"),
            engineer_fn=self._mock_engineer(success=True),
            verifier_fn=self._mock_verifier(),
        )

        result = graph.invoke({"user_input": "Production is down!"})

        assert result["triage_type"] == "URGENT"
        assert "post_outage_alert" in result["tools_called"]
        assert "create_incident_channel" in result["tools_called"]
        assert "create_jira_ticket" in result["tools_called"]
        assert result["verification_passed"] is True

    def test_verifier_retry_loop(self):
        """Should retry engineer when verifier fails."""
        call_count = {"engineer": 0}

        def counting_engineer(state: AgentState) -> AgentState:
            call_count["engineer"] += 1
            result: AgentState = {
                **state,
                "tools_called": state.get("tools_called", []) + ["engineer"],
            }
            # Succeed on 2nd attempt
            if call_count["engineer"] >= 2:
                result["jira_key"] = "SUP-123"
                result["pr_url"] = "https://example.com/pr/1"
            else:
                result["jira_key"] = ""
                result["pr_url"] = ""
            return result

        graph = build_graph(
            classifier_fn=self._mock_classifier("STANDARD"),
            engineer_fn=counting_engineer,
            verifier_fn=self._mock_verifier(),
        )

        result = graph.invoke({"user_input": "Bug"})

        assert call_count["engineer"] == 2
        assert result["verification_passed"] is True

    def test_max_retries_stops_loop(self):
        """Should stop after max retries."""
        call_count = {"engineer": 0}

        def always_fail_engineer(state: AgentState) -> AgentState:
            call_count["engineer"] += 1
            return {
                **state,
                "jira_key": "",
                "pr_url": "",
                "tools_called": state.get("tools_called", []) + ["engineer"],
            }

        graph = build_graph(
            classifier_fn=self._mock_classifier("STANDARD"),
            engineer_fn=always_fail_engineer,
            verifier_fn=self._mock_verifier(),
        )

        result = graph.invoke({"user_input": "Bug", "max_retries": 3})

        # Should try 3 times (initial + 2 retries, stops when count reaches max)
        assert call_count["engineer"] == 3
        assert result["verification_passed"] is False
        assert "final_summary" in result

    def test_preserves_slack_context(self):
        """Should preserve Slack context through the graph."""
        graph = build_graph(
            classifier_fn=self._mock_classifier("STANDARD"),
            engineer_fn=self._mock_engineer(success=True),
            verifier_fn=self._mock_verifier(),
        )

        result = graph.invoke({
            "user_input": "Bug",
            "channel_id": "C123",
            "thread_ts": "1234.5678",
            "user_id": "U456",
        })

        assert result["channel_id"] == "C123"
        assert result["thread_ts"] == "1234.5678"
        assert result["user_id"] == "U456"

    def test_tools_called_accumulates(self):
        """Should accumulate tools_called across all nodes."""
        graph = build_graph(
            classifier_fn=self._mock_classifier("STANDARD"),
            engineer_fn=self._mock_engineer(success=True),
            verifier_fn=self._mock_verifier(),
        )

        result = graph.invoke({"user_input": "Bug"})

        tools = result["tools_called"]
        assert "classify_request" in tools
        assert "search_logs" in tools
        assert "create_jira_ticket" in tools
        assert "create_pr" in tools
        assert "verify_fix" in tools


class TestGraphCompilation:
    """Tests that the graph compiles correctly."""

    def test_build_graph_returns_compiled_graph(self):
        """Should return a compiled graph object."""
        graph = build_graph()
        assert hasattr(graph, "invoke")

    def test_graph_has_all_nodes(self):
        """Graph should have all required nodes."""
        # This is implicitly tested by the routing tests,
        # but let's verify the graph builds without error
        graph = build_graph()
        assert graph is not None
