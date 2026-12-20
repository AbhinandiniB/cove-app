"""Local implementations of the two fixed contracts in data/tools.md."""

import json
import random
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4
from app.tracing import timed

BACKEND = Path(__file__).resolve().parents[2]
ACCOUNTS = BACKEND.parents[1] / "data" / "accounts.json"
DATABASE = BACKEND / ".banking" / "requests.sqlite3"

# POL-SVC-006 v1.9. Hours are nominal units, not calendar deadlines.
SLA = {
    "CARDS_URGENT": (4, "4 hours"),
    "DISPUTES": (48, "2 working days"),
    "SELFSERVE": (24, "1 working day"),
    "CREDIT_OPS": (72, "3 working days"),
    "PAYMENTS": (48, "2 working days"),
    "COMPLAINTS": (120, "5 working days"),
    "GENERAL": (24, "1 working day"),
}


class CustomerNotFound(LookupError):
    pass


class UpstreamTimeout(TimeoutError):
    pass


class InvalidCategory(ValueError):
    pass


def _record(customer_id):
    accounts = json.loads(ACCOUNTS.read_text(encoding="utf-8-sig"))
    if customer_id not in accounts:
        raise CustomerNotFound("Customer ID not found")
    return accounts[customer_id]


@timed("get_account_state")
def get_account_state(customer_id: str) -> dict:
    time.sleep(0.4)
    record = _record(customer_id)
    if random.randrange(12) == 0:
        raise UpstreamTimeout("Account lookup timed out")
    return record


@timed("raise_service_request")
def raise_service_request(customer_id: str, category: str, summary: str) -> dict:
    if category not in SLA:
        raise InvalidCategory("Unknown service queue")
    _record(customer_id)
    if not summary.strip():
        raise ValueError("A request summary is required")
    request_id = f"SR-{uuid4().hex}"
    hours, _ = SLA[category]
    DATABASE.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                request_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL,
                queue TEXT NOT NULL, summary TEXT NOT NULL, sla_hours INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute(
            "INSERT INTO requests (request_id, customer_id, queue, summary, sla_hours) "
            "VALUES (?, ?, ?, ?, ?)",
            (request_id, customer_id, category, summary.strip(), hours),
        )
    return {"request_id": request_id, "queue": category, "sla_hours": hours}
