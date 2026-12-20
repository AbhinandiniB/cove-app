"""Agent-facing operations. Account records stay internal to the service."""

from dataclasses import dataclass, field

from app.tools import banking


@dataclass(frozen=True)
class Lookup:
    account: dict | None = field(repr=False)
    attempts: int
    message: str = ""


def lookup(customer_id: str) -> Lookup:
    for attempt in (1, 2):
        try:
            return Lookup(banking.get_account_state(customer_id), attempt)
        except banking.CustomerNotFound:
            return Lookup(None, attempt, "I couldn't find that account. Please check the customer ID.")
        except banking.UpstreamTimeout:
            continue
    return Lookup(None, 2, "I couldn't verify your account right now. Please try again later.")


def account_evidence(engine, question: str, customer_id: str, *, limit_change: bool):
    """Return the lookup and eligible evidence. Intent comes from the caller."""
    result = lookup(customer_id)
    if result.account is None:
        return result, []

    account = result.account
    hits = engine.search(question)
    required = limit_policies(account) if limit_change else set()
    chunks = [hit.chunk for hit in hits] + engine.dependencies(hits, required)
    return result, chunks


def limit_policies(account):
    required = {"POL-CRD-001", "POL-KYC-008"}
    if account["open_dispute"]:
        required.add("POL-SVC-005")
    if account["vulnerable_flag"]:
        required.add("POL-CON-004")
    if account["months_repayment_history"] < 6:
        required.add("POL-CRD-003")
    return required


def submit_request(customer_id: str, queue: str | None, summary: str) -> tuple[dict, str]:
    """Call only after the agent has established a service request is wanted."""
    receipt = banking.raise_service_request(customer_id, "GENERAL" if queue is None else queue, summary)
    target = banking.SLA[receipt["queue"]][1]
    action = "human review" if receipt["queue"] == "GENERAL" else "service"
    message = f"Request {receipt['request_id']} was logged. The {action} target is {target}."
    if receipt["queue"] == "COMPLAINTS":
        message += " Escalation review is on day 3."
    return receipt, message
