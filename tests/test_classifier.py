"""Unit tests for the classifier node.

All tests use dependency injection to avoid calling real LLM APIs.
"""

import pytest

from src.agent.nodes.classifier import (
    ClassificationResult,
    classify_request,
    _generate_clarifying_question,
    CLASSIFIER_SYSTEM_PROMPT,
)
from src.agent.state import AgentState


class MockLLMClient:
    """Mock LLM client for testing classifier logic."""

    def __init__(
        self,
        triage_type: str = "STANDARD",
        confidence: float = 0.9,
        reasoning: str = "Test reasoning",
        missing_info: list[str] | None = None,
        should_fail: bool = False,
        error_message: str = "Mock error",
    ):
        self.triage_type = triage_type
        self.confidence = confidence
        self.reasoning = reasoning
        self.missing_info = missing_info or []
        self.should_fail = should_fail
        self.error_message = error_message
        self.last_call: dict[str, str] = {}

    def classify(self, system_prompt: str, user_message: str) -> ClassificationResult:
        self.last_call = {
            "system_prompt": system_prompt,
            "user_message": user_message,
        }

        if self.should_fail:
            raise Exception(self.error_message)

        return ClassificationResult(
            triage_type=self.triage_type,  # type: ignore
            confidence=self.confidence,
            reasoning=self.reasoning,
            missing_info=self.missing_info,
        )


class TestClassifyRequest:
    """Tests for the classify_request node function."""

    def test_classifies_urgent_request(self):
        """Should classify production outages as URGENT."""
        mock_client = MockLLMClient(triage_type="URGENT", confidence=0.95)
        state: AgentState = {"user_input": "Production database is down!"}

        result = classify_request(state, llm_client=mock_client)

        assert result["triage_type"] == "URGENT"
        assert result["confidence"] == 0.95
        assert "classify_request" in result["tools_called"]

    def test_classifies_standard_request(self):
        """Should classify regular bugs as STANDARD."""
        mock_client = MockLLMClient(triage_type="STANDARD", confidence=0.85)
        state: AgentState = {"user_input": "There's a typo on the login page"}

        result = classify_request(state, llm_client=mock_client)

        assert result["triage_type"] == "STANDARD"
        assert result["confidence"] == 0.85

    def test_classifies_vague_request_as_needs_info(self):
        """Should classify vague messages as NEEDS_INFO."""
        mock_client = MockLLMClient(
            triage_type="NEEDS_INFO",
            confidence=0.8,
            missing_info=["What is broken?", "When did it start?"],
        )
        state: AgentState = {"user_input": "Something is broken"}

        result = classify_request(state, llm_client=mock_client)

        assert result["triage_type"] == "NEEDS_INFO"
        assert "missing_info" in result
        assert len(result["missing_info"]) == 2
        assert "clarifying_question" in result

    def test_empty_input_returns_needs_info(self):
        """Should handle empty input gracefully."""
        state: AgentState = {"user_input": ""}

        result = classify_request(state, llm_client=MockLLMClient())

        assert result["triage_type"] == "NEEDS_INFO"
        assert result["confidence"] == 1.0
        assert "clarifying_question" in result

    def test_whitespace_only_input_returns_needs_info(self):
        """Should handle whitespace-only input."""
        state: AgentState = {"user_input": "   "}

        result = classify_request(state, llm_client=MockLLMClient())

        assert result["triage_type"] == "NEEDS_INFO"

    def test_missing_user_input_returns_needs_info(self):
        """Should handle missing user_input field."""
        state: AgentState = {}

        result = classify_request(state, llm_client=MockLLMClient())

        assert result["triage_type"] == "NEEDS_INFO"

    def test_tracks_tools_called(self):
        """Should append to tools_called list."""
        mock_client = MockLLMClient(triage_type="STANDARD")
        state: AgentState = {
            "user_input": "Bug report",
            "tools_called": ["previous_tool"],
        }

        result = classify_request(state, llm_client=mock_client)

        assert result["tools_called"] == ["previous_tool", "classify_request"]

    def test_initializes_tools_called_if_missing(self):
        """Should create tools_called list if not present."""
        mock_client = MockLLMClient(triage_type="STANDARD")
        state: AgentState = {"user_input": "Bug report"}

        result = classify_request(state, llm_client=mock_client)

        assert result["tools_called"] == ["classify_request"]

    def test_passes_user_message_to_llm(self):
        """Should pass user input to LLM client."""
        mock_client = MockLLMClient()
        state: AgentState = {"user_input": "Specific bug report here"}

        classify_request(state, llm_client=mock_client)

        assert mock_client.last_call["user_message"] == "Specific bug report here"

    def test_uses_default_system_prompt(self):
        """Should use the default classifier system prompt."""
        mock_client = MockLLMClient()
        state: AgentState = {"user_input": "Test input"}

        classify_request(state, llm_client=mock_client)

        assert mock_client.last_call["system_prompt"] == CLASSIFIER_SYSTEM_PROMPT

    def test_accepts_custom_system_prompt(self):
        """Should allow custom system prompt."""
        mock_client = MockLLMClient()
        state: AgentState = {"user_input": "Test input"}
        custom_prompt = "Custom classifier instructions"

        classify_request(state, llm_client=mock_client, system_prompt=custom_prompt)

        assert mock_client.last_call["system_prompt"] == custom_prompt

    def test_handles_llm_error_gracefully(self):
        """Should return NEEDS_INFO on LLM failure."""
        mock_client = MockLLMClient(should_fail=True, error_message="API timeout")
        state: AgentState = {"user_input": "Valid input"}

        result = classify_request(state, llm_client=mock_client)

        assert result["triage_type"] == "NEEDS_INFO"
        assert result["confidence"] == 0.0
        assert "errors" in result
        assert any("API timeout" in err for err in result["errors"])
        assert "clarifying_question" in result

    def test_preserves_existing_state_fields(self):
        """Should not overwrite unrelated state fields."""
        mock_client = MockLLMClient(triage_type="STANDARD")
        state: AgentState = {
            "user_input": "Bug report",
            "channel_id": "C123",
            "thread_ts": "1234.5678",
            "user_id": "U456",
        }

        result = classify_request(state, llm_client=mock_client)

        assert result["channel_id"] == "C123"
        assert result["thread_ts"] == "1234.5678"
        assert result["user_id"] == "U456"


class TestClassificationResult:
    """Tests for the ClassificationResult Pydantic model."""

    def test_valid_urgent_result(self):
        """Should accept valid URGENT classification."""
        result = ClassificationResult(
            triage_type="URGENT",
            confidence=0.95,
            reasoning="Production is down",
            missing_info=[],
        )
        assert result.triage_type == "URGENT"

    def test_valid_standard_result(self):
        """Should accept valid STANDARD classification."""
        result = ClassificationResult(
            triage_type="STANDARD",
            confidence=0.8,
            reasoning="Regular bug fix",
        )
        assert result.triage_type == "STANDARD"

    def test_valid_needs_info_result(self):
        """Should accept valid NEEDS_INFO with missing info."""
        result = ClassificationResult(
            triage_type="NEEDS_INFO",
            confidence=0.7,
            reasoning="Too vague",
            missing_info=["What page?", "Error message?"],
        )
        assert result.triage_type == "NEEDS_INFO"
        assert len(result.missing_info) == 2

    def test_confidence_must_be_between_0_and_1(self):
        """Should reject confidence outside valid range."""
        with pytest.raises(ValueError):
            ClassificationResult(
                triage_type="STANDARD",
                confidence=1.5,
                reasoning="Test",
            )

    def test_confidence_can_be_zero(self):
        """Should accept confidence of 0."""
        result = ClassificationResult(
            triage_type="NEEDS_INFO",
            confidence=0.0,
            reasoning="Unknown",
        )
        assert result.confidence == 0.0

    def test_confidence_can_be_one(self):
        """Should accept confidence of 1."""
        result = ClassificationResult(
            triage_type="URGENT",
            confidence=1.0,
            reasoning="Definite outage",
        )
        assert result.confidence == 1.0

    def test_missing_info_defaults_to_empty_list(self):
        """Should default missing_info to empty list."""
        result = ClassificationResult(
            triage_type="STANDARD",
            confidence=0.9,
            reasoning="Clear issue",
        )
        assert result.missing_info == []


class TestGenerateClarifyingQuestion:
    """Tests for the clarifying question generator."""

    def test_empty_missing_info(self):
        """Should return generic question for empty list."""
        question = _generate_clarifying_question([])
        assert "more details" in question.lower()

    def test_single_missing_item(self):
        """Should format single item correctly."""
        question = _generate_clarifying_question(["the error message"])
        assert "the error message" in question
        assert "clarify" in question.lower()

    def test_multiple_missing_items(self):
        """Should format multiple items with proper grammar."""
        question = _generate_clarifying_question(["page", "error", "steps"])
        assert "page" in question
        assert "error" in question
        assert "steps" in question
        assert ", and " in question

    def test_two_missing_items(self):
        """Should handle exactly two items."""
        question = _generate_clarifying_question(["what", "when"])
        assert "what" in question
        assert "when" in question
