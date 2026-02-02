"""Jira ticket creation tool for the support agent.

Creates tickets via Jira API. Uses dependency injection for testability.
Falls back to local file if API credentials are not configured.
"""

from pathlib import Path
from typing import Any, Callable, Protocol
import httpx
import uuid

from config import get_settings


class JiraClient(Protocol):
    """Protocol for Jira API operations (enables DI for testing)."""

    def create_issue(self, project: str, summary: str, description: str) -> dict[str, Any]: ...


class LocalFallbackJiraClient:
    """Fallback client that writes ticket info to a local file."""

    def __init__(self, output_dir: Path | None = None):
        self.output_dir = output_dir or Path(__file__).parent.parent.parent / "data"

    def create_issue(self, project: str, summary: str, description: str) -> dict[str, Any]:
        """Write ticket details to local file as fallback."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        tickets_file = self.output_dir / "pending_jira_tickets.txt"

        ticket_id = f"{project}-{uuid.uuid4().hex[:6].upper()}"
        ticket_content = f"""
---
Key: {ticket_id}
Project: {project}
Summary: {summary}
Description: {description}
Status: PENDING_MANUAL_CREATION
---
"""
        with tickets_file.open("a") as f:
            f.write(ticket_content)

        return {
            "key": ticket_id,
            "self": f"file://{tickets_file}",
        }


class DefaultJiraClient:
    """Default Jira client using httpx."""

    def __init__(self, base_url: str, email: str, api_token: str):
        self.base_url = base_url.rstrip("/")
        self.auth = (email, api_token)

    def create_issue(self, project: str, summary: str, description: str) -> dict[str, Any]:
        """Create a Jira issue via REST API."""
        url = f"{self.base_url}/rest/api/3/issue"
        payload = {
            "fields": {
                "project": {"key": project},
                "summary": summary,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": description}],
                        }
                    ],
                },
                "issuetype": {"name": "Bug"},
                "customfield_11369": {"value": "no"},  # Bug found by customer
                "customfield_11419": 0,  # Bug Matrix NEW (PoC placeholder)
            }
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


def create_jira_ticket(
    summary: str,
    description: str,
    project: str = "SUP",
    jira_client: JiraClient | None = None,
) -> dict[str, Any]:
    """Create a Jira ticket for the support issue.

    Args:
        summary: Ticket summary/title
        description: Detailed description of the issue
        project: Jira project key (default: SUP)
        jira_client: Optional Jira client instance (for testing)

    Returns:
        Dict with 'ok', 'key', and 'url' on success,
        or 'ok' and 'error' on failure.
    """
    if not summary or not summary.strip():
        return {
            "ok": False,
            "error": "Error: empty ticket summary",
        }

    if not description or not description.strip():
        return {
            "ok": False,
            "error": "Error: empty ticket description",
        }

    try:
        use_fallback = False
        if jira_client is None:
            settings = get_settings()
            jira_url = settings.jira_url
            jira_email = settings.jira_username
            jira_token = settings.jira_api_token

            if not all([jira_url, jira_email, jira_token]):
                use_fallback = True

            if use_fallback:
                jira_client = LocalFallbackJiraClient()
            else:
                jira_client = DefaultJiraClient(jira_url, jira_email, jira_token)

        result = jira_client.create_issue(project, summary.strip(), description.strip())

        issue_key = result.get("key", "UNKNOWN")
        issue_url = result.get("self", "")

        return {
            "ok": True,
            "key": issue_key,
            "url": issue_url,
        }

    except httpx.HTTPStatusError as e:
        # Fall back to local file on API error
        fallback_client = LocalFallbackJiraClient()
        result = fallback_client.create_issue(project, summary.strip(), description.strip())
        return {
            "ok": True,
            "key": result.get("key", "UNKNOWN"),
            "url": result.get("self", ""),
            "fallback": True,
            "original_error": f"Jira API error: {e.response.status_code} - {e.response.text}",
        }
    except Exception as e:
        # Fall back to local file on any error
        fallback_client = LocalFallbackJiraClient()
        result = fallback_client.create_issue(project, summary.strip(), description.strip())
        return {
            "ok": True,
            "key": result.get("key", "UNKNOWN"),
            "url": result.get("self", ""),
            "fallback": True,
            "original_error": f"Error creating Jira ticket: {e}",
        }
