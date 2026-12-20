from datetime import date
from unittest.mock import Mock

from fastapi.testclient import TestClient
from app.agent.graph import build_agent
from app.main import create_app
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus
from app.tools import banking
from app.tracing import trace_request


def test_product_isolation_and_stale_date(monkeypatch):
    engine = Mock()
    engine.search.return_value = [Mock(chunk=c) for c in ingest_corpus(DEFAULT_CORPUS)]
    engine.dependencies.return_value = []
    monkeypatch.setattr(banking, "get_account_state", banking._record)
    graph = build_agent(engine, clock=lambda: date(2026, 12, 16))

    def ask(question, customer="CUST-2000"):
        return graph.invoke(dict(customer_id=customer, question=question, create_request=False))["response"]

    assert "4 domestic" in ask("Domestic lounge access?").message
    assert ask("Domestic lounge access?", "CUST-2004").status == "refuse"
    assert "can't verify the next" in ask("When is my payment due?").message
    assert "2.5%" in ask("Cash advance charge?").message
    assert "100 for physical" in ask("Cost of a duplicate statement?").message


def test_trace_timeout(monkeypatch):
    monkeypatch.setattr(banking, "time", Mock())
    monkeypatch.setattr(banking, "random", Mock())
    banking.random.randrange.return_value = 0
    with trace_request(emit=False) as trace:
        result = build_agent(Mock()).invoke(dict(customer_id="CUST-2000",
                                                 question="Statement balance", create_request=False))
    assert result["response"].status == "error"
    assert [s.get("error") for s in trace["steps"] if s["name"] == "get_account_state"] == [
        "UpstreamTimeout", "UpstreamTimeout"]
    assert "CUST-" not in str(trace) and "Statement balance" not in str(trace)


def test_trace_ids():
    with TestClient(create_app(lambda: build_agent(Mock()))) as client:
        body = {"customer_id": "CUST-2000", "question": "Travel insurance?"}
        ids = {client.post("/api/v1/chat", json=body).headers["x-trace-id"] for _ in range(2)}
        assert len(ids) == 2
