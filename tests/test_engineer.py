"""Unit tests for the engineer node.

All tests use dependency injection to avoid calling real APIs.
"""

import pytest

from src.agent.nodes.engineer import (
    AnalysisResult,
    engineer_fix,
    _generate_branch_name,
    ENGINEER_SYSTEM_PROMPT,
)
from src.agent.state import AgentState


class MockLLMClient:
    """Mock LLM client for testing engineer logic."""

    def __init__(
        self,
        hypothesis: str = "Test hypothesis",
        plan: str = "Test plan",
        log_query: str = "error",
        fix_summary: str = "Fix the bug",
        should_fail: bool = False,
        error_message: str = "Mock LLM error",
    ):
        self.hypothesis = hypothesis
        self.plan = plan
        self.log_query = log_query
        self.fix_summary = fix_summary
        self.should_fail = should_fail
        self.error_message = error_message
        self.call_count = 0
        self.last_calls: list[dict[str, str]] = []

    def analyze(self, system_prompt: str, user_message: str) -> AnalysisResult:
        self.call_count += 1
        self.last_calls.append({
            "system_prompt": system_prompt,
            "user_message": user_message,
        })

        if self.should_fail:
            raise Exception(self.error_message)

        return AnalysisResult(
            hypothesis=self.hypothesis,
            plan=self.plan,
            log_query=self.log_query,
            fix_summary=self.fix_summary,
        )


class MockLogSearcher:
    """Mock log searcher for testing."""

    def __init__(
        self,
        matches: list[str] | None = None,
        should_fail: bool = False,
        error_message: str = "Log search failed",
    ):
        self.matches = matches or ["ERROR: Something went wrong at line 42"]
        self.should_fail = should_fail
        self.error_message = error_message
        self.last_query: str = ""

    def search(self, query: str) -> dict:
        self.last_query = query
        if self.should_fail:
            return {"ok": False, "error": self.error_message}
        return {"ok": True, "matches": self.matches, "count": len(self.matches)}


class MockJiraCreator:
    """Mock Jira creator for testing."""

    def __init__(
        self,
        key: str = "SUP-123",
        should_fail: bool = False,
        error_message: str = "Jira creation failed",
    ):
        self.key = key
        self.should_fail = should_fail
        self.error_message = error_message
        self.last_summary: str = ""
        self.last_description: str = ""

    def create(self, summary: str, description: str) -> dict:
        self.last_summary = summary
        self.last_description = description
        if self.should_fail:
            return {"ok": False, "error": self.error_message}
        return {"ok": True, "key": self.key, "url": f"https://jira.example.com/{self.key}"}


class MockPRCreator:
    """Mock PR creator for testing."""

    def __init__(
        self,
        pr_url: str = "https://bitbucket.org/example/repo/pr/1",
        should_fail: bool = False,
        error_message: str = "PR creation failed",
    ):
        self.pr_url = pr_url
        self.should_fail = should_fail
        self.error_message = error_message
        self.last_title: str = ""
        self.last_description: str = ""
        self.last_branch: str = ""

    def create(self, title: str, description: str, branch: str) -> dict:
        self.last_title = title
        self.last_description = description
        self.last_branch = branch
        if self.should_fail:
            return {"ok": False, "error": self.error_message}
        return {"ok": True, "pr_id": "1", "pr_url": self.pr_url}


class TestEngineerFix:
    """Tests for the engineer_fix node function."""

    def test_full_success_flow(self):
        """Should complete full flow: logs -> jira -> PR."""
        state: AgentState = {"user_input": "Login button broken"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["jira_key"] == "SUP-123"
        assert result["pr_url"] == "https://bitbucket.org/example/repo/pr/1"
        assert result["verification_passed"] is True

    def test_tracks_tools_called(self):
        """Should track all tools in tools_called."""
        state: AgentState = {"user_input": "Bug report"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert "search_logs" in result["tools_called"]
        assert "create_jira_ticket" in result["tools_called"]
        assert "create_pr" in result["tools_called"]

    def test_appends_to_existing_tools_called(self):
        """Should append to existing tools_called list."""
        state: AgentState = {
            "user_input": "Bug",
            "tools_called": ["classify_request"],
        }
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert "classify_request" in result["tools_called"]
        assert "search_logs" in result["tools_called"]

    def test_stores_hypothesis_and_plan(self):
        """Should store LLM's hypothesis and plan in state."""
        state: AgentState = {"user_input": "Error on checkout"}
        llm = MockLLMClient(hypothesis="DB connection issue", plan="Check connection pool")
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["hypothesis"] == "DB connection issue"
        assert result["plan"] == "Check connection pool"

    def test_stores_log_snippets(self):
        """Should store log search results."""
        state: AgentState = {"user_input": "API failing"}
        llm = MockLLMClient()
        logs = MockLogSearcher(matches=["ERROR: API timeout", "ERROR: Connection refused"])
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert "API timeout" in result["log_snippets"]
        assert "Connection refused" in result["log_snippets"]

    def test_passes_log_query_to_searcher(self):
        """Should pass LLM's log query to searcher."""
        state: AgentState = {"user_input": "Payment error"}
        llm = MockLLMClient(log_query="payment exception")
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert logs.last_query == "payment exception"

    def test_jira_ticket_includes_user_input(self):
        """Should include user's report in Jira description."""
        state: AgentState = {"user_input": "Specific bug description here"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert "Specific bug description here" in jira.last_description

    def test_pr_title_includes_jira_key(self):
        """Should include Jira key in PR title."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient(fix_summary="Fix the login issue")
        logs = MockLogSearcher()
        jira = MockJiraCreator(key="SUP-456")
        pr = MockPRCreator()

        engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert "SUP-456" in pr.last_title

    def test_handles_log_search_failure(self):
        """Should continue even if log search fails."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient()
        logs = MockLogSearcher(should_fail=True, error_message="Docker not running")
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert "errors" in result
        assert any("Docker not running" in e for e in result["errors"])
        # Should still attempt Jira and PR
        assert "create_jira_ticket" in result["tools_called"]

    def test_handles_jira_failure(self):
        """Should continue to PR even if Jira fails."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator(should_fail=True, error_message="Auth failed")
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["jira_key"] == ""
        assert "errors" in result
        assert "create_pr" in result["tools_called"]

    def test_handles_pr_failure(self):
        """Should record error if PR creation fails."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator(should_fail=True, error_message="Branch exists")

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["pr_url"] == ""
        assert result["verification_passed"] is False
        assert any("Branch exists" in e for e in result["errors"])

    def test_verification_fails_without_both_artifacts(self):
        """Should set verification_passed=False if missing Jira or PR."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator(should_fail=True)
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["verification_passed"] is False

    def test_handles_llm_failure(self):
        """Should handle LLM errors gracefully."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient(should_fail=True, error_message="Rate limited")
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["verification_passed"] is False
        assert "errors" in result
        assert any("Rate limited" in e for e in result["errors"])

    def test_preserves_existing_state_fields(self):
        """Should not overwrite unrelated state fields."""
        state: AgentState = {
            "user_input": "Bug",
            "channel_id": "C123",
            "triage_type": "STANDARD",
        }
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        result = engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert result["channel_id"] == "C123"
        assert result["triage_type"] == "STANDARD"

    def test_llm_called_twice_for_refinement(self):
        """Should call LLM twice: initial analysis and refinement with logs."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert llm.call_count == 2

    def test_uses_default_system_prompt(self):
        """Should use the engineer system prompt."""
        state: AgentState = {"user_input": "Bug"}
        llm = MockLLMClient()
        logs = MockLogSearcher()
        jira = MockJiraCreator()
        pr = MockPRCreator()

        engineer_fix(
            state,
            llm_client=llm,
            log_searcher=logs,
            jira_creator=jira,
            pr_creator=pr,
        )

        assert llm.last_calls[0]["system_prompt"] == ENGINEER_SYSTEM_PROMPT


class TestGenerateBranchName:
    """Tests for branch name generation."""

    def test_simple_summary(self):
        """Should generate valid branch name."""
        result = _generate_branch_name("Fix login button")
        assert result.startswith("fix/")
        assert "login" in result.lower()

    def test_removes_special_characters(self):
        """Should remove special chars from branch name."""
        result = _generate_branch_name("Fix: the login! button?")
        assert ":" not in result
        assert "!" not in result
        assert "?" not in result

    def test_limits_length(self):
        """Should limit branch name length."""
        long_summary = "Fix the very long issue that spans multiple words and keeps going"
        result = _generate_branch_name(long_summary)
        assert len(result) < 60  # fix/ + 40 chars + - + 6 char id

    def test_lowercases_name(self):
        """Should lowercase the branch name."""
        result = _generate_branch_name("Fix The LOGIN Issue")
        # Everything after fix/ should be lowercase
        assert result == result.lower()


class TestAnalysisResult:
    """Tests for the AnalysisResult Pydantic model."""

    def test_valid_result(self):
        """Should accept valid analysis."""
        result = AnalysisResult(
            hypothesis="Connection timeout",
            plan="Increase timeout",
            log_query="timeout error",
            fix_summary="Increase API timeout",
        )
        assert result.hypothesis == "Connection timeout"

    def test_all_fields_required(self):
        """Should require all fields."""
        with pytest.raises(ValueError):
            AnalysisResult(
                hypothesis="Test",
                plan="Test plan",
                # missing log_query and fix_summary
            )
