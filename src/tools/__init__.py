"""Tools for the support agent.

All tools return dict with 'ok' bool and either success data or 'error' string.
This allows the LLM to see errors and retry.
"""

from tools.logs import search_logs
from tools.jira import create_jira_ticket
from tools.bitbucket import create_pr
from tools.git_ops import create_branch, write_fix_file, commit_and_push, list_repos

__all__ = [
    "search_logs",
    "create_jira_ticket",
    "create_pr",
    "create_branch",
    "write_fix_file",
    "commit_and_push",
    "list_repos",
]
