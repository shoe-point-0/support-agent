"""12-Factor App configuration using pydantic-settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# Find project root (where .env lives)
_PROJECT_ROOT = Path(__file__).parent.parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # OpenAI / LLM
    openai_api_key: str
    openai_model: str = "gpt-4o"

    # LangSmith Traceability
    langchain_tracing_v2: bool = True
    langchain_api_key: str = ""
    langchain_project: str = "support-agent"
    langchain_endpoint: str = "https://api.smith.langchain.com"

    # Slack
    slack_bot_token: str = ""
    slack_app_token: str = ""
    slack_signing_secret: str = ""
    slack_incidents_channel: str = ""
    """Channel ID for outage alerts. Can be a channel (C...) or DM (D...) for testing."""

    # Application
    app_env: Literal["development", "staging", "production"] = "development"
    app_debug: bool = False
    app_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    app_port: int = 3000

    # Feature Flags
    enable_outage_alerts: bool = True
    enable_bitbucket_integration: bool = True

    # Agent Control / Reliability
    max_retries: int = 2
    """Maximum number of engineer→verifier retry loops before failing."""
    
    max_clarifications: int = 2
    """Maximum clarification requests before escalating."""

    # Log Tool Configuration
    log_mode: Literal["static", "docker"] = "static"
    """Log retrieval mode: 'static' reads from local files, 'docker' tails container logs."""
    
    log_static_path: str = "data/local_logs.txt"
    """Path to static log file (relative to project root or absolute)."""
    
    log_docker_container_id: str = ""
    """Docker container ID or name for live log tailing."""
    
    log_docker_tail_lines: int = 100
    """Number of lines to tail from Docker container."""

    # Git / Codebase Configuration
    codebase_mount_path: str = "/workspaces"
    """Base path where codebases are mounted inside container."""
    
    ssh_key_path: str = ""
    """Path to SSH private key on host (e.g., ~/.ssh/id_ed25519)."""
    
    ssh_key_container_path: str = "/root/.ssh/id_ed25519"
    """Path where SSH key is mounted inside container."""
    
    git_user_name: str = "Support Agent"
    """Git commit author name."""
    
    git_user_email: str = "support-agent@example.com"
    """Git commit author email."""
    
    # Jira Configuration
    jira_url: str = ""
    """Jira base URL (e.g., https://yourorg.atlassian.net/)."""
    
    jira_username: str = ""
    """Jira username/email for API auth."""
    
    jira_api_token: str = ""
    """Jira API token for auth."""
    
    jira_project: str = "SUP"
    """Default Jira project key."""

    # Bitbucket Configuration
    bitbucket_workspace: str = ""
    """Bitbucket workspace name."""
    
    bitbucket_repo_slug: str = ""
    """Default repository slug for PR creation."""
    
    bitbucket_username: str = ""
    """Bitbucket username for API auth."""
    
    bitbucket_app_password: str = ""
    """Bitbucket app password for API auth."""
    
    bitbucket_default_branch: str = "master"
    """Default destination branch for PRs (e.g., 'main' or 'master')."""
    
    bitbucket_create_draft_prs: bool = True
    """Create PRs as drafts to avoid cluttering reviewers' queues."""

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()
