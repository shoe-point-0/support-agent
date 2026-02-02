"""Log search tool for the support agent.

Supports two modes (configured via LOG_MODE env var):
- static: Reads from a local log file (LOG_STATIC_PATH)
- docker: Tails logs from a Docker container (LOG_DOCKER_CONTAINER_ID)
"""

import subprocess
from pathlib import Path
from typing import Any, Callable, Literal

from config import get_settings


LogMode = Literal["static", "docker"]


def _get_project_root() -> Path:
    """Get the project root directory."""
    return Path(__file__).parent.parent.parent


def _static_log_reader(path: str | None = None) -> str:
    """Read logs from a static file.
    
    Args:
        path: Path to log file (relative to project root or absolute)
        
    Returns:
        Log file contents as string.
    """
    settings = get_settings()
    log_path_str = path or settings.log_static_path
    
    log_path = Path(log_path_str)
    if not log_path.is_absolute():
        log_path = _get_project_root() / log_path_str
    
    if not log_path.exists():
        return ""
    return log_path.read_text()


def _docker_log_reader(
    container_id: str | None = None,
    tail_lines: int | None = None,
    docker_executor: Callable[[list[str]], str] | None = None,
) -> str:
    """Tail logs from a Docker container.
    
    Args:
        container_id: Docker container ID or name
        tail_lines: Number of lines to tail
        docker_executor: Optional callable for running docker commands (for testing)
        
    Returns:
        Container log output as string.
    """
    settings = get_settings()
    cid = container_id or settings.log_docker_container_id
    lines = tail_lines or settings.log_docker_tail_lines
    
    if not cid:
        raise ValueError("Docker container ID not configured (LOG_DOCKER_CONTAINER_ID)")
    
    cmd = ["docker", "logs", "--tail", str(lines), cid]
    
    if docker_executor:
        return docker_executor(cmd)
    
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    
    if result.returncode != 0:
        raise RuntimeError(f"Docker logs failed: {result.stderr.strip()}")
    
    # Docker logs can output to both stdout and stderr
    return result.stdout + result.stderr


def search_logs(
    query: str,
    max_results: int = 10,
    mode: LogMode | None = None,
    log_reader: Callable[[], str] | None = None,
    container_id: str | None = None,
    static_path: str | None = None,
    docker_executor: Callable[[list[str]], str] | None = None,
) -> dict[str, Any]:
    """Search logs for entries matching the query.

    Args:
        query: Search term (case-insensitive substring match)
        max_results: Maximum number of log lines to return
        mode: Override log mode ('static' or 'docker'), defaults to settings
        log_reader: Optional callable that returns log content (for testing)
        container_id: Override Docker container ID
        static_path: Override static log file path
        docker_executor: Optional callable for docker commands (for testing)

    Returns:
        Dict with 'ok', 'matches' (list of matching lines), 'count', and 'mode' on success,
        or 'ok' and 'error' on failure.
    """
    if not query or not query.strip():
        return {
            "ok": False,
            "error": "Error: empty search query",
        }

    settings = get_settings()
    active_mode: LogMode = mode or settings.log_mode

    try:
        # Get log content
        if log_reader:
            content = log_reader()
        elif active_mode == "docker":
            content = _docker_log_reader(
                container_id=container_id,
                docker_executor=docker_executor,
            )
        else:  # static
            content = _static_log_reader(path=static_path)

        if not content:
            return {
                "ok": True,
                "matches": [],
                "count": 0,
                "mode": active_mode,
                "message": "No logs available",
            }

        # Search for matches
        query_lower = query.lower()
        matches: list[str] = []

        for line in content.splitlines():
            if query_lower in line.lower():
                matches.append(line.strip())
                if len(matches) >= max_results:
                    break

        return {
            "ok": True,
            "matches": matches,
            "count": len(matches),
            "mode": active_mode,
        }

    except ValueError as e:
        return {
            "ok": False,
            "error": str(e),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": "Error: Docker logs command timed out",
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Error searching logs: {e}",
        }
