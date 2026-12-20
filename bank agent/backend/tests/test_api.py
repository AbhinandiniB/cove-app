import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.agent.graph import reply
from app.main import create_app

URL = "/api/v1/chat"
BODY = {"customer_id": "CUST-2000", "question": "What is my statement balance?"}


@pytest.fixture
def api():
    agent = Mock()
    agent.invoke.return_value = reply("answer", "Your statement balance is 18,700.", "account_state")
    factory = Mock(return_value=agent)
    with TestClient(create_app(factory)) as client:
        yield client, agent
    factory.assert_called_once()


def test_chat_and_docs(api):
    client, agent = api
    assert client.get("/health").json()["status"] == "alive"
    assert client.get("/ready").status_code == 200
    assert URL in client.get("/openapi.json").json()["paths"]
    assert "Swagger UI" in client.get("/docs").text
    result = client.post(URL, json=BODY)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert result.json()["claims"][0]["sources"] == ["account_state"]
    agent.invoke.assert_called_once_with({**BODY, "create_request": False})
    client.post(URL, json={**BODY, "create_request": True})
    assert agent.invoke.call_args.args[0]["create_request"] is True


@pytest.mark.parametrize("change", [
    {"customer_id": "invalid"}, {"question": "   "}, {"question": "x"*1501},
    {"create_request": "true"}, {"create_request": 1}, {"account": {"name": "secret"}},
])
def test_reject_invalid(api, change):
    client, agent = api
    result = client.post(URL, json={**BODY, **change})
    assert result.status_code == 422
    assert "secret" not in result.text and "CUST-2000" not in result.text
    agent.invoke.assert_not_called()


def test_demo_trace(api):
    client, agent = api
    assert "x-agent-trace" not in client.post(URL, json=BODY).headers
    for failure in (None, RuntimeError("private")):
        agent.invoke.side_effect = failure
        result = client.post(URL, json=BODY, headers={"X-Include-Trace": "1"})
        raw = result.headers["x-agent-trace"]
        trace = json.loads(raw)
        assert trace["trace_id"] == result.headers["x-trace-id"]
        assert trace["latency_ms"] >= 0 and trace["http_status"] == result.status_code
        assert "private" not in raw and BODY["customer_id"] not in raw
        if failure:
            assert trace["error"] == "RuntimeError"
        else:
            assert trace["status"] == "answer"


def test_startup_failure():
    with TestClient(create_app(Mock(side_effect=ValueError("private")))) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        assert client.post(URL, json=BODY).status_code == 503


def test_failure_is_sanitized(api):
    client, agent = api
    agent.invoke.side_effect = RuntimeError("secret")
    result = client.post(URL, json=BODY)
    assert result.status_code == 500 and "secret" not in result.text
    agent.invoke.assert_called_once()


def test_openrouter_integration(monkeypatch):
    from types import SimpleNamespace
    from app import main
    from app.services import llm_service

    for name, value in {"OPENROUTER_API_KEY": "test", "LLM_ENABLED": "true",
                        "PRIMARY_MODEL": "first", "FALLBACK_MODEL": "second"}.items():
        monkeypatch.setenv(name, value)
    sdk = Mock()
    monkeypatch.setattr(llm_service, "OpenAI", Mock(return_value=sdk))
    def completion(content):
        choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=content))
        return SimpleNamespace(model="test", choices=[choice], usage=None)
    generate = sdk.chat.completions.create
    generate.side_effect = [completion("invalid"), completion('{"topic":"markup"}')]
    engine = Mock()
    def fake_index(chunks):
        engine.search.return_value = [Mock(chunk=c) for c in chunks]
        engine.dependencies.return_value = []
        return engine
    monkeypatch.setattr(main, "HybridRetriever", fake_index)
    question = "What surcharge applies when I pay in a different currency?"
    with TestClient(main.create_app()) as client:
        def ask(text):
            return client.post(URL, json={**BODY, "question": text}).json()
        assert ask("What is the foreign currency markup?")["status"] == "answer"
        assert ask("My PIN is 1234")["status"] == "refuse"
        generate.assert_not_called()
        assert "3.5%" in ask(question)["message"]
    assert [call.kwargs["model"] for call in generate.call_args_list] == ["first", "second"]
    for call in generate.call_args_list:
        messages = call.kwargs["messages"]
        assert messages[1] == {"role": "user", "content": question}
        assert BODY["customer_id"] not in str(messages)
        assert "POL-FEE-007" not in str(messages)


def test_local_mode(monkeypatch):
    from app.main import load_classifier
    monkeypatch.setenv("LLM_ENABLED", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    assert load_classifier() is None
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert load_classifier() is None
