
import logging
import time
from typing import TypeVar

from openai import (
    OpenAI,
    APIError,
    AuthenticationError,
    PermissionDeniedError 
)

from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings
from app.tracing import record_model
from app.schemas.llm import LLMAttempt, LLMMetadata


logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMServiceError(Exception):
    """Raised when no model returns a usable response."""

    def __init__(self, message, attempts):
        super().__init__(message)
        self.attempts = attempts


class InvalidModelResponse(Exception):
    """Raised when the model response is incomplete."""


class LLMService:

    def __init__(
        self,
        settings: Settings | None = None,
        client=None
    ):

        self.settings = settings or get_settings()

        self.client = client or OpenAI(
            api_key=self.settings.openrouter_api_key,
            base_url=self.settings.openrouter_base_url,
            timeout=self.settings.timeout,
            max_retries=0
        )

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[T],
        prompt_version: str = "v1"
    ) -> tuple[T, LLMMetadata]:

        request_start = time.perf_counter()

        models = list(dict.fromkeys([
            self.settings.primary_model,
            self.settings.fallback_model
        ]))

        attempts = []

        for index, model in enumerate(models):

            attempt_start = time.perf_counter()
            response = None
            error = None

            try:

                response = (
                    self.client.chat.completions.create(
                        model=model,
                        messages=[
                            {
                                "role": "system",
                                "content": system_prompt
                            },
                            {
                                "role": "user",
                                "content": user_prompt
                            }
                        ],
                        temperature=self.settings.temperature,
                        max_tokens=self.settings.max_tokens,
                        response_format={
                            "type": "json_schema",
                            "json_schema": {
                                "name": response_schema.__name__,
                                "strict": True,
                                "schema": (
                                    response_schema.model_json_schema()
                                )
                            }
                        },
                        extra_body={
                            "provider": {
                                "require_parameters": True
                            }
                        }
                    )
                )

                if not response.choices:
                    raise InvalidModelResponse(
                        "No choices returned"
                    )

                choice = response.choices[0]

                if choice.finish_reason != "stop":
                    raise InvalidModelResponse(
                        "Model response did not finish normally"
                    )

                content = choice.message.content

                if not content:
                    raise InvalidModelResponse(
                        "Model returned empty content"
                    )

                result = response_schema.model_validate_json(
                    content
                )

            except (
                APIError,
                ValidationError,
                InvalidModelResponse
            ) as exc:

                error = exc

            usage = (
                response.usage
                if response is not None
                else None
            )

            attempt = LLMAttempt(
                requested_model=model,
                actual_model=(
                    response.model
                    if response is not None
                    else None
                ),
                prompt_tokens=(
                    usage.prompt_tokens if usage else None
                ),
                completion_tokens=(
                    usage.completion_tokens if usage else None
                ),
                total_tokens=(
                    usage.total_tokens if usage else None
                ),
                latency_ms=round(
                    (time.perf_counter() - attempt_start)
                    * 1000,
                    2
                ),
                success=error is None,
                error_type=(
                    type(error).__name__ if error else None
                )
            )

            attempts.append(attempt)
            record_model(attempt, prompt_version)

            logger.info(
                "llm_attempt %s",
                attempt.model_dump_json()
            )

            if error is None:

                metadata = LLMMetadata(
                    model=response.model,
                    fallback_used=index > 0,
                    latency_ms=round(
                        (time.perf_counter() - request_start)
                        * 1000,
                        2
                    ),
                    prompt_version=prompt_version,
                    attempts=attempts
                )

                return result, metadata

            if isinstance(
                error,
                (AuthenticationError, PermissionDeniedError)
            ):
                break

            logger.warning(
                "Model %s failed with %s",
                model,
                type(error).__name__
            )

        raise LLMServiceError(
            "No configured model returned a valid response.",
            attempts
        )
