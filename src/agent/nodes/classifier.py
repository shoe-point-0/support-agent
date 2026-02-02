"""Classifier node for routing support requests.

Routes incoming messages to URGENT, STANDARD, or NEEDS_INFO paths
using structured LLM output for reliable routing decisions.
"""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from agent.state import AgentState


class ClassificationResult(BaseModel):
    """Structured output from the classifier LLM."""

    triage_type: Literal["URGENT", "STANDARD", "NEEDS_INFO"] = Field(
        description="Classification of the support request"
    )
    confidence: float = Field(
        ge=0.0, le=1.0, description="Confidence score for the classification"
    )
    reasoning: str = Field(description="Brief explanation of the classification decision")
    missing_info: list[str] = Field(
        default_factory=list,
        description="Information needed if triage_type is NEEDS_INFO",
    )


CLASSIFIER_SYSTEM_PROMPT = """You are a support request classifier. Analyze the user's message and classify it into one of three categories:

**URGENT** - Production outages, system-wide failures, security incidents
- Keywords: "down", "outage", "all users", "nobody can", "critical", "production", "500 error for all"
- Indicators: Revenue impact, complete service failure, security breach

**STANDARD** - Regular bugs, feature requests, improvements
- Specific reproducible issues
- Enhancement requests
- Non-blocking problems

**NEEDS_INFO** - Vague or incomplete reports requiring clarification
- Messages like "something is broken", "it's not working", "there's an issue"
- No specific details about what, where, or when

Respond with your classification, confidence (0.0-1.0), reasoning, and any missing information needed."""


class LLMClient(Protocol):
    """Protocol for LLM structured output calls."""

    def classify(self, system_prompt: str, user_message: str) -> ClassificationResult: ...


class OpenAIClassifierClient:
    """Default classifier using OpenAI with structured output."""

    def __init__(self, model: str | None = None):
        if model is None:
            from config import get_settings
            model = get_settings().openai_model
        self.model = model
        self._client: Any = None

    @property
    def client(self) -> Any:
        if self._client is None:
            from openai import OpenAI
            from config import get_settings

            self._client = OpenAI(api_key=get_settings().openai_api_key)
        return self._client

    def classify(self, system_prompt: str, user_message: str) -> ClassificationResult:
        """Call OpenAI with structured output."""
        response = self.client.beta.chat.completions.parse(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            response_format=ClassificationResult,
        )
        result = response.choices[0].message.parsed
        if result is None:
            raise ValueError("Failed to parse classification response")
        return result


def classify_request(
    state: AgentState,
    llm_client: LLMClient | None = None,
    system_prompt: str | None = None,
) -> AgentState:
    """Classifier node: analyzes user input and determines routing.

    Args:
        state: Current agent state with user_input
        llm_client: Optional LLM client for testing (defaults to OpenAI)
        system_prompt: Optional custom system prompt

    Returns:
        Updated state with triage_type, confidence, and tools_called
    """
    user_input = state.get("user_input", "")

    if not user_input or not user_input.strip():
        return {
            **state,
            "triage_type": "NEEDS_INFO",
            "confidence": 1.0,
            "missing_info": ["Please describe your issue"],
            "clarifying_question": "I'd be happy to help! Could you please describe the issue you're experiencing?",
            "tools_called": state.get("tools_called", []) + ["classify_request"],
        }

    client = llm_client or OpenAIClassifierClient()
    prompt = system_prompt or CLASSIFIER_SYSTEM_PROMPT

    try:
        result = client.classify(prompt, user_input)

        updated_state: AgentState = {
            **state,
            "triage_type": result.triage_type,
            "confidence": result.confidence,
            "tools_called": state.get("tools_called", []) + ["classify_request"],
        }

        if result.triage_type == "NEEDS_INFO":
            updated_state["missing_info"] = result.missing_info
            updated_state["clarifying_question"] = _generate_clarifying_question(
                result.missing_info
            )

        return updated_state

    except Exception as e:
        return {
            **state,
            "triage_type": "NEEDS_INFO",
            "confidence": 0.0,
            "errors": state.get("errors", []) + [f"Classification error: {e}"],
            "clarifying_question": "I encountered an issue processing your request. Could you please provide more details?",
            "tools_called": state.get("tools_called", []) + ["classify_request"],
        }


def _generate_clarifying_question(missing_info: list[str]) -> str:
    """Generate a clarifying question based on missing information."""
    if not missing_info:
        return "Could you please provide more details about the issue?"

    if len(missing_info) == 1:
        return f"Could you please clarify: {missing_info[0]}?"

    items = ", ".join(missing_info[:-1]) + f", and {missing_info[-1]}"
    return f"To help you better, could you please provide: {items}?"
