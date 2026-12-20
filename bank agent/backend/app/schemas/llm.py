# OpenRouter recommends using strict: true and require_parameters: true when requesting structured output, because support can vary across providers serving the same model. We must still validate the result locally


from typing import Literal

from pydantic import BaseModel, ConfigDict


class IntentResult(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    intent: Literal[
        "credit_limit_increase",
        "fees_and_charges",
        "transaction_dispute",
        "kyc",
        "account_information",
        "complaint",
        "unsupported"
    ]

    requires_account_state: bool


class LLMAttempt(BaseModel):

    requested_model: str
    actual_model: str | None = None

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None

    latency_ms: float

    success: bool
    error_type: str | None = None


class LLMMetadata(BaseModel):

    model: str
    fallback_used: bool
    latency_ms: float
    prompt_version: str

    attempts: list[LLMAttempt]
