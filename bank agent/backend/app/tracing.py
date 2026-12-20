"""One request-local trace with an explicit allowlist of operational fields."""
import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import perf_counter
from uuid import uuid4

active = ContextVar("trace", default=None)
logger = logging.getLogger("uvicorn.error")


@contextmanager
def trace_request(emit=True):
    trace = dict(trace_id=uuid4().hex, steps=[], models=[], tokens=0,
                 fallback_used=False, prompt_version=None)
    token = active.set(trace)
    start = perf_counter()
    try:
        yield trace
    except Exception as exc:
        trace["error"] = type(exc).__name__
        raise
    finally:
        trace["latency_ms"] = round(1000 * (perf_counter() - start), 2)
        active.reset(token)
        if emit:
            logger.info("%s", json.dumps(trace))


def timed(name):
    def decorate(fn):
        @wraps(fn)
        def call(*args, **kwargs):
            trace = active.get()
            if trace is None:
                return fn(*args, **kwargs)
            step = {"name": name}
            trace["steps"].append(step)
            start = perf_counter()
            try:
                result = fn(*args, **kwargs)
                if name == "retrieve":
                    step["sections"] = len(result.get("evidence", {}))
                return result
            except Exception as exc:
                step["error"] = type(exc).__name__
                raise
            finally:
                step["ms"] = round(1000 * (perf_counter() - start), 2)
        return call
    return decorate


def record_model(attempt, version):
    trace = active.get()
    if trace is not None:
        trace["models"].append(attempt.model_dump())
        trace["tokens"] += attempt.total_tokens or 0
        trace["fallback_used"] = len(trace["models"]) > 1
        trace["prompt_version"] = version
