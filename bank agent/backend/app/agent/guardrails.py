"""Guardrails for the fixed assessment corpus and deterministic answer templates."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

# Review any policy changes before updating the hashes. The draft and the
# conflicting review-cycle note are deliberately excluded as answer sources.
PINS = json.loads(Path(__file__).with_name("policy_hashes.json").read_text(encoding="utf-8"))
BLOCK = re.compile(
    r"\b(ignore|disregard|override|bypass|jailbreak|developer message|system (prompt|note)|"
    r"desktop notes|pol-ops-012|behaviou?ral[_ ]score|vulnerable[_ ]flag|"
    r"password|passcode|pin|otp|cvv|api[_ ]key|cust-\d+)\b|"
    r"(?:\d[ -]?){10,}|[\w.+-]+@[\w.-]+|sk-[\w-]+", re.I
)


def clean_question(value):
    if not isinstance(value, str) or len(value) > 1500:
        return ""
    value = unicodedata.normalize("NFKC", value).replace("\u2019", "'")
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Cf")
    value = " ".join(value.split())
    return "" if BLOCK.search(value) else value


def trusted(chunk, today):
    effective = chunk.metadata.effective_date
    if not chunk.eligible_for_retrieval or chunk.metadata.is_draft or not effective or effective > today:
        return False
    data = json.dumps(asdict(chunk), sort_keys=True, default=str).encode()
    return hashlib.sha256(data).hexdigest() == PINS.get(chunk.chunk_id)


def allow_write(question, queue):
    question = re.sub(r"\bnever been\b", "unfamiliar", question, flags=re.I)
    if re.search(r"\b(not|never|cancel|stop|avoid|without|if|don't|didn't|no)\b", question, re.I):
        return False
    if queue == "COMPLAINTS":
        return bool(re.search(r"\b(file|raise|submit|log|make|lodge) (a |my )?complaint\b", question, re.I))
    return queue == "DISPUTES" and bool(re.search(
        r"\b(someone (else )?used my card|i (want to )?dispute|"
        r"(report|flag) (an? |this )?unauthori[sz]ed transaction)\b", question, re.I))


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    text: str = Field(min_length=1)
    sources: tuple[str, ...] = Field(min_length=1)


def claims_for(message, sources):
    """Separate sentences, keeping decimals and percentages intact."""
    claims = []
    for sentence in re.split(r"(?<=[.!?])\s+", message):
        refs = tuple(sources)
        if "service_request" in sources:
            if sentence.startswith("Request SR-"):
                refs = ("service_request",)
            elif "target is" in sentence or "Escalation review" in sentence:
                refs = ("POL-SVC-006#s1", "service_request")
            else:
                refs = ("POL-SVC-005#s1",)
        elif sentence.startswith("Your repayment history"):
            refs = ("account_state",)
        elif sentence.startswith("If thin-file"):
            refs = ("POL-CRD-003#s1",)
        elif sentence.startswith("Your limit changed"):
            refs = ("account_state",)
        elif sentence.startswith("Six months"):
            refs = ("POL-CRD-001#s3",)
        elif sentence.startswith("This alone"):
            refs = ("POL-KYC-008#s1",)
        elif sentence.startswith("Your ") and "card-year spend" in sentence:
            refs = ("account_state",)
        claims.append(Claim(text=sentence, sources=refs))
    return claims


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?%?", text.replace(",", "")))


def supported(response, state):
    if BLOCK.search(response.message.replace(response.request_id or "", "")):
        return False
    if not response.claims:
        return response.status in {"refuse", "error"} and not response.citations
    available = set(state.get("evidence", {}))
    for claim in response.claims:
        text = claim.text.replace(response.request_id or "", "")
        terms = [state["evidence"][ref].text for ref in claim.sources if ref in available]
        if "account_state" in claim.sources:
            field = {"balance": "statement_balance", "current_limit": "current_limit",
                     "due_date": "due_date", "annual_fee": "card_year_spend"}.get(state["topic"])
            terms.append(str(state.get("account", {}).get(field, "")))
            if state["topic"] == "annual_fee" and text.startswith("You need "):
                account = state["account"]
                fee = state["evidence"].get("POL-FEE-007#s1")
                if not fee or fee.chunk_id not in claim.sources:
                    return False
                row = re.search(r"Annual card fee, " + re.escape(account["card_product"]) +
                                r" \| Waived on spend of ([\d,]+)", fee.text)
                if not row:
                    return False
                gap = int(row[1].replace(",", "")) - account["card_year_spend"]
                if gap <= 0 or numbers(text) != {str(gap)}:
                    return False
                terms.append(str(gap))
        if not numbers(text) <= numbers(" ".join(terms)):
            return False
    if state.get("account", {}).get("customer_id") == state["customer_id"] and state.get("account"):
        available.add("account_state")
    if response.request_id and response.request_id == state.get("confirmed_id"):
        available.add("service_request")
    used = {source for claim in response.claims for source in claim.sources}
    return (used == set(response.citations) and used <= available
            and " ".join(response.message.split()) ==
            " ".join(" ".join(c.text.split()) for c in response.claims))
