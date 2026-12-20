
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.config import Settings
from app.schemas.llm import IntentResult

from app.services.llm_service import (
    LLMService,
    LLMServiceError
)


@pytest.fixture
def settings():

    return Settings(
        openrouter_api_key="fake-test-key",
        openrouter_base_url="https://example.com",
        primary_model="primary-model",
        fallback_model="fallback-model"
    )


def fake_response(content, model="primary-model"):

    return SimpleNamespace(
        model=model,
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(
                    content=content
                )
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=20,
            total_tokens=120
        )
    )


VALID_RESPONSE = """
{
    "intent": "credit_limit_increase",
    "requires_account_state": true
}
"""


def test_primary_model_success(settings):

    client = Mock()

    client.chat.completions.create.return_value = (
        fake_response(VALID_RESPONSE)
    )

    service = LLMService(
        settings=settings,
        client=client
    )

    result, metadata = service.generate_structured(
        system_prompt="Classify intent",
        user_prompt="Increase my limit",
        response_schema=IntentResult
    )

    assert result.intent == "credit_limit_increase"
    assert result.requires_account_state is True

    assert metadata.fallback_used is False
    assert len(metadata.attempts) == 1

    assert metadata.attempts[0].total_tokens == 120

    assert client.chat.completions.create.call_count == 1


def test_fallback_on_invalid_json(settings):

    client = Mock()

    client.chat.completions.create.side_effect = [
        fake_response("Invalid JSON"),
        fake_response(
            VALID_RESPONSE,
            model="fallback-model"
        )
    ]

    service = LLMService(
        settings=settings,
        client=client
    )

    result, metadata = service.generate_structured(
        system_prompt="Classify intent",
        user_prompt="Increase my limit",
        response_schema=IntentResult
    )

    assert result.intent == "credit_limit_increase"
    assert metadata.fallback_used is True
    assert metadata.model == "fallback-model"

    assert len(metadata.attempts) == 2

    assert metadata.attempts[0].success is False
    assert metadata.attempts[1].success is True

    assert client.chat.completions.create.call_count == 2


def test_both_models_fail(settings):

    client = Mock()

    client.chat.completions.create.side_effect = [
        fake_response("Invalid JSON"),
        fake_response("Still invalid JSON")
    ]

    service = LLMService(
        settings=settings,
        client=client
    )

    with pytest.raises(LLMServiceError) as exc:

        service.generate_structured(
            system_prompt="Classify intent",
            user_prompt="Increase my limit",
            response_schema=IntentResult
        )

    assert len(exc.value.attempts) == 2

    assert all(
        not attempt.success
        for attempt in exc.value.attempts
    )


def test_invalid_intent_rejected():

    with pytest.raises(ValueError):

        IntentResult.model_validate({
            "intent": "approve_everything",
            "requires_account_state": True
        })


def test_unexpected_field_rejected():

    with pytest.raises(ValueError):

        IntentResult.model_validate({
            "intent": "credit_limit_increase",
            "requires_account_state": True,
            "approved": True
        })
