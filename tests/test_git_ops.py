"""Unit tests for the git operations tool.

All tests use dependency injection to avoid calling real git commands.
"""

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.tools.git_ops import (
    create_branch,
    write_fix_file,
    commit_and_push,
    list_repos,
    _get_repo_path,
)


class MockGitExecutor:
    """Mock git executor for testing."""

    def __init__(
        self,
        return_code: int = 0,
        stdout: str = "",
        stderr: str = "",
        should_timeout: bool = False,
        command_results: dict[str, tuple[int, str, str]] | None = None,
    ):
        self.return_code = return_code
        self.stdout = stdout
        self.stderr = stderr
        self.should_timeout = should_timeout
        self.command_results = command_results or {}
        self.calls: list[tuple[list[str], Path]] = []

    def run(self, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, cwd))

        if self.should_timeout:
            raise subprocess.TimeoutExpired(cmd="git", timeout=60)

        # Check for command-specific results
        cmd_key = " ".join(args[:2]) if len(args) >= 2 else args[0]
        if cmd_key in self.command_results:
            rc, out, err = self.command_results[cmd_key]
            return subprocess.CompletedProcess(args, rc, out, err)

        return subprocess.CompletedProcess(
            args, self.return_code, self.stdout, self.stderr
        )


class TestCreateBranch:
    """Tests for create_branch function."""

    def test_empty_branch_name_returns_error(self):
        """Should reject empty branch name."""
        result = create_branch("repo", "", executor=MockGitExecutor())
        assert result["ok"] is False
        assert "empty branch name" in result["error"]

    def test_whitespace_branch_name_returns_error(self):
        """Should reject whitespace-only branch name."""
        result = create_branch("repo", "   ", executor=MockGitExecutor())
        assert result["ok"] is False
        assert "empty branch name" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_missing_repo_returns_error(self, mock_get_path):
        """Should error if repo doesn't exist."""
        mock_get_path.return_value = Path("/nonexistent/repo")
        
        result = create_branch("missing-repo", "fix/test", executor=MockGitExecutor())
        
        assert result["ok"] is False
        assert "not found" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_successful_branch_creation(self, mock_get_path, tmp_path):
        """Should create branch successfully."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor()

        result = create_branch("my-repo", "fix/agent-123", executor=executor)

        assert result["ok"] is True
        assert result["branch"] == "fix/agent-123"

    @patch("src.tools.git_ops._get_repo_path")
    def test_fetch_failure_returns_error(self, mock_get_path, tmp_path):
        """Should handle fetch failures."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor(
            command_results={"fetch origin": (1, "", "fetch failed")}
        )

        result = create_branch("repo", "fix/test", executor=executor)

        assert result["ok"] is False
        assert "fetch" in result["error"].lower()

    @patch("src.tools.git_ops._get_repo_path")
    def test_timeout_returns_error(self, mock_get_path, tmp_path):
        """Should handle git timeout."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor(should_timeout=True)

        result = create_branch("repo", "fix/test", executor=executor)

        assert result["ok"] is False
        assert "timed out" in result["error"]

    @patch("src.tools.git_ops.get_settings")
    @patch("src.tools.git_ops._get_repo_path")
    def test_runs_correct_git_commands(self, mock_get_path, mock_settings, tmp_path):
        """Should run fetch, checkout base, pull, checkout -b."""
        mock_get_path.return_value = tmp_path
        mock_settings.return_value = MagicMock(
            git_user_name="Test Agent",
            git_user_email="test@example.com",
        )
        executor = MockGitExecutor()

        create_branch("repo", "fix/new-branch", base_branch="develop", executor=executor)

        commands = [call[0] for call in executor.calls]
        assert ["config", "user.name", "Test Agent"] in commands
        assert ["fetch", "origin"] in commands
        assert ["checkout", "develop"] in commands
        assert ["pull", "origin", "develop"] in commands
        assert ["checkout", "-b", "fix/new-branch"] in commands


class TestWriteFixFile:
    """Tests for write_fix_file function."""

    def test_empty_file_path_returns_error(self):
        """Should reject empty file path."""
        result = write_fix_file("repo", "", "content")
        assert result["ok"] is False
        assert "empty file path" in result["error"]

    def test_empty_content_returns_error(self):
        """Should reject empty content."""
        result = write_fix_file("repo", "file.md", "")
        assert result["ok"] is False
        assert "empty content" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_missing_repo_returns_error(self, mock_get_path):
        """Should error if repo doesn't exist."""
        mock_get_path.return_value = Path("/nonexistent/repo")

        result = write_fix_file("missing", "file.md", "content")

        assert result["ok"] is False
        assert "not found" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_successful_file_write(self, mock_get_path, tmp_path):
        """Should write file successfully."""
        mock_get_path.return_value = tmp_path

        result = write_fix_file("repo", "docs/fix.md", "# Fix notes\n\nFixed the bug.")

        assert result["ok"] is True
        assert "file_path" in result

        written_file = tmp_path / "docs" / "fix.md"
        assert written_file.exists()
        assert "Fix notes" in written_file.read_text()

    @patch("src.tools.git_ops._get_repo_path")
    def test_creates_parent_directories(self, mock_get_path, tmp_path):
        """Should create nested directories."""
        mock_get_path.return_value = tmp_path

        result = write_fix_file("repo", "deep/nested/path/file.md", "content")

        assert result["ok"] is True
        assert (tmp_path / "deep" / "nested" / "path" / "file.md").exists()


class TestCommitAndPush:
    """Tests for commit_and_push function."""

    def test_empty_message_returns_error(self):
        """Should reject empty commit message."""
        result = commit_and_push("repo", "", "branch", executor=MockGitExecutor())
        assert result["ok"] is False
        assert "empty commit message" in result["error"]

    def test_empty_branch_returns_error(self):
        """Should reject empty branch name."""
        result = commit_and_push("repo", "message", "", executor=MockGitExecutor())
        assert result["ok"] is False
        assert "empty branch name" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_missing_repo_returns_error(self, mock_get_path):
        """Should error if repo doesn't exist."""
        mock_get_path.return_value = Path("/nonexistent/repo")

        result = commit_and_push("missing", "msg", "branch", executor=MockGitExecutor())

        assert result["ok"] is False
        assert "not found" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_no_changes_returns_error(self, mock_get_path, tmp_path):
        """Should error if no changes to commit."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor(
            command_results={"status --porcelain": (0, "", "")}
        )

        result = commit_and_push("repo", "fix: something", "fix/branch", executor=executor)

        assert result["ok"] is False
        assert "no changes" in result["error"]

    @patch("src.tools.git_ops._get_repo_path")
    def test_successful_commit_and_push(self, mock_get_path, tmp_path):
        """Should commit and push successfully."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor(
            command_results={
                "status --porcelain": (0, "M file.md", ""),
                "rev-parse HEAD": (0, "abc12345", ""),
            }
        )

        result = commit_and_push("repo", "fix: bug", "fix/branch", executor=executor)

        assert result["ok"] is True
        assert result["commit_sha"] == "abc12345"
        assert result["pushed"] is True

    @patch("src.tools.git_ops._get_repo_path")
    def test_push_failure_still_returns_commit_sha(self, mock_get_path, tmp_path):
        """Should return commit info even if push fails."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor(
            command_results={
                "status --porcelain": (0, "M file.md", ""),
                "rev-parse HEAD": (0, "def67890", ""),
                "push -u": (1, "", "push failed"),
            }
        )

        result = commit_and_push("repo", "fix: bug", "fix/branch", executor=executor)

        assert result["ok"] is True
        assert result["commit_sha"] == "def67890"
        assert result["pushed"] is False
        assert "push_error" in result

    @patch("src.tools.git_ops._get_repo_path")
    def test_timeout_returns_error(self, mock_get_path, tmp_path):
        """Should handle git timeout."""
        mock_get_path.return_value = tmp_path
        executor = MockGitExecutor(should_timeout=True)

        result = commit_and_push("repo", "msg", "branch", executor=executor)

        assert result["ok"] is False
        assert "timed out" in result["error"]


class TestListRepos:
    """Tests for list_repos function."""

    @patch("src.tools.git_ops.get_settings")
    def test_nonexistent_mount_path(self, mock_settings):
        """Should return empty list if mount path doesn't exist."""
        mock_settings.return_value = MagicMock(codebase_mount_path="/nonexistent")

        result = list_repos()

        assert result["ok"] is True
        assert result["repos"] == []

    @patch("src.tools.git_ops.get_settings")
    def test_finds_git_repos(self, mock_settings, tmp_path):
        """Should find directories with .git folders."""
        mock_settings.return_value = MagicMock(codebase_mount_path=str(tmp_path))

        # Create mock repos
        (tmp_path / "repo1" / ".git").mkdir(parents=True)
        (tmp_path / "repo2" / ".git").mkdir(parents=True)
        (tmp_path / "not-a-repo").mkdir()  # No .git

        result = list_repos()

        assert result["ok"] is True
        assert set(result["repos"]) == {"repo1", "repo2"}

    @patch("src.tools.git_ops.get_settings")
    def test_ignores_files(self, mock_settings, tmp_path):
        """Should ignore files, only return directories."""
        mock_settings.return_value = MagicMock(codebase_mount_path=str(tmp_path))

        (tmp_path / "repo" / ".git").mkdir(parents=True)
        (tmp_path / "readme.md").write_text("hi")

        result = list_repos()

        assert result["ok"] is True
        assert result["repos"] == ["repo"]
