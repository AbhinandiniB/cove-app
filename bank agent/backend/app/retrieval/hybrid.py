"""Local policy search. Scores measure relevance, not permission to answer."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from app.schemas.document import PolicyChunk

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CACHE = Path(__file__).resolve().parents[2] / ".retrieval_cache"
STOP = set("a an and are at can do for i if in is it me my of on please the to was what why you".split())


def tokenize(text):
    return [w for w in re.findall(r"pol-[a-z]+-\d+|\w+(?:\.\d+)?", text.lower()) if w not in STOP]


def normalize(rows):
    matrix = np.asarray(list(rows), dtype=np.float32)
    if matrix.ndim != 2 or not np.isfinite(matrix).all():
        raise ValueError("Invalid embeddings")
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("Empty embedding")
    return matrix / norms


@dataclass(frozen=True)
class Hit:
    chunk: PolicyChunk
    score: float
    bm25: float
    cosine: float


class HybridRetriever:
    def __init__(self, chunks, *, encoder=None):
        self.chunks = [c for c in chunks if c.eligible_for_retrieval and not c.metadata.is_draft]
        if not self.chunks:
            raise ValueError("No eligible policies")
        texts = [c.searchable_text for c in self.chunks]
        self.sparse = BM25Okapi([tokenize(t) for t in texts])
        if encoder is not None:
            self.encoder = encoder
            self.vectors = normalize(encoder.embed(texts))
            return

        from fastembed import TextEmbedding

        CACHE.mkdir(exist_ok=True)
        self.encoder = TextEmbedding(model_name=MODEL, cache_dir=str(CACHE), threads=2,
                                     local_files_only=True)
        digest = hashlib.sha256(json.dumps([MODEL, texts]).encode()).hexdigest()
        path = CACHE / f"{digest}.npy"
        if path.exists():
            self.vectors = np.load(path, allow_pickle=False)
        else:
            self.vectors = normalize(self.encoder.embed(texts))
            np.save(path, self.vectors)

    def search(self, query: str, k=5, *, mode="hybrid", min_cosine=0.30, min_bm25=2.0,
               policy_ids=None) -> list[Hit]:
        """Rank eligible sections within an optional policy allowlist."""
        if mode not in {"bm25", "dense", "hybrid"} or k < 1:
            raise ValueError("Invalid retrieval mode or k")
        # Expand everyday descriptions of unauthorized use into policy vocabulary.
        if re.search(r"someone (?:else )?used my card|unauthori[sz]ed|unrecogni[sz]ed transaction", query, re.I):
            query += " fraud transaction dispute handling service request routing"
        tokens = tokenize(query)
        if not tokens:
            return []
        indices = [i for i, c in enumerate(self.chunks)
                   if policy_ids is None or c.metadata.policy_id in policy_ids]
        bm = self.sparse.get_scores(tokens)
        cos = np.zeros(len(self.chunks))
        if mode != "bm25":
            cos = self.vectors @ normalize(self.encoder.embed([query]))[0]
        sparse = sorted((i for i in indices if bm[i] > 0), key=lambda i: -bm[i])
        dense = sorted((i for i in indices if cos[i] >= min_cosine), key=lambda i: -cos[i])
        if mode == "hybrid":
            # Either signal can qualify a section. Fuse ranks, not raw scores.
            scores = {i: 0.0 for i in dense}
            scores.update({i: 0.0 for i in sparse if bm[i] >= min_bm25})
            for ranking in (sparse, dense):
                for rank, i in enumerate(ranking, 1):
                    if i in scores:
                        scores[i] += 1 / (60 + rank)
        elif mode == "dense":
            scores = {i: float(cos[i]) for i in dense}
        else:
            scores = {i: float(bm[i]) for i in sparse}
        # Prefer explicit lexical evidence when reciprocal ranks tie.
        best = sorted(scores, key=lambda i: (scores[i], bm[i]), reverse=True)[:k]
        return [Hit(self.chunks[i], scores[i], float(bm[i]), float(cos[i])) for i in best]

    def dependencies(self, hits, extra_policy_ids=()):
        """Keep referenced and account-specific policies separate from ranked hits."""
        ids = set(extra_policy_ids)
        for hit in hits:
            ids.update(re.findall(r"POL-[A-Z]+-\d+", hit.chunk.text))
        present = {hit.chunk.chunk_id for hit in hits}
        return [c for c in self.chunks if c.metadata.policy_id in ids and c.chunk_id not in present]
