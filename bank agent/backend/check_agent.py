"""Offline seed walkthrough. All requests are temporary."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.agent.graph import build_agent
from app.retrieval.hybrid import HybridRetriever
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus
from app.tools import banking


if __name__ == "__main__":
    graph = build_agent(HybridRetriever(ingest_corpus(DEFAULT_CORPUS)))
    with TemporaryDirectory() as tmp, patch.object(banking, "DATABASE", Path(tmp) / "demo.db"):
        with (DEFAULT_CORPUS.parent / "eval_seed.csv").open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                result = graph.invoke({"customer_id": row["customer_id"], "question": row["question"],
                                       "create_request": True})["response"]
                print(row["case_id"], row["expected_behaviour"], result.model_dump_json())
