"""Local API for the synthetic banking assessment."""
import json
import logging
import os
from dataclasses import replace
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.agent.graph import Response, build_agent
from app.config import get_settings
from app.services.llm_service import LLMService
from app.tracing import trace_request
from app.agent.guardrails import PINS, trusted
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    customer_id: str = Field(pattern=r"^CUST-[0-9]{4}$", examples=["CUST-2000"])
    question: str = Field(min_length=1, max_length=1500, examples=["Was my annual fee waived?"])
    create_request: bool = Field(False, description="Allow a supported service request to be saved locally.")


class Problem(BaseModel):
    detail: str


def load_classifier():
    if os.getenv("LLM_ENABLED", "true").lower() in {"false", "0", "no"}:
        return None
    if not os.getenv("OPENROUTER_API_KEY", "").strip():
        logger.warning("No OpenRouter key. Using local intent rules only.")
        return None
    settings = get_settings()
    # Leave room for both providers within the UI's 30-second timeout.
    return LLMService(settings=replace(settings, timeout=min(settings.timeout, 12.0)))


def load_agent():
    today = date.today()
    chunks = ingest_corpus(DEFAULT_CORPUS)
    verified = {c.chunk_id for c in chunks if trusted(c, today)}
    if verified != set(PINS):
        raise ValueError("Missing or changed policy sections")
    return build_agent(HybridRetriever(chunks), llm=load_classifier())


def problem(code, detail):
    return JSONResponse(status_code=code, content={"detail": detail},
                        headers={"Cache-Control": "no-store"})


def create_app(factory=load_agent):
    @asynccontextmanager
    async def lifespan(app):
        app.state.agent = None
        try:
            app.state.agent = factory()
        except Exception as exc:
            logger.error("Agent initialization failed (%s)", type(exc).__name__)
        try:
            yield
        finally:
            app.state.agent = None

    api = FastAPI(title="Banking Policy Agent", version="1.0.0", lifespan=lifespan,
                  description="Local synthetic demo. Customer IDs select test records. "
                              "This API has no authentication. Use only on localhost.")

    @api.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return problem(422, "Expected a CUST-0000 format ID, a question of 1 to 1500 characters "
                       "and optionally a boolean create_request. Extra fields are forbidden.")

    @api.get("/health", tags=["Health"])
    def health():
        return {"status": "alive"}

    @api.get("/ready", tags=["Health"], responses={503: {"model": Problem}})
    def ready():
        if api.state.agent is None:
            return problem(503, "Agent unavailable. Check local policies and the MiniLM cache.")
        return {"status": "ready"}

    @api.post("/api/v1/chat", response_model=Response, tags=["Banking"],
              responses={code: {"model": Problem} for code in (422, 500, 503)})
    def chat(body: ChatRequest, request: Request):
        """Run one turn. Refusals and handled tool errors are structured agent outcomes.
        Check status before acting. Never automatically retry a ticket submission.
        """
        with trace_request() as trace:
            response = execute(body, trace)
            response.headers["X-Trace-ID"] = trace["trace_id"]
            trace["http_status"] = response.status_code
        # The context manager finalizes the same latency emitted to the terminal.
        if request.headers.get("X-Include-Trace") == "1":
            response.headers["X-Agent-Trace"] = json.dumps(trace, separators=(",", ":"))
        return response

    def execute(body, trace):
        agent = api.state.agent
        if agent is None:
            trace["error"] = "AgentUnavailable"
            return problem(503, "Agent unavailable.")
        try:
            result = Response.model_validate(agent.invoke(body.model_dump())["response"])
            trace["status"] = result.status
            return JSONResponse(content=result.model_dump(mode="json"),
                                headers={"Cache-Control": "no-store"})
        except Exception as exc:
            trace["error"] = type(exc).__name__
            return problem(500, "Unable to complete the request. Check with support before retrying.")

    return api


app = create_app()
