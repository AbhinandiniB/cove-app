
import os
from pathlib import Path
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

# One important difference between a dataclass and Pydantic is that a standard dataclass does not automatically perform runtime type validation.

# Here, we explicitly convert environment variables to their expected types.

# Why have we not used Pydantic here?
@dataclass(frozen=True)#frozen=True prevents oridinary modification of the settings after creation
class Settings:
    openrouter_api_key: str
    openrouter_base_url: str
    primary_model: str
    fallback_model: str

    timeout: float = 30.0
    temperature: float = 0.0
    max_tokens: int = 1024


def get_settings() -> Settings:

    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:
        raise ValueError(
            "OPENROUTER_API_KEY is missing from .env"
        )

    return Settings(
        openrouter_api_key=api_key,
        openrouter_base_url=os.getenv(
            "OPENROUTER_BASE_URL",
            "https://openrouter.ai/api/v1"
        ),
        primary_model=os.environ["PRIMARY_MODEL"],
        fallback_model=os.environ["FALLBACK_MODEL"],
        timeout=float(os.getenv("LLM_TIMEOUT", "30")),
        temperature=float(
            os.getenv("LLM_TEMPERATURE", "0")
        ),
        max_tokens=int(
            os.getenv("LLM_MAX_TOKENS", "1024")
        )
    )
