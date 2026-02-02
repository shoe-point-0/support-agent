"""Unit tests for support agent tools.

All tests use dependency injection to avoid calling real services.
"""

import pytest
from typing import Any


# ---------------------------------------------------------------------------
# Tests for search_logs (Static Mode)
# ---------------------------------------------------------------------------

class TestSearchLogsStatic:
    """Tests for the log search tool in static mode."""

    def test_search_logs_finds_matching_entries(self):
        """Should return lines matching the query."""
        from src.tools.logs import search_logs

        fake_logs = """2024-01-15 ERROR payments-service NullPointerException
2024-01-15 INFO web-frontend 200 OK
2024-01-15 ERROR payments-service TimeoutException"""

        result = search_logs("payments", log_reader=lambda: fake_logs)

        assert result["ok"] is True
        assert result["count"] == 2
        assert len(result["matches"]) == 2
        assert "payments-service" in result["matches"][0]

    def test_search_logs_case_insensitive(self):
        """Should match regardless of case."""
        from src.tools.logs import search_logs

        fake_logs = "ERROR PaymentService failed\nINFO Success"

        result = search_logs("payment", log_reader=lambda: fake_logs)

        assert result["ok"] is True
        assert result["count"] == 1

    def test_search_logs_respects_max_results(self):
        """Should limit results to max_results."""
        from src.tools.logs import search_logs

        fake_logs = "\n".join([f"ERROR line {i}" for i in range(20)])

        result = search_logs("ERROR", max_results=5, log_reader=lambda: fake_logs)

        assert result["ok"] is True
        assert result["count"] == 5
        assert len(result["matches"]) == 5

    def test_search_logs_empty_query_returns_error(self):
        """Should fail gracefully with empty query."""
        from src.tools.logs import search_logs

        result = search_logs("", log_reader=lambda: "some logs")

        assert result["ok"] is False
        assert "empty" in result["error"].lower()

    def test_search_logs_whitespace_query_returns_error(self):
        """Should fail gracefully with whitespace-only query."""
        from src.tools.logs import search_logs

        result = search_logs("   ", log_reader=lambda: "some logs")

        assert result["ok"] is False
        assert "empty" in result["error"].lower()

    def test_search_logs_no_matches(self):
        """Should return empty list when no matches found."""
        from src.tools.logs import search_logs

        fake_logs = "INFO everything is fine\nDEBUG all good"

        result = search_logs("ERROR", log_reader=lambda: fake_logs)

        assert result["ok"] is True
        assert result["count"] == 0
        assert result["matches"] == []

    def test_search_logs_empty_file(self):
        """Should handle empty log file gracefully."""
        from src.tools.logs import search_logs

        result = search_logs("ERROR", log_reader=lambda: "")

        assert result["ok"] is True
        assert result["count"] == 0
        assert "No logs available" in result.get("message", "")

    def test_search_logs_reader_exception(self):
        """Should handle reader exceptions gracefully."""
        from src.tools.logs import search_logs

        def failing_reader():
            raise IOError("Disk error")

        result = search_logs("test", log_reader=failing_reader)

        assert result["ok"] is False
        assert "Error" in result["error"]

    def test_search_logs_returns_mode(self):
        """Should return the active mode in response."""
        from src.tools.logs import search_logs

        result = search_logs("test", mode="static", log_reader=lambda: "test log")

        assert result["ok"] is True
        assert result["mode"] == "static"

    def test_search_logs_static_with_custom_path(self, tmp_path):
        """Should read from custom static path."""
        from src.tools.logs import search_logs

        log_file = tmp_path / "custom.log"
        log_file.write_text("ERROR custom log entry\nINFO other")

        result = search_logs("custom", mode="static", static_path=str(log_file))

        assert result["ok"] is True
        assert result["count"] == 1
        assert "custom log entry" in result["matches"][0]


# ---------------------------------------------------------------------------
# Tests for search_logs (Docker Mode)
# ---------------------------------------------------------------------------

class TestSearchLogsDocker:
    """Tests for the log search tool in Docker mode."""

    def test_search_logs_docker_mode_calls_executor(self):
        """Should call docker executor with correct command."""
        from src.tools.logs import search_logs

        captured_cmd: list[str] = []

        def mock_docker_executor(cmd: list[str]) -> str:
            captured_cmd.extend(cmd)
            return "ERROR docker log line\nINFO other line"

        result = search_logs(
            "ERROR",
            mode="docker",
            container_id="abc123",
            docker_executor=mock_docker_executor,
        )

        assert result["ok"] is True
        assert result["mode"] == "docker"
        assert "docker" in captured_cmd
        assert "logs" in captured_cmd
        assert "abc123" in captured_cmd

    def test_search_logs_docker_finds_matches(self):
        """Should find matches in Docker logs."""
        from src.tools.logs import search_logs

        docker_output = """2024-01-15 ERROR api-server Connection refused
2024-01-15 INFO api-server Started
2024-01-15 ERROR api-server Timeout"""

        result = search_logs(
            "ERROR",
            mode="docker",
            container_id="test",
            docker_executor=lambda _: docker_output,
        )

        assert result["ok"] is True
        assert result["count"] == 2
        assert all("ERROR" in m for m in result["matches"])

    def test_search_logs_docker_no_container_id_error(self):
        """Should fail if no container ID configured."""
        from src.tools.logs import search_logs

        result = search_logs(
            "test",
            mode="docker",
            container_id="",  # Empty
            docker_executor=lambda _: "",
        )

        assert result["ok"] is False
        assert "container" in result["error"].lower()

    def test_search_logs_docker_executor_failure(self):
        """Should handle Docker command failures gracefully."""
        from src.tools.logs import search_logs

        def failing_executor(cmd: list[str]) -> str:
            raise RuntimeError("Container not found")

        result = search_logs(
            "test",
            mode="docker",
            container_id="nonexistent",
            docker_executor=failing_executor,
        )

        assert result["ok"] is False
        assert "Error" in result["error"]

    def test_search_logs_docker_respects_max_results(self):
        """Should limit Docker log results."""
        from src.tools.logs import search_logs

        docker_output = "\n".join([f"ERROR line {i}" for i in range(50)])

        result = search_logs(
            "ERROR",
            max_results=3,
            mode="docker",
            container_id="test",
            docker_executor=lambda _: docker_output,
        )

        assert result["ok"] is True
        assert result["count"] == 3

    def test_search_logs_docker_tail_lines_in_command(self):
        """Should include tail lines in docker command."""
        from src.tools.logs import search_logs

        captured_cmd: list[str] = []

        def capture_executor(cmd: list[str]) -> str:
            captured_cmd.extend(cmd)
            return ""

        search_logs(
            "test",
            mode="docker",
            container_id="mycontainer",
            docker_executor=capture_executor,
        )

        # Default tail is 100 from settings
        assert "--tail" in captured_cmd


# ---------------------------------------------------------------------------
# Tests for create_jira_ticket
# ---------------------------------------------------------------------------

class MockJiraClient:
    """Mock Jira client for testing."""

    def __init__(self, should_fail: bool = False, error_message: str = ""):
        self.should_fail = should_fail
        self.error_message = error_message
        self.last_call: dict[str, Any] = {}

    def create_issue(self, project: str, summary: str, description: str) -> dict[str, Any]:
        self.last_call = {
            "project": project,
            "summary": summary,
            "description": description,
        }

        if self.should_fail:
            raise Exception(self.error_message or "API Error")

        return {
            "key": f"{project}-123",
            "self": f"https://jira.example.com/rest/api/3/issue/{project}-123",
        }


class TestCreateJiraTicket:
    """Tests for the Jira ticket creation tool."""

    def test_create_jira_ticket_success(self):
        """Should create ticket and return key."""
        from src.tools.jira import create_jira_ticket

        mock_client = MockJiraClient()

        result = create_jira_ticket(
            summary="Fix login bug",
            description="Users cannot login after password reset",
            project="SUP",
            jira_client=mock_client,
        )

        assert result["ok"] is True
        assert result["key"] == "SUP-123"
        assert "jira.example.com" in result["url"]

    def test_create_jira_ticket_uses_provided_project(self):
        """Should use the specified project key."""
        from src.tools.jira import create_jira_ticket

        mock_client = MockJiraClient()

        create_jira_ticket(
            summary="Test",
            description="Test desc",
            project="ENG",
            jira_client=mock_client,
        )

        assert mock_client.last_call["project"] == "ENG"

    def test_create_jira_ticket_empty_summary_error(self):
        """Should fail with empty summary."""
        from src.tools.jira import create_jira_ticket

        result = create_jira_ticket(
            summary="",
            description="Some description",
            jira_client=MockJiraClient(),
        )

        assert result["ok"] is False
        assert "empty" in result["error"].lower()
        assert "summary" in result["error"].lower()

    def test_create_jira_ticket_empty_description_error(self):
        """Should fail with empty description."""
        from src.tools.jira import create_jira_ticket

        result = create_jira_ticket(
            summary="Some title",
            description="",
            jira_client=MockJiraClient(),
        )

        assert result["ok"] is False
        assert "empty" in result["error"].lower()
        assert "description" in result["error"].lower()

    def test_create_jira_ticket_strips_whitespace(self):
        """Should strip leading/trailing whitespace."""
        from src.tools.jira import create_jira_ticket

        mock_client = MockJiraClient()

        create_jira_ticket(
            summary="  Fix bug  ",
            description="  Description here  ",
            jira_client=mock_client,
        )

        assert mock_client.last_call["summary"] == "Fix bug"
        assert mock_client.last_call["description"] == "Description here"

    def test_create_jira_ticket_api_error(self):
        """Should handle API errors gracefully."""
        from src.tools.jira import create_jira_ticket

        mock_client = MockJiraClient(should_fail=True, error_message="Connection refused")

        result = create_jira_ticket(
            summary="Test",
            description="Test",
            jira_client=mock_client,
        )

        assert result["ok"] is False
        assert "Error" in result["error"]


# ---------------------------------------------------------------------------
# Tests for create_pr
# ---------------------------------------------------------------------------

class MockBitbucketClient:
    """Mock Bitbucket client for testing."""

    def __init__(self, should_fail: bool = False, error_message: str = ""):
        self.should_fail = should_fail
        self.error_message = error_message
        self.last_call: dict[str, Any] = {}

    def create_pull_request(
        self,
        workspace: str,
        repo_slug: str,
        title: str,
        source_branch: str,
        destination_branch: str,
        description: str,
        draft: bool = False,
    ) -> dict[str, Any]:
        self.last_call = {
            "workspace": workspace,
            "repo_slug": repo_slug,
            "title": title,
            "source_branch": source_branch,
            "destination_branch": destination_branch,
            "description": description,
            "draft": draft,
        }

        if self.should_fail:
            raise Exception(self.error_message or "API Error")

        return {
            "id": 42,
            "links": {
                "html": {
                    "href": f"https://bitbucket.org/{workspace}/{repo_slug}/pull-requests/42"
                }
            },
            "title": title,
        }


class TestCreatePR:
    """Tests for the Bitbucket PR creation tool."""

    def test_create_pr_success(self):
        """Should create PR and return URL."""
        from src.tools.bitbucket import create_pr

        mock_client = MockBitbucketClient()

        result = create_pr(
            title="Fix typo in header",
            description="Changed 'Welcom' to 'Welcome'",
            workspace="myteam",
            repo_slug="myrepo",
            bitbucket_client=mock_client,
        )

        assert result["ok"] is True
        assert result["pr_id"] == "42"
        assert "bitbucket.org" in result["pr_url"]

    def test_create_pr_uses_default_branches(self):
        """Should use default branch names from settings."""
        from src.tools.bitbucket import create_pr

        mock_client = MockBitbucketClient()

        create_pr(
            title="Test PR",
            description="Test",
            workspace="ws",
            repo_slug="repo",
            bitbucket_client=mock_client,
        )

        assert mock_client.last_call["source_branch"] == "fix/agent-generated"
        # Default is now 'master' per settings
        assert mock_client.last_call["destination_branch"] == "master"
        # Draft mode is enabled by default
        assert mock_client.last_call["draft"] is True

    def test_create_pr_custom_branches(self):
        """Should allow custom branch names."""
        from src.tools.bitbucket import create_pr

        mock_client = MockBitbucketClient()

        create_pr(
            title="Test PR",
            description="Test",
            source_branch="feature/custom",
            destination_branch="develop",
            workspace="ws",
            repo_slug="repo",
            bitbucket_client=mock_client,
        )

        assert mock_client.last_call["source_branch"] == "feature/custom"
        assert mock_client.last_call["destination_branch"] == "develop"

    def test_create_pr_empty_title_error(self):
        """Should fail with empty title."""
        from src.tools.bitbucket import create_pr

        result = create_pr(
            title="",
            description="Some description",
            bitbucket_client=MockBitbucketClient(),
        )

        assert result["ok"] is False
        assert "empty" in result["error"].lower()
        assert "title" in result["error"].lower()

    def test_create_pr_empty_description_error(self):
        """Should fail with empty description."""
        from src.tools.bitbucket import create_pr

        result = create_pr(
            title="Some title",
            description="",
            bitbucket_client=MockBitbucketClient(),
        )

        assert result["ok"] is False
        assert "empty" in result["error"].lower()
        assert "description" in result["error"].lower()

    def test_create_pr_strips_whitespace(self):
        """Should strip leading/trailing whitespace."""
        from src.tools.bitbucket import create_pr

        mock_client = MockBitbucketClient()

        create_pr(
            title="  Fix bug  ",
            description="  Description  ",
            workspace="ws",
            repo_slug="repo",
            bitbucket_client=mock_client,
        )

        assert mock_client.last_call["title"] == "Fix bug"
        assert mock_client.last_call["description"] == "Description"

    def test_create_pr_api_error(self):
        """Should handle API errors gracefully."""
        from src.tools.bitbucket import create_pr

        mock_client = MockBitbucketClient(should_fail=True, error_message="Auth failed")

        result = create_pr(
            title="Test",
            description="Test",
            workspace="ws",
            repo_slug="repo",
            bitbucket_client=mock_client,
        )

        assert result["ok"] is False
        assert "Error" in result["error"]

    def test_create_pr_fallback_mode(self, tmp_path):
        """Should write to local file in fallback mode."""
        from src.tools.bitbucket import create_pr, LocalFallbackClient

        fallback = LocalFallbackClient(output_dir=tmp_path)

        result = create_pr(
            title="Fallback PR",
            description="Testing fallback",
            bitbucket_client=fallback,
        )

        assert result["ok"] is True
        assert "local-fallback" in result["pr_id"]

        pr_file = tmp_path / "pending_prs.txt"
        assert pr_file.exists()
        content = pr_file.read_text()
        assert "Fallback PR" in content
