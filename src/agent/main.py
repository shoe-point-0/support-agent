"""Main entry point for the support agent.

This is a thin bootstrap module that:
1. Loads configuration
2. Creates the graph
3. Starts the Slack listener
"""

import logging
import sys

from config import get_settings
from slack_integration import create_slack_app, start_socket_mode

# Configure logging
settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.app_log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> int:
    """Run the support agent."""
    logger.info(f"Starting support agent in {settings.app_env} mode")
    logger.info(f"LangSmith tracing: {settings.langchain_tracing_v2}")
    logger.info(f"Project: {settings.langchain_project}")

    # Import and create graph
    from agent.graph import get_graph

    graph = get_graph()
    logger.info("Graph compiled successfully")

    # Create and start Slack app
    app = create_slack_app(graph_invoker=graph.invoke)
    
    try:
        start_socket_mode(app)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        return 0
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
