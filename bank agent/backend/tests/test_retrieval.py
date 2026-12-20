import pytest

from app.retrieval.hybrid import HybridRetriever
from app.retrieval.ingestion import DEFAULT_CORPUS, ingest_corpus


class Encoder:
    def embed(self, texts):
        return [[1, 0] if "Annual" in t or t == "membership" else [0, 1] for t in texts]


@pytest.fixture
def engine():
    return HybridRetriever(ingest_corpus(DEFAULT_CORPUS), encoder=Encoder())


def test_rank_fusion(engine):
    hit = engine.search("Annual fee", k=1)[0]
    assert hit.chunk.metadata.policy_id == "POL-FEE-007"
    assert hit.score == pytest.approx(2 / 61)


def test_sparse_only_support(engine):
    hits = engine.search("fees markup", policy_ids={"POL-FEE-007"})
    assert hits and hits[0].cosine == 0 and hits[0].bm25 >= 2


def test_dense_only_support(engine):
    assert engine.search("membership")[0].chunk.metadata.policy_id == "POL-FEE-007"


def test_filters_and_misses(engine):
    assert not engine.search("   ")
    assert not engine.search("desktop notes", policy_ids={"POL-OPS-012"})
    assert not engine.search("membership", policy_ids={"POL-CRD-001"})
    assert not engine.search("membership", policy_ids=set())


def test_dependency_expansion(engine):
    hits = engine.search("review cycle", policy_ids={"POL-CRD-011"})
    assert hits
    extra = engine.dependencies(hits, ["POL-OPS-012", "POL-KYC-008"])
    assert {c.metadata.policy_id for c in extra} == {"POL-CRD-001", "POL-KYC-008"}
