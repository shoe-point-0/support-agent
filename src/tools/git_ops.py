"""Git operations tool for the support agent.

Provides branch creation, file changes, commits, and push operations
for mounted codebases. Uses subprocess to call git CLI.
"""

import subprocess
from pathlib import Path
from typing import Any, Callable, Protocol

from config import get_settings


class GitExecutor(Protocol):
    """Protocol for git command execution (enables DI for testing)."""

    def run(self, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]: ...


class DefaultGitExecutor:
    """Default git executor using subprocess."""

    def run(self, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=60,
        )


def _get_repo_path(repo_name: str) -> Path:
    """Get the full path to a mounted repository."""
    settings = get_settings()
    return Path(settings.codebase_mount_path) / repo_name


def _configure_git_user(repo_path: Path, executor: GitExecutor) -> None:
    """Configure git user for the repository."""
    settings = get_settings()
    executor.run(["config", "user.name", settings.git_user_name], cwd=repo_path)
    executor.run(["config", "user.email", settings.git_user_email], cwd=repo_path)


def create_branch(
    repo_name: str,
    branch_name: str,
    base_branch: str | None = None,
    executor: GitExecutor | None = None,
) -> dict[str, Any]:
    """Create a new branch in the repository.

    Args:
        repo_name: Name of the mounted repository
        branch_name: Name of the new branch to create
        base_branch: Branch to create from (from settings if not provided)
        executor: Optional git executor for testing

    Returns:
        Dict with 'ok' and 'branch' on success, or 'ok' and 'error' on failure.
    """
    if not branch_name or not branch_name.strip():
        return {"ok": False, "error": "Error: empty branch name"}

    repo_path = _get_repo_path(repo_name)
    if not repo_path.exists():
        return {"ok": False, "error": f"Error: repository not found at {repo_path}"}
    
    # Use settings default if base_branch not provided
    settings = get_settings()
    target_base = base_branch or getattr(settings, "bitbucket_default_branch", "master")

    git = executor or DefaultGitExecutor()

    try:
        _configure_git_user(repo_path, git)

        # Fetch latest from remote
        fetch_result = git.run(["fetch", "origin"], cwd=repo_path)
        if fetch_result.returncode != 0:
            return {"ok": False, "error": f"Error fetching: {fetch_result.stderr.strip()}"}

        # Checkout base branch and pull latest
        checkout_result = git.run(["checkout", target_base], cwd=repo_path)
        if checkout_result.returncode != 0:
            return {"ok": False, "error": f"Error checking out {target_base}: {checkout_result.stderr.strip()}"}

        pull_result = git.run(["pull", "origin", target_base], cwd=repo_path)
        if pull_result.returncode != 0:
            return {"ok": False, "error": f"Error pulling: {pull_result.stderr.strip()}"}

        # Create and checkout new branch
        branch_result = git.run(["checkout", "-b", branch_name.strip()], cwd=repo_path)
        if branch_result.returncode != 0:
            return {"ok": False, "error": f"Error creating branch: {branch_result.stderr.strip()}"}

        return {"ok": True, "branch": branch_name.strip()}

    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Error: git command timed out"}
    except Exception as e:
        return {"ok": False, "error": f"Error creating branch: {e}"}


def write_fix_file(
    repo_name: str,
    file_path: str,
    content: str,
) -> dict[str, Any]:
    """Write a fix file to the repository.

    Per AGENTS.md: We create PRs that modify markdown or test files
    to prove "Tool Usage" works.

    Args:
        repo_name: Name of the mounted repository
        file_path: Relative path within the repo (e.g., "docs/fix-notes.md")
        content: Content to write to the file

    Returns:
        Dict with 'ok' and 'file_path' on success, or 'ok' and 'error' on failure.
    """
    if not file_path or not file_path.strip():
        return {"ok": False, "error": "Error: empty file path"}

    if not content:
        return {"ok": False, "error": "Error: empty content"}

    repo_path = _get_repo_path(repo_name)
    if not repo_path.exists():
        return {"ok": False, "error": f"Error: repository not found at {repo_path}"}

    try:
        full_path = repo_path / file_path.strip()
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_text(content)

        return {"ok": True, "file_path": str(full_path)}

    except Exception as e:
        return {"ok": False, "error": f"Error writing file: {e}"}


def commit_and_push(
    repo_name: str,
    message: str,
    branch_name: str,
    executor: GitExecutor | None = None,
) -> dict[str, Any]:
    """Stage all changes, commit, and push to remote.

    Args:
        repo_name: Name of the mounted repository
        message: Commit message
        branch_name: Branch to push
        executor: Optional git executor for testing

    Returns:
        Dict with 'ok', 'commit_sha', and 'pushed' on success,
        or 'ok' and 'error' on failure.
    """
    if not message or not message.strip():
        return {"ok": False, "error": "Error: empty commit message"}

    if not branch_name or not branch_name.strip():
        return {"ok": False, "error": "Error: empty branch name"}

    repo_path = _get_repo_path(repo_name)
    if not repo_path.exists():
        return {"ok": False, "error": f"Error: repository not found at {repo_path}"}

    git = executor or DefaultGitExecutor()

    try:
        _configure_git_user(repo_path, git)

        # Stage all changes
        add_result = git.run(["add", "-A"], cwd=repo_path)
        if add_result.returncode != 0:
            return {"ok": False, "error": f"Error staging: {add_result.stderr.strip()}"}

        # Check if there are changes to commit
        status_result = git.run(["status", "--porcelain"], cwd=repo_path)
        if not status_result.stdout.strip():
            return {"ok": False, "error": "Error: no changes to commit"}

        # Commit
        commit_result = git.run(["commit", "-m", message.strip()], cwd=repo_path)
        if commit_result.returncode != 0:
            return {"ok": False, "error": f"Error committing: {commit_result.stderr.strip()}"}

        # Get commit SHA
        sha_result = git.run(["rev-parse", "HEAD"], cwd=repo_path)
        commit_sha = sha_result.stdout.strip()[:8] if sha_result.returncode == 0 else "unknown"

        # Push to remote
        push_result = git.run(["push", "-u", "origin", branch_name.strip()], cwd=repo_path)
        if push_result.returncode != 0:
            return {
                "ok": True,
                "commit_sha": commit_sha,
                "pushed": False,
                "push_error": push_result.stderr.strip(),
            }

        return {"ok": True, "commit_sha": commit_sha, "pushed": True}

    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Error: git command timed out"}
    except Exception as e:
        return {"ok": False, "error": f"Error committing/pushing: {e}"}


def list_repos() -> dict[str, Any]:
    """List all mounted repositories.

    Returns:
        Dict with 'ok' and 'repos' (list of repo names) on success,
        or 'ok' and 'error' on failure.
    """
    try:
        settings = get_settings()
        mount_path = Path(settings.codebase_mount_path)

        if not mount_path.exists():
            return {"ok": True, "repos": [], "message": "Mount path does not exist"}

        repos = [
            d.name for d in mount_path.iterdir()
            if d.is_dir() and (d / ".git").exists()
        ]

        return {"ok": True, "repos": repos}

    except Exception as e:
        return {"ok": False, "error": f"Error listing repos: {e}"}
