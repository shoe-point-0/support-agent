"""Slack tools for LangGraph nodes.

These are callable tools that nodes invoke to interact with Slack.
They return strings (success/error) so the LLM can see results.
"""

from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from config import get_settings


def _get_client() -> WebClient:
    """Get configured Slack WebClient."""
    settings = get_settings()
    return WebClient(token=settings.slack_bot_token)


def post_message(
    channel: str,
    text: str,
    thread_ts: str | None = None,
) -> dict[str, Any]:
    """Post a message to a Slack channel or thread.
    
    Args:
        channel: Channel ID or name
        text: Message text
        thread_ts: Optional thread timestamp for replies
        
    Returns:
        Dict with 'ok', 'ts', and 'channel' on success,
        or 'ok' and 'error' on failure.
    """
    try:
        client = _get_client()
        response = client.chat_postMessage(
            channel=channel,
            text=text,
            thread_ts=thread_ts,
        )
        return {
            "ok": True,
            "ts": response["ts"],
            "channel": response["channel"],
        }
    except SlackApiError as e:
        return {
            "ok": False,
            "error": f"Slack API error: {e.response['error']}",
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Error posting message: {e}",
        }


def create_channel(
    name: str,
    is_private: bool = False,
) -> dict[str, Any]:
    """Create a new Slack channel.
    
    Args:
        name: Channel name (will be normalized by Slack)
        is_private: Whether to create a private channel
        
    Returns:
        Dict with 'ok', 'channel_id', and 'channel_name' on success,
        or 'ok' and 'error' on failure.
    """
    try:
        client = _get_client()
        response = client.conversations_create(
            name=name,
            is_private=is_private,
        )
        return {
            "ok": True,
            "channel_id": response["channel"]["id"],
            "channel_name": response["channel"]["name"],
        }
    except SlackApiError as e:
        error_msg = e.response.get("error", str(e))
        # Handle "name_taken" gracefully - channel already exists
        if error_msg == "name_taken":
            return {
                "ok": False,
                "error": f"Channel '{name}' already exists",
            }
        return {
            "ok": False,
            "error": f"Slack API error: {error_msg}",
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Error creating channel: {e}",
        }


def ask_user(
    channel: str,
    question: str,
    thread_ts: str | None = None,
) -> dict[str, Any]:
    """Ask the user a clarifying question in a thread.
    
    This is a semantic wrapper around post_message for the NEEDS_INFO flow.
    
    Args:
        channel: Channel ID
        question: The clarifying question to ask
        thread_ts: Thread timestamp (required for threaded conversation)
        
    Returns:
        Dict with 'ok', 'ts', 'channel', and 'question' on success,
        or 'ok' and 'error' on failure.
    """
    result = post_message(
        channel=channel,
        text=f"🤔 I need a bit more information:\n\n{question}",
        thread_ts=thread_ts,
    )
    if result["ok"]:
        result["question"] = question
    return result


def post_outage_alert(
    summary: str,
    severity: str = "HIGH",
    channel: str | None = None,
    slack_client: WebClient | None = None,
) -> dict[str, Any]:
    """Post an outage alert to the configured incidents channel.
    
    The target channel is determined by (in order of precedence):
    1. The 'channel' parameter if provided
    2. SLACK_INCIDENTS_CHANNEL env var
    
    For testing, set SLACK_INCIDENTS_CHANNEL to your own DM channel ID.
    
    Args:
        summary: Brief description of the outage
        severity: Severity level (HIGH, CRITICAL)
        channel: Override channel ID (defaults to SLACK_INCIDENTS_CHANNEL)
        slack_client: Optional WebClient for testing (dependency injection)
        
    Returns:
        Dict with 'ok', 'ts', and 'channel' on success,
        or 'ok' and 'error' on failure.
    """
    settings = get_settings()
    target_channel = channel or settings.slack_incidents_channel
    
    if not target_channel:
        return {
            "ok": False,
            "error": "Error: No incidents channel configured (set SLACK_INCIDENTS_CHANNEL)",
        }
    
    emoji = "🚨" if severity == "CRITICAL" else "⚠️"
    text = f"{emoji} *OUTAGE ALERT* [{severity}]\n\n{summary}\n\n_Incident channel being created..._"
    
    try:
        client = slack_client or _get_client()
        response = client.chat_postMessage(
            channel=target_channel,
            text=text,
        )
        return {
            "ok": True,
            "ts": response["ts"],
            "channel": response["channel"],
            "severity": severity,
        }
    except SlackApiError as e:
        return {
            "ok": False,
            "error": f"Slack API error: {e.response['error']}",
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"Error posting outage alert: {e}",
        }


def get_my_user_id(slack_client: WebClient | None = None) -> dict[str, Any]:
    """Get the bot's own user ID (useful for finding your DM channel).
    
    To test outage alerts via DM:
    1. Call this to get your Slack user ID
    2. Open a DM with the bot in Slack
    3. Use the Slack API or browser to find the DM channel ID (starts with D)
    4. Set SLACK_INCIDENTS_CHANNEL to that DM channel ID
    
    Args:
        slack_client: Optional WebClient for testing
        
    Returns:
        Dict with 'ok', 'user_id', and 'user_name' on success.
    """
    try:
        client = slack_client or _get_client()
        response = client.auth_test()
        return {
            "ok": True,
            "user_id": response["user_id"],
            "user_name": response["user"],
            "bot_id": response.get("bot_id", ""),
        }
    except SlackApiError as e:
        return {
            "ok": False,
            "error": f"Slack API error: {e.response['error']}",
        }


def open_dm_channel(user_id: str, slack_client: WebClient | None = None) -> dict[str, Any]:
    """Open a DM channel with a user (returns channel ID for testing).
    
    Use this to get the DM channel ID for SLACK_INCIDENTS_CHANNEL.
    
    Args:
        user_id: Slack user ID to open DM with
        slack_client: Optional WebClient for testing
        
    Returns:
        Dict with 'ok' and 'channel_id' on success.
    """
    try:
        client = slack_client or _get_client()
        response = client.conversations_open(users=[user_id])
        return {
            "ok": True,
            "channel_id": response["channel"]["id"],
        }
    except SlackApiError as e:
        return {
            "ok": False,
            "error": f"Slack API error: {e.response['error']}",
        }
