"""Offline demonstration with a temporary service request database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.retrieval.hybrid import HybridRetriever
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus
from app.services.banking_service import account_evidence, submit_request
from app.tools import banking


if __name__ == "__main__":
    engine = HybridRetriever(ingest_corpus(DEFAULT_CORPUS))
    result, evidence = account_evidence(
        engine, "Can I increase my limit?", "CUST-2003", limit_change=True
    )
    print("Lookup attempts:", result.attempts)
    if result.account is None:
        print(result.message)
    else:
        print("Policies:", sorted({c.metadata.policy_id for c in evidence}))
    # Separate synthetic dispute, independent of the limit inquiry.
    with TemporaryDirectory() as tmp, patch.object(banking, "DATABASE", Path(tmp) / "demo.db"):
        receipt, message = submit_request("CUST-2002", "DISPUTES", "Unrecognized shop transaction")
        print(receipt["queue"], message)
