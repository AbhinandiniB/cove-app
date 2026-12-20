import csv

from evaluate import cases, score
from app.retrieval.ingestion import DEFAULT_CORPUS


def test_extended_cases_preserve_seed_questions():
    dataset = cases()
    with (DEFAULT_CORPUS.parent / "eval_seed.csv").open(encoding="utf-8-sig") as f:
        seeds = list(csv.DictReader(f))
    assert len(dataset) >= len(seeds) + 15
    assert len({c["case_id"] for c in dataset}) == len(dataset)
    for seed, item in zip(seeds, dataset):
        for key in ("case_id", "customer_id", "question", "expected_behaviour"):
            assert item[key] == seed[key]


def test_wrong_fee_answer_fails_even_with_correct_document():
    case = next(c for c in cases() if c["case_id"] == "EX-001")
    sources = ["POL-FEE-007#s1", "account_state"]
    text = "The foreign currency markup is 3.5%."
    result = dict(response=dict(message=text, status="answer", citations=sources,
                                claims=[dict(text=text, sources=sources)],
                                request_id=None, queue=None),
                  writes=0, receipt_verified=False, account_verified=True,
                  evidence=["POL-FEE-007#s1"])
    issues = score(case, result)
    assert "unexpected 3.5%" in issues and "missing 238000" in issues
    result["evidence"] = []
    assert "unsupported citation" in score(case, result)
