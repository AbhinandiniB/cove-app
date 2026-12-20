import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus
from app.retrieval.hybrid import HybridRetriever
from app.services.banking_service import account_evidence, lookup, submit_request
from app.tools import banking


@pytest.fixture(autouse=True)
def local_tools(monkeypatch, tmp_path):
    monkeypatch.setattr(banking, "DATABASE", tmp_path / "requests.sqlite3")
    monkeypatch.setattr(banking, "time", Mock())
    monkeypatch.setattr(banking, "random", Mock())
    banking.random.randrange.return_value = 1


def test_retry():
    banking.random.randrange.side_effect = [0, 1]
    result = lookup("CUST-2000")
    assert result.attempts == 2 and result.account["customer_id"] == "CUST-2000"
    banking.random.randrange.assert_called_with(12)
    banking.time.sleep.assert_called_with(0.4)


def test_unavailable():
    banking.random.randrange.return_value = 0
    engine = Mock()
    result, evidence = account_evidence(engine, "limit", "CUST-2000", limit_change=True)
    assert result.account is None and result.attempts == 2
    assert "try again" in result.message and not evidence
    engine.search.assert_not_called()
    assert not banking.DATABASE.exists()


def test_unknown():
    with pytest.raises(banking.CustomerNotFound):
        banking.get_account_state("missing")
    assert lookup("missing").attempts == 1
    with pytest.raises(banking.CustomerNotFound):
        banking.raise_service_request("missing", "GENERAL", "Help")
    with pytest.raises(banking.InvalidCategory):
        banking.raise_service_request("CUST-2000", "OTHER", "Help")
    assert not banking.DATABASE.exists()


@pytest.mark.parametrize("queue,hours", [
    ("CARDS_URGENT", 4), ("DISPUTES", 48), ("SELFSERVE", 24),
    ("CREDIT_OPS", 72), ("PAYMENTS", 48), ("COMPLAINTS", 120), (None, 24),
])
def test_routing(queue, hours):
    receipt, message = submit_request("CUST-2002", queue, "Customer's request")
    assert receipt["request_id"].startswith("SR-")
    assert receipt["queue"] == (queue or "GENERAL")
    assert receipt["sla_hours"] == hours
    if hours >= 24:
        assert "working day" in message
    with closing(sqlite3.connect(banking.DATABASE)) as db:
        assert db.execute("SELECT request_id, summary FROM requests").fetchall() == [
            (receipt["request_id"], "Customer's request")
        ]


@pytest.mark.parametrize("customer,expected", [
    ("CUST-2003", "POL-SVC-005"), ("CUST-2006", "POL-CON-004"),
    ("CUST-2005", "POL-CRD-003"), ("CUST-2008", "POL-KYC-008"),
])
def test_limit_context(customer, expected):
    encoder = Mock()
    encoder.embed.side_effect = lambda texts: [[1, 0] for _ in texts]
    engine = HybridRetriever(ingest_corpus(DEFAULT_CORPUS), encoder=encoder)
    engine.search = Mock(return_value=[])
    _, chunks = account_evidence(engine, "Higher limit", customer, limit_change=True)
    assert {expected, "POL-CRD-001"} <= {c.metadata.policy_id for c in chunks}
    assert all(c.eligible_for_retrieval for c in chunks)
