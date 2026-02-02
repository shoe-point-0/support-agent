"""Artifact logging for tracking created Jira tickets and PRs.

Provides a persistent audit trail of all artifacts created by the agent.
"""

from datetime import datetime, timezone
from pathlib import Path


def get_artifact_log_path() -> Path:
    """Get path to the artifact log file."""
    return Path(__file__).parent.parent.parent / "data" / "created_artifacts.log"


def log_artifact(
    artifact_type: str,
    identifier: str,
    url: str = "",
    metadata: dict | None = None,
) -> None:
    """Log a created artifact to the persistent log.

    Args:
        artifact_type: Type of artifact (e.g., "JIRA", "PR")
        identifier: Unique identifier (e.g., "SUP-123", "pr-id")
        url: URL to the artifact (if available)
        metadata: Optional additional metadata
    """
    log_path = get_artifact_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    
    parts = [timestamp, artifact_type, identifier]
    if url:
        parts.append(url)
    if metadata:
        meta_str = " | ".join(f"{k}={v}" for k, v in metadata.items())
        parts.append(meta_str)

    log_line = " | ".join(parts) + "\n"

    with log_path.open("a") as f:
        f.write(log_line)


def log_jira_ticket(key: str, url: str = "", summary: str = "") -> None:
    """Log a created Jira ticket."""
    metadata = {"summary": summary} if summary else None
    log_artifact("JIRA", key, url, metadata)


def log_pr(pr_id: str, url: str = "", title: str = "", is_fallback: bool = False) -> None:
    """Log a created PR (or fallback entry)."""
    metadata: dict = {}
    if title:
        metadata["title"] = title
    if is_fallback:
        metadata["fallback"] = "true"
    log_artifact("PR", pr_id, url, metadata if metadata else None)
