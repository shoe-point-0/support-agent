"""Unit tests for Slack tools.

All tests use mock clients to avoid calling real Slack API.
"""

import pytest
from typing import Any
from unittest.mock import MagicMock


class MockSlackResponse:
    """Mock Slack API response."""

    def __init__(self, data: dict[str, Any]):
        self._data = data

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)


class MockSlackClient:
    """Mock Slack WebClient for testing."""

    def __init__(
        self,
        should_fail: bool = False,
        error_code: str = "unknown_error",
    ):
        self.should_fail = should_fail
        self.error_code = error_code
        self.last_call: dict[str, Any] = {}

    def chat_postMessage(self, **kwargs: Any) -> MockSlackResponse:
        self.last_call = {"method": "chat_postMessage", **kwargs}
        if self.should_fail:
            from slack_sdk.errors import SlackApiError

            raise SlackApiError("error", {"error": self.error_code})
        return MockSlackResponse({
            "ok": True,
            "ts": "1234567890.123456",
            "channel": kwargs.get("channel", "C123"),
        })

    def auth_test(self) -> MockSlackResponse:
        self.last_call = {"method": "auth_test"}
        if self.should_fail:
            from slack_sdk.errors import SlackApiError

            raise SlackApiError("error", {"error": self.error_code})
        return MockSlackResponse({
            "ok": True,
            "user_id": "U12345",
            "user": "testbot",
            "bot_id": "B12345",
        })

    def conversations_open(self, **kwargs: Any) -> MockSlackResponse:
        self.last_call = {"method": "conversations_open", **kwargs}
        if self.should_fail:
            from slack_sdk.errors import SlackApiError

            raise SlackApiError("error", {"error": self.error_code})
        return MockSlackResponse({
            "ok": True,
            "channel": {"id": "D98765"},
        })


# ---------------------------------------------------------------------------
# Tests for post_outage_alert
# ---------------------------------------------------------------------------

class TestPostOutageAlert:
    """Tests for the outage alert tool."""

    def test_post_outage_alert_success(self, monkeypatch: pytest.MonkeyPatch):
        """Should post alert to configured channel."""
        from src.slack_integration.tools import post_outage_alert

        # Mock settings to have incidents channel
        mock_settings = MagicMock()
        mock_settings.slack_incidents_channel = "C-INCIDENTS"
        monkeypatch.setattr(
            "src.slack_integration.tools.get_settings",
            lambda: mock_settings,
        )

        mock_client = MockSlackClient()

        result = post_outage_alert(
            summary="Payments service is down",
            severity="CRITICAL",
            slack_client=mock_client,
        )

        assert result["ok"] is True
        assert result["severity"] == "CRITICAL"
        assert mock_client.last_call["channel"] == "C-INCIDENTS"
        assert "OUTAGE ALERT" in mock_client.last_call["text"]
        assert "🚨" in mock_client.last_call["text"]

    def test_post_outage_alert_high_severity_emoji(self, monkeypatch: pytest.MonkeyPatch):
        """Should use warning emoji for HIGH severity."""
        from src.slack_integration.tools import post_outage_alert

        mock_settings = MagicMock()
        mock_settings.slack_incidents_channel = "C123"
        monkeypatch.setattr(
            "src.slack_integration.tools.get_settings",
            lambda: mock_settings,
        )

        mock_client = MockSlackClient()

        post_outage_alert(
            summary="Minor issue",
            severity="HIGH",
            slack_client=mock_client,
        )

        assert "⚠️" in mock_client.last_call["text"]

    def test_post_outage_alert_channel_override(self, monkeypatch: pytest.MonkeyPatch):
        """Should allow channel override."""
        from src.slack_integration.tools import post_outage_alert

        mock_settings = MagicMock()
        mock_settings.slack_incidents_channel = "C-DEFAULT"
        monkeypatch.setattr(
            "src.slack_integration.tools.get_settings",
            lambda: mock_settings,
        )

        mock_client = MockSlackClient()

        result = post_outage_alert(
            summary="Test",
            channel="D-MY-DM",  # Override to DM
            slack_client=mock_client,
        )

        assert result["ok"] is True
        assert mock_client.last_call["channel"] == "D-MY-DM"

    def test_post_outage_alert_no_channel_configured(self, monkeypatch: pytest.MonkeyPatch):
        """Should fail if no channel configured."""
        from src.slack_integration.tools import post_outage_alert

        mock_settings = MagicMock()
        mock_settings.slack_incidents_channel = ""
        monkeypatch.setattr(
            "src.slack_integration.tools.get_settings",
            lambda: mock_settings,
        )

        result = post_outage_alert(summary="Test")

        assert result["ok"] is False
        assert "No incidents channel configured" in result["error"]

    def test_post_outage_alert_api_error(self, monkeypatch: pytest.MonkeyPatch):
        """Should handle Slack API errors gracefully."""
        from src.slack_integration.tools import post_outage_alert

        mock_settings = MagicMock()
        mock_settings.slack_incidents_channel = "C123"
        monkeypatch.setattr(
            "src.slack_integration.tools.get_settings",
            lambda: mock_settings,
        )

        mock_client = MockSlackClient(should_fail=True, error_code="channel_not_found")

        result = post_outage_alert(
            summary="Test",
            slack_client=mock_client,
        )

        assert result["ok"] is False
        assert "channel_not_found" in result["error"]


# ---------------------------------------------------------------------------
# Tests for get_my_user_id
# ---------------------------------------------------------------------------

class TestGetMyUserId:
    """Tests for the user ID helper."""

    def test_get_my_user_id_success(self):
        """Should return bot user info."""
        from src.slack_integration.tools import get_my_user_id

        mock_client = MockSlackClient()

        result = get_my_user_id(slack_client=mock_client)

        assert result["ok"] is True
        assert result["user_id"] == "U12345"
        assert result["user_name"] == "testbot"

    def test_get_my_user_id_api_error(self):
        """Should handle API errors."""
        from src.slack_integration.tools import get_my_user_id

        mock_client = MockSlackClient(should_fail=True, error_code="invalid_auth")

        result = get_my_user_id(slack_client=mock_client)

        assert result["ok"] is False
        assert "invalid_auth" in result["error"]


# ---------------------------------------------------------------------------
# Tests for open_dm_channel
# ---------------------------------------------------------------------------

class TestOpenDmChannel:
    """Tests for the DM channel opener."""

    def test_open_dm_channel_success(self):
        """Should return DM channel ID."""
        from src.slack_integration.tools import open_dm_channel

        mock_client = MockSlackClient()

        result = open_dm_channel(user_id="U99999", slack_client=mock_client)

        assert result["ok"] is True
        assert result["channel_id"] == "D98765"
        assert mock_client.last_call["users"] == ["U99999"]

    def test_open_dm_channel_api_error(self):
        """Should handle API errors."""
        from src.slack_integration.tools import open_dm_channel

        mock_client = MockSlackClient(should_fail=True, error_code="user_not_found")

        result = open_dm_channel(user_id="UBAD", slack_client=mock_client)

        assert result["ok"] is False
        assert "user_not_found" in result["error"]
