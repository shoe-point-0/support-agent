# Support Agent

AI-powered bug triage agent with Slack integration, LangGraph workflow, and LangSmith traceability.

## Architecture

```
                              ┌─────────────────────────────────────────────────┐
                              │                   SLACK                         │
                              │              (Socket Mode)                      │
                              └─────────────────────┬───────────────────────────┘
                                                    │
                                                    ▼
┌───────────────────────────────────────────────────────────────────────────────────────────┐
│                                      LANGGRAPH                                            │
│                                                                                           │
│   ┌─────────────┐                                                                         │
│   │             │                                                                         │
│   │  CLASSIFIER │──────────────────────────────────────────────────────────┐              │
│   │             │                                                          │              │
│   └──────┬──────┘                                                          │              │
│          │                                                                 │              │
│          ├─────────────────────┬───────────────────────────┐               │              │
│          │                     │                           │               │              │
│          ▼                     ▼                           ▼               │              │
│   ┌─────────────┐       ┌─────────────┐             ┌─────────────┐        │              │
│   │   URGENT    │       │  STANDARD   │             │ NEEDS_INFO  │        │              │
│   └──────┬──────┘       └──────┬──────┘             └──────┬──────┘        │              │
│          │                     │                           │               │              │
│          ▼                     │                           ▼               │              │
│   ┌─────────────┐              │                    ┌─────────────┐        │              │
│   │   OUTAGE    │              │                    │   CLARIFY   │────────┼──► END       │
│   │  PROTOCOL   │              │                    │  (ask_user) │        │              │
│   └──────┬──────┘              │                    └─────────────┘        │              │
│          │                     │                                           │              │
│          │  ┌──────────────────┘                                           │              │
│          │  │                                                              │              │
│          ▼  ▼                                                              │              │
│   ┌─────────────┐         ┌─────────────┐                                  │              │
│   │             │         │             │                                  │              │
│   │  ENGINEER   │◄────────│  VERIFIER   │──── PASS ────────────────────────┼──► END       │
│   │             │  RETRY  │             │                                  │              │
│   └──────┬──────┘         └──────┬──────┘                                  │              │
│          │                       ▲                                         │              │
│          └───────────────────────┘                                         │              │
│                                                                            │              │
└───────────────────────────────────────────────────────────────────────────────────────────┘
                              │                              │
                              ▼                              ▼
                    ┌─────────────────┐            ┌─────────────────┐
                    │      JIRA       │            │    BITBUCKET    │
                    │  (create ticket)│            │   (create PR)   │
                    └─────────────────┘            └─────────────────┘
```

### Graph Nodes (5)

| Node | Purpose |
|------|---------|
| **classifier** | Routes by urgency: URGENT / STANDARD / NEEDS_INFO |
| **outage_protocol** | Posts Slack alert, creates incident channel (unless one already exists)|
| **engineer** | Searches logs, creates Jira ticket + PR |
| **verifier** | Checks artifacts exist, retries if needed |
| **clarify** | Asks user for more details on vague requests |

### Tools (4)

| Tool | Description |
|------|-------------|
| `search_logs` | Searches `data/local_logs.txt` for error patterns |
| `create_jira_ticket` | Creates bug ticket via Jira REST API |
| `create_pr` | Creates PR via Bitbucket API (with git ops) |
| `post_outage_alert` | Posts to Slack incidents channel |

## Quick Start

```bash
# Install UV if not already installed
curl -LsSf https://astral.sh/uv/install.sh | sh

# Install dependencies
uv sync

# Copy environment file and configure
cp .env.example .env
# Edit .env with your API keys

# Run the agent
uv run python -m agent.main
```

## Docker

```bash
# Start all services
docker compose up -d

# View logs
docker compose logs -f support-agent
```

## Evaluation

```bash
# Run golden set evaluation (stdout)
uv run python -m evals.run_eval

# Save report as evidence - WARNING: will create REAL TICKETS AND PRs without dry-mode
uv run python -m evals.run_eval --output evals/eval_report.md

# Verbose mode (detailed error diagnostics)
uv run python -m evals.run_eval --verbose

# Preferred, us local fallbacks with logging as evidence of outputs
uv run python -m evals.run_eval --dry-run --verbose
```

The eval validates:
- **Triage classification** - correct routing decision (URGENT/STANDARD/NEEDS_INFO)
- **Tool sequence** - correct tools called in correct order
- **Artifacts** - required outputs exist (PR URL, Jira key, etc.)

## Development

```bash
# Install with dev dependencies
uv sync --all-extras

# Run all tests
uv run pytest

# Type check
uv run mypy src/

# Lint
uv run ruff check src/
```

## Testing Tools

### Run All Tool Tests

```bash
uv run pytest tests/test_tools.py -v
```

### Log Search Tool

Tests static file and Docker log modes:

```bash
# All log search tests
uv run pytest tests/test_tools.py -k "SearchLogs" -v

# Static mode only
uv run pytest tests/test_tools.py -k "SearchLogsStatic" -v

# Docker mode only
uv run pytest tests/test_tools.py -k "SearchLogsDocker" -v
```

Manual verification:

```bash
# Test log search against local_logs.txt
uv run python -c "from src.tools.logs import search_logs; print(search_logs('ERROR'))"

# Search for payment errors
uv run python -c "from src.tools.logs import search_logs; print(search_logs('payments'))"
```

### Jira Ticket Tool

```bash
# All Jira tests
uv run pytest tests/test_tools.py -k "CreateJiraTicket" -v
```

#### Verifying Jira Connection

1. **Configure credentials in `.env`:**

   ```bash
   JIRA_URL=https://yourorg.atlassian.net
   JIRA_USERNAME=your-email@example.com
   JIRA_API_TOKEN=your-api-token
   JIRA_PROJECT=SUP  # Your project key
   ```

   To generate an API token: [Atlassian API Tokens](https://id.atlassian.com/manage-profile/security/api-tokens)

2. **Test the connection (dry run):**

   ```bash
   uv run python -c "
   from src.config import get_settings
   s = get_settings()
   print(f'URL: {s.jira_url}')
   print(f'User: {s.jira_username}')
   print(f'Token: {\"configured\" if s.jira_api_token else \"MISSING\"}')
   print(f'Project: {s.jira_project}')
   "
   ```

3. **Create a test ticket:**

   ```bash
   uv run python -c "
   from src.tools.jira import create_jira_ticket
   result = create_jira_ticket(
       summary='[TEST] Agent connectivity check',
       description='This is a test ticket created by the support agent. Safe to delete.',
       project='SUP'  # Replace with your project key
   )
   print(result)
   # Expected: {'ok': True, 'key': 'SUP-123', 'url': '...'}
   "
   ```

4. **Troubleshooting:**

   | Error | Cause | Fix |
   |-------|-------|-----|
   | `Jira credentials not configured` | Missing env vars | Set `JIRA_URL`, `JIRA_USERNAME`, `JIRA_API_TOKEN` |
   | `401 Unauthorized` | Invalid token | Regenerate API token |
   | `404 Not Found` | Wrong URL or project | Check `JIRA_URL` format (no trailing slash) and project key exists |
   | `400 Bad Request` | Missing required fields | Check project has "Bug" issue type enabled |

5. **Inside Docker container:**

   ```bash
   docker exec support-agent python -c "
   from src.tools.jira import create_jira_ticket
   result = create_jira_ticket('[TEST] Docker connectivity', 'Test from container')
   print(result)
   "
   ```

### Bitbucket PR Tool

```bash
# All Bitbucket tests
uv run pytest tests/test_tools.py -k "CreatePR" -v
```

#### Verifying Bitbucket Connection

1. **Configure credentials in `.env`:**

   ```bash
   BITBUCKET_WORKSPACE=your-workspace
   BITBUCKET_REPO_SLUG=your-repo      # Just the repo name, not full URL
   BITBUCKET_USERNAME=your-username
   BITBUCKET_APP_PASSWORD=your-app-password
   ```

   To create an app password: [Bitbucket App Passwords](https://bitbucket.org/account/settings/app-passwords/) (requires `repository:write` and `pullrequest:write` scopes)

2. **Test the connection (dry run):**

   ```bash
   uv run python -c "
   from src.config import get_settings
   s = get_settings()
   print(f'Workspace: {s.bitbucket_workspace}')
   print(f'Repo Slug: {s.bitbucket_repo_slug}')
   print(f'Username: {s.bitbucket_username}')
   print(f'App Password: {\"configured\" if s.bitbucket_app_password else \"MISSING\"}')
   print(f'Integration Enabled: {s.enable_bitbucket_integration}')
   "
   ```

3. **Test Git operations (requires mounted repo):**

   ```bash
   uv run python -c "
   from src.tools.git_ops import list_repos
   result = list_repos()
   print(f'Mounted repos: {result}')
   "
   ```

4. **Test with local fallback (no API call):**

   ```bash
   uv run python -c "
   from src.tools.bitbucket import create_pr
   result = create_pr('Test PR', 'Test description', use_fallback=True)
   print(result)
   "
   # Check data/pending_prs.txt for the artifact
   ```

5. **Troubleshooting:**

   | Error | Cause | Fix |
   |-------|-------|-----|
   | `repository not found at /workspaces/target-repo` | No repos mounted or cache stale | Mount repo in docker-compose.override.yml, restart container |
   | `401 Unauthorized` | Invalid app password | Regenerate with correct scopes |
   | `403 Forbidden` | Insufficient permissions | App password needs `repository:write` and `pullrequest:write` |
   | `404 Not Found` | Wrong workspace/repo | Check `BITBUCKET_WORKSPACE` and `BITBUCKET_REPO_SLUG` values |

6. **Inside Docker container:**

   ```bash
   docker exec support-agent python -c "
   from src.tools.git_ops import list_repos
   from src.config import get_settings
   s = get_settings()
   print(f'Mount path: {s.codebase_mount_path}')
   print(f'Repos found: {list_repos()}')
   "
   ```

### Slack Tools

```bash
# All Slack tool tests
uv run pytest tests/test_slack_tools.py -v
```

Manual verification (requires Slack tokens in `.env`):

```bash
# Get your user ID
uv run python -c "from src.slack_integration.tools import get_my_user_id; print(get_my_user_id())"

# Open DM with bot (replace YOUR_USER_ID)
uv run python -c "from src.slack_integration.tools import open_dm_channel; print(open_dm_channel('YOUR_USER_ID'))"

# Test outage alert (set SLACK_INCIDENTS_CHANNEL first)
uv run python -c "from src.slack_integration.tools import post_outage_alert; print(post_outage_alert('Test alert'))"
```

## Project Structure

```
support-agent/
├── src/
│   ├── agent/          # LangGraph agent workflow
│   │   └── nodes/      # Graph nodes
│   ├── config/         # 12-factor settings
│   ├── tools/          # Agent tools
│   └── utils/          # Shared utilities
├── evals/              # Evaluation datasets
│   └── golden_set.json # Golden test cases
├── tests/              # Test suite
└── data/               # Runtime data
```

## Environment Variables

See `.env.example` for all configuration options. Key variables:

- `OPENAI_API_KEY` - OpenAI API key
- `LANGCHAIN_API_KEY` - LangSmith API key for tracing
- `SLACK_BOT_TOKEN` - Slack bot OAuth token
- `SLACK_APP_TOKEN` - Slack app-level token (for Socket Mode)
