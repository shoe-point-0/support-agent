"""Slack Bolt application factory and handlers.

This module creates the Slack Bolt app and registers message handlers
that invoke the LangGraph workflow.
"""

import logging
from typing import Callable

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from config import get_settings
from slack_integration.tools import post_outage_alert, create_channel

logger = logging.getLogger(__name__)


def create_slack_app(
    graph_invoker: Callable[[dict], dict] | None = None,
) -> App:
    """Create and configure the Slack Bolt app.
    
    Args:
        graph_invoker: Optional callable that takes initial state dict
                       and returns final state dict. If None, handlers
                       will log but not process messages.
    
    Returns:
        Configured Slack Bolt App instance.
    """
    settings = get_settings()
    
    app = App(
        token=settings.slack_bot_token,
        signing_secret=settings.slack_signing_secret,
    )

    @app.event("app_mention")
    def handle_mention(event: dict, say: Callable) -> None:
        """Handle @mentions of the bot."""
        logger.info(f"Received app_mention event: {event}")
        _process_message(event, say, graph_invoker)

    @app.event("message")
    def handle_direct_message(event: dict, say: Callable) -> None:
        """Handle direct messages to the bot."""
        logger.debug(f"Received message event: {event}")
        # Only process DMs (channel type 'im')
        if event.get("channel_type") != "im":
            logger.debug(f"Ignoring non-DM message (channel_type={event.get('channel_type')})")
            return
        # Ignore bot's own messages
        if event.get("bot_id"):
            logger.debug("Ignoring bot message")
            return
        logger.info(f"Processing DM from {event.get('user')}")
        _process_message(event, say, graph_invoker)

    return app


def _process_message(
    event: dict,
    say: Callable,
    graph_invoker: Callable[[dict], dict] | None,
) -> None:
    """Process an incoming message through the graph.
    
    Args:
        event: Slack event payload
        say: Slack say function for responding
        graph_invoker: Graph invoke function
    """
    user_input = event.get("text", "")
    channel_id = event.get("channel", "")
    thread_ts = event.get("thread_ts") or event.get("ts", "")
    user_id = event.get("user", "")

    logger.info(f"Received message from {user_id} in {channel_id}: {user_input[:50]}...")

    if graph_invoker is None:
        logger.warning("No graph invoker configured - message not processed")
        say(
            text="⚙️ Support agent is starting up...",
            thread_ts=thread_ts,
        )
        return

    try:
        # Get settings for this request
        settings = get_settings()
        
        # Build initial state for the graph
        initial_state = {
            "user_input": user_input,
            "channel_id": channel_id,
            "thread_ts": thread_ts,
            "user_id": user_id,
            "messages": [{"role": "user", "content": user_input}],
            "retry_count": 0,
            "max_retries": settings.max_retries,
            "clarification_count": 0,
            "max_clarifications": settings.max_clarifications,
            "tools_called": [],
            "errors": [],
        }

        # Invoke the graph
        final_state = graph_invoker(initial_state)

        # Handle URGENT path: post outage alert and create incident channel
        triage_type = final_state.get("triage_type")
        if triage_type == "URGENT":
            _handle_urgent_actions(final_state)

        # Send final response back to thread
        final_summary = final_state.get("final_summary", "Task completed.")
        say(text=final_summary, thread_ts=thread_ts)

    except Exception as e:
        logger.exception(f"Error processing message: {e}")
        say(
            text=f"❌ Sorry, I encountered an error: {e}",
            thread_ts=thread_ts,
        )


def _handle_urgent_actions(state: dict) -> dict:
    """Execute Slack-side actions for URGENT path.
    
    Posts outage alert and creates incident channel.
    Updates state with actual timestamps/IDs.
    
    Args:
        state: Graph state with incident_channel_name set
        
    Returns:
        Updated state with actual Slack artifacts
    """
    user_input = state.get("user_input", "Unknown issue")
    incident_channel_name = state.get("incident_channel_name", "")
    
    # Post outage alert to incidents channel
    alert_result = post_outage_alert(
        summary=user_input,
        severity="CRITICAL",
    )
    if alert_result.get("ok"):
        state["outage_alert_ts"] = alert_result.get("ts", "")
        logger.info(f"Posted outage alert: {alert_result.get('ts')}")
    else:
        logger.error(f"Failed to post outage alert: {alert_result.get('error')}")
        state.setdefault("errors", []).append(alert_result.get("error", ""))
    
    # Create incident channel
    if incident_channel_name:
        channel_result = create_channel(
            name=incident_channel_name,
            is_private=False,
        )
        if channel_result.get("ok"):
            state["incident_channel_id"] = channel_result.get("channel_id", "")
            logger.info(f"Created incident channel: {channel_result.get('channel_name')}")
        else:
            logger.warning(f"Failed to create incident channel: {channel_result.get('error')}")
    
    return state


def start_socket_mode(app: App) -> None:
    """Start the app in Socket Mode.
    
    This is a blocking call that runs until interrupted.
    
    Args:
        app: Configured Slack Bolt App instance
    """
    settings = get_settings()
    handler = SocketModeHandler(app, settings.slack_app_token)
    logger.info("Starting Slack bot in Socket Mode...")
    handler.start()
