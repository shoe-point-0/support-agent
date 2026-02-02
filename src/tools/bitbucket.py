"""Bitbucket PR creation tool for the support agent.

Per AGENTS.md: Creates PRs that modify markdown or test files to prove
"Tool Usage" works. We do NOT try to fix real code - just demonstrate
the capability.
"""

from pathlib import Path
from typing import Any, Callable, Protocol
import httpx

from config import get_settings


class BitbucketClient(Protocol):
    """Protocol for Bitbucket API operations (enables DI for testing)."""

    def create_pull_request(
        self,
        workspace: str,
        repo_slug: str,
        title: str,
        source_branch: str,
        destination_branch: str,
        description: str,
        draft: bool = False,
    ) -> dict[str, Any]: ...


class DefaultBitbucketClient:
    """Default Bitbucket client using httpx."""

    def __init__(self, username: str, app_password: str):
        self.auth = (username, app_password)
        self.base_url = "https://api.bitbucket.org/2.0"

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
        """Create a pull request via Bitbucket REST API."""
        url = f"{self.base_url}/repositories/{workspace}/{repo_slug}/pullrequests"
        
        # Prefix title with [DRAFT] for visibility if creating as draft
        pr_title = f"[DRAFT] {title}" if draft else title
        
        payload = {
            "title": pr_title,
            "source": {"branch": {"name": source_branch}},
            "destination": {"branch": {"name": destination_branch}},
            "description": description,
        }

        response = httpx.post(
            url,
            json=payload,
            auth=self.auth,
            headers={"Content-Type": "application/json"},
            timeout=30.0,
        )
        response.raise_for_status()
        return response.json()


class LocalFallbackClient:
    """Fallback client that writes PR info to a local file."""

    def __init__(self, output_dir: Path | None = None):
        self.output_dir = output_dir or Path(__file__).parent.parent.parent / "data"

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
        """Write PR details to local file as fallback."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        pr_file = self.output_dir / "pending_prs.txt"

        pr_title = f"[DRAFT] {title}" if draft else title
        pr_content = f"""
---
Title: {pr_title}
Repository: {workspace}/{repo_slug}
Source Branch: {source_branch}
Destination Branch: {destination_branch}
Description: {description}
Draft: {draft}
Status: PENDING_MANUAL_CREATION
---
"""
        with pr_file.open("a") as f:
            f.write(pr_content)

        return {
            "id": "local-fallback",
            "links": {"html": {"href": f"file://{pr_file}"}},
            "title": pr_title,
        }


def create_pr(
    title: str,
    description: str,
    source_branch: str = "fix/agent-generated",
    destination_branch: str | None = None,
    workspace: str | None = None,
    repo_slug: str | None = None,
    bitbucket_client: BitbucketClient | None = None,
    use_fallback: bool = False,
    draft: bool | None = None,
) -> dict[str, Any]:
    """Create a pull request for the fix.

    Args:
        title: PR title
        description: PR description with fix details
        source_branch: Branch with the fix
        destination_branch: Target branch (from settings if not provided)
        workspace: Bitbucket workspace (from settings if not provided)
        repo_slug: Repository slug (from settings if not provided)
        bitbucket_client: Optional client instance (for testing)
        use_fallback: If True, write to local file instead of API
        draft: Create as draft PR (from settings if not provided)

    Returns:
        Dict with 'ok', 'pr_id', and 'pr_url' on success,
        or 'ok' and 'error' on failure.
    """
    if not title or not title.strip():
        return {
            "ok": False,
            "error": "Error: empty PR title",
        }

    if not description or not description.strip():
        return {
            "ok": False,
            "error": "Error: empty PR description",
        }

    try:
        settings = get_settings()
        ws = workspace or getattr(settings, "bitbucket_workspace", "")
        repo = repo_slug or getattr(settings, "bitbucket_repo_slug", "")
        dest_branch = destination_branch or getattr(settings, "bitbucket_default_branch", "master")
        is_draft = draft if draft is not None else getattr(settings, "bitbucket_create_draft_prs", True)

        if use_fallback or bitbucket_client is None:
            if not getattr(settings, "enable_bitbucket_integration", True):
                use_fallback = True

            if not use_fallback:
                bb_username = getattr(settings, "bitbucket_username", "")
                bb_password = getattr(settings, "bitbucket_app_password", "")

                if not all([bb_username, bb_password, ws, repo]):
                    use_fallback = True

        if use_fallback:
            client: BitbucketClient = LocalFallbackClient()
        elif bitbucket_client is not None:
            client = bitbucket_client
        else:
            client = DefaultBitbucketClient(
                getattr(settings, "bitbucket_username", ""),
                getattr(settings, "bitbucket_app_password", ""),
            )

        result = client.create_pull_request(
            workspace=ws or "default-workspace",
            repo_slug=repo or "default-repo",
            title=title.strip(),
            source_branch=source_branch,
            destination_branch=dest_branch,
            description=description.strip(),
            draft=is_draft,
        )

        pr_id = result.get("id", "unknown")
        pr_url = result.get("links", {}).get("html", {}).get("href", "")

        return {
            "ok": True,
            "pr_id": str(pr_id),
            "pr_url": pr_url,
        }

    except httpx.HTTPStatusError as e:
        return {
            "ok": False,
            "error": f"Bitbucket API error: {e.response.status_code} - {e.response.text}",
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Error creating PR: {e}",
        }
