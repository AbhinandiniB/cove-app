"""Evaluate retrieval only. No account state, generation or tool calls."""
import csv
import sys
from statistics import mean

from app.retrieval.hybrid import CACHE, MODEL, HybridRetriever
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus


def evaluate(engine, cases, mode, k=5):
    metrics = []
    for case in cases:
        hits = engine.search(case["question"], k, mode=mode)
        ids = [h.chunk.metadata.policy_id for h in hits]
        expected = set(filter(None, case["grounding_docs"].split(",")))
        print(case["case_id"], " ".join(h.chunk.chunk_id for h in hits) or "MISS")
        # The draft is a negative example, never a valid source.
        if not expected or expected == {"POL-OPS-012"}:
            continue
        matches = expected.intersection(ids)
        first = next((i for i, pid in enumerate(ids, 1) if pid in expected), None)
        metrics.append((len(matches)/k, len(matches)/len(expected), 1/first if first else 0))
    print(mode, f"n={len(metrics)}", f"unique policy P@{k}, R@{k}, MRR@{k}:",
          *(round(mean(col), 3) for col in zip(*metrics)))


if __name__ == "__main__":
    if "--download" in sys.argv:
        from fastembed import TextEmbedding
        TextEmbedding(model_name=MODEL, cache_dir=str(CACHE), threads=2)
    engine = HybridRetriever(ingest_corpus(DEFAULT_CORPUS))
    with (DEFAULT_CORPUS.parent / "eval_seed.csv").open(encoding="utf-8-sig", newline="") as f:
        cases = list(csv.DictReader(f))
    for mode in ("bm25", "dense", "hybrid"):
        evaluate(engine, cases, mode)
