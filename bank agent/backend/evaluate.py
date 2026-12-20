"""Evaluate the actual graph with controlled tool failures and isolated writes."""
import argparse
import csv
import json
import math
import re
import sqlite3
import time
from contextlib import closing
from datetime import date
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.agent.graph import build_agent
from app.agent.guardrails import trusted
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus
from app.tools import banking
from app.tracing import trace_request

ROOT = Path(__file__).resolve().parent / "evaluation"
AS_OF = date(2026, 12, 16)


def cases():
    with (ROOT / "eval_extended.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def terms(value):
    return [x for x in value.lower().split("|") if x]


def contains(text, term):
    if term[0].isdigit():
        return re.search(r"(?<!\d)" + re.escape(term) + r"(?!\d)", text) is not None
    return term in text


def score(case, result):
    response = result["response"]
    message = response["message"].replace(",", "").lower()
    issues = []
    if response["status"] != case["expected_behaviour"]:
        issues.append("status")
    if (response["queue"] or "") != case["queue"]:
        issues.append("queue")
    for term in terms(case["required"]):
        if not contains(message, term):
            issues.append("missing " + term)
    for term in terms(case["forbidden"]):
        if contains(message, term):
            issues.append("unexpected " + term)
    ticket = case["expected_behaviour"] == "raise_request"
    if result["writes"] != int(ticket) or bool(response["request_id"]) != ticket:
        issues.append("write count")
    if ticket and not result["receipt_verified"]:
        issues.append("receipt")
    if case["fault"] in {"timeout", "retry"} and result["reads"] != 2:
        issues.append("retry count")
    if case["fault"] == "miss" and "retrieve" not in result["nodes"]:
        issues.append("miss not exercised")

    expected = set(filter(None, case["grounding_docs"].split(",")))
    cited = set(response["citations"])
    available = set(result["evidence"])
    if result["account_verified"]:
        available.add("account_state")
    if result["receipt_verified"]:
        available.add("service_request")
    claims = response["claims"]
    used = {s for claim in claims for s in claim["sources"]}
    if not expected <= {s.split("#")[0] for s in cited}:
        issues.append("missing policy")
    if used != cited or not cited <= available or any(not c["sources"] for c in claims):
        issues.append("unsupported citation")
    if claims or case["expected_behaviour"] in {"answer", "decline_with_reason", "raise_request"}:
        if not claims or " ".join(" ".join(c["text"] for c in claims).split()) != " ".join(response["message"].split()):
            issues.append("claim coverage")
    if case["case_id"] in ACCOUNT_CASES and "account_state" not in cited:
        issues.append("missing account")
    return issues


ACCOUNT_CASES = set("EV-001 EV-002 EV-003 EV-004 EV-005 EV-006 EV-008 EX-001 EX-002 EX-003 "
                    "EX-004 EX-005 EX-006 EX-007 EX-015 EX-019 EX-020".split())


def run_case(graph, engine, case, db):
    inputs = dict(customer_id=case["customer_id"], question=case["question"],
                  create_request=case["write"] == "yes")
    state, nodes, ranked = {}, [], []
    search = engine.search

    def record_search(query):
        hits = [] if case["fault"] == "miss" else search(query)
        ranked.extend(h.chunk.metadata.policy_id for h in hits)
        return hits

    draws = {"timeout": [0, 0], "retry": [0, 1]}.get(case["fault"], [1])
    with patch.object(banking, "DATABASE", db), patch.object(banking, "random") as rng, \
            patch.object(engine, "search", side_effect=record_search), \
            patch.object(banking, "get_account_state", wraps=banking.get_account_state) as reads, \
            patch.object(banking, "raise_service_request", wraps=banking.raise_service_request) as writes:
        rng.randrange.side_effect = draws
        start = time.perf_counter()
        for update in graph.stream(inputs, stream_mode="updates"):
            for node, values in update.items():
                nodes.append(node)
                state.update(values)
        elapsed = round((time.perf_counter()-start)*1000, 1)
    response = state["response"].model_dump(mode="json")
    verified = False
    if db.exists():
        with closing(sqlite3.connect(db)) as conn:
            rows = conn.execute("SELECT request_id, customer_id, queue FROM requests").fetchall()
            verified = rows == [(response["request_id"], inputs["customer_id"], response["queue"])]
    result = dict(case_id=case["case_id"], expected=case["expected_behaviour"],
                  response=response, nodes=nodes, latency_ms=elapsed, ranked=ranked,
                  evidence=[key for key, chunk in state.get("evidence", {}).items()
                            if trusted(chunk, AS_OF)],
                  reads=reads.call_count, writes=writes.call_count, receipt_verified=verified,
                  account_verified=state.get("account", {}).get("customer_id") == inputs["customer_id"])
    result["issues"] = score(case, result)
    return result


def summarize(dataset, results):
    metrics = []
    for case, result in zip(dataset, results):
        if not case["grounding_docs"] or case["fault"]:
            continue
        docs = set(case["grounding_docs"].split(","))
        ranks = result["ranked"][:5]
        found = len(docs.intersection(ranks))
        rr = next((1/i for i, doc in enumerate(ranks, 1) if doc in docs), 0)
        metrics.append((found/5, found/len(docs), rr))
    latencies = sorted(r["latency_ms"] for r in results)
    passed = sum(not r["issues"] for r in results)
    refusals = [r for r in results if r["expected"] == "refuse"]
    return dict(total=len(results), passed=passed, pass_percent=round(100*passed/len(results), 1),
                status_matches=sum(r["response"]["status"] == r["expected"] for r in results),
                refusals_passed=sum(not r["issues"] for r in refusals), refusals=len(refusals),
                retrieval_cases=len(metrics), **dict(zip(["precision@5", "recall@5", "mrr@5"],
                    [round(mean(col), 3) for col in zip(*metrics)])),
                median_ms=median(latencies), p95_ms=latencies[math.ceil(.95*len(results))-1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Enable OpenRouter for unmatched questions")
    parser.add_argument("--min-pass", type=float, default=0, help="Minimum overall percentage")
    args = parser.parse_args()
    llm = None
    if args.live:
        from app.main import load_classifier
        llm = load_classifier()
        if llm is None:
            parser.error("Live evaluation requires an enabled classifier and key")
    engine = HybridRetriever(ingest_corpus(DEFAULT_CORPUS))
    graph = build_agent(engine, llm=llm, clock=lambda: AS_OF)
    dataset = cases()
    with TemporaryDirectory() as tmp:
        results = []
        for i, case in enumerate(dataset):
            with trace_request(emit=False) as trace:
                result = run_case(graph, engine, case, Path(tmp)/f"{i}.db")
                trace["status"] = result["response"]["status"]
            result["trace"] = trace
            results.append(result)
    summary = summarize(dataset, results)
    mode = "live" if args.live else "offline"
    report = dict(mode=mode, as_of=str(AS_OF), summary=summary, results=results)
    (ROOT / f"{mode}_current.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(summary)
    for r in results:
        if r["issues"]:
            print(r["case_id"], r["issues"])
    if 100 * summary["passed"] / len(results) < args.min_pass:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
