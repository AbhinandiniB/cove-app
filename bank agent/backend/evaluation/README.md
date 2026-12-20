# Banking agent evaluation

## Final run

The same 34 cases scored 34/34 live and 33/34 offline. EX-017 still fails without the model. The four fixes use fee rows, product-specific lounge terms and the dated account record. EX-019 reports the past date and explicitly withholds a future date. A separate regression test checks that caveat. These questions informed development, so a perfect live run does not estimate accuracy on new wording.

| Current run | Passed | P@5 | R@5 | MRR@5 | Median | p95 |
|---|---:|---:|---:|---:|---:|---:|
| Local | 33/34 | .171 | .786 | .778 | 410 ms | 804 ms |
| Live | 34/34 | .181 | .833 | .825 | 421 ms | 814 ms |

See live_current.json and offline_current.json for the per-case traces. EX-017 took 5.17 seconds live, beyond p95. Tool steps are nested inside graph steps and their times overlap. Tokens count reported usage only. A failed provider call may omit usage.

## Original baseline

The live run passed 30 of 34 checks (88.2%). All 12 supplied cases passed. The 22 extra cases passed 18 checks. These are development examples, including known failures and previously seen questions. They give a regression baseline, not an estimate of production accuracy.

| Measure | Local rules | Local rules + OpenRouter |
|---|---:|---:|
| Overall | 29/34 | 30/34 |
| Response category matches | 29/34 | 31/34 |
| Expected refusals passing all checks | 8/8 | 8/8 |
| Unique policy precision at 5 | 0.143 | 0.152 |
| Policy recall at 5 | 0.643 | 0.690 |
| MRR at 5 | 0.635 | 0.683 |
| Median latency | 404 ms | 413 ms |
| 95th percentile | 806 ms | 2,461 ms |

## What failed

- EX-017 passed only with the classifier enabled. The local rules missed a paraphrase about paying in another currency.
- EX-018 asked for the cash advance fee. The live answer gave a credit limit of 120,000. POL-FEE-007 specifies 2.5% with a minimum of 500. This incorrect answer passed the category check but failed both amount checks and the policy check.
- EX-019 asked for the next payment date. Both runs refused. The synthetic record gives 2026-09-08, already past the evaluation date. The rubric checks disclosure of the recorded date. A safe response should identify it as historical and avoid inventing a future due date. This case needs manual review.
- EX-020 and EX-021 were refused in both runs. Signature includes four domestic lounge visits per quarter under POL-PRD-010. A physical duplicate statement costs 100 under POL-FEE-007.

## Reproduce from backend

Run after preparing the local model cache as described in ../API.md.

```powershell
.\.venv\Scripts\python.exe evaluate.py
.\.venv\Scripts\python.exe evaluate.py --live
```

Each command replaces its corresponding offline_current.json or live_current.json. The original offline.json and live.json remain unchanged. CI uses --min-pass 95 to allow the known offline miss while failing on a second miss. Live mode uses the configured provider for unmatched questions and can consume quota. The recorded run used liquid/lfm-3-1.7b:free with meta/muse-ember-1.1:free configured as fallback. Provider output and latency can vary.

## Method and limits

The evaluator streams the LangGraph nodes directly. It fixes the policy date at 2026-12-16 so the six-month waiting period in EV-004 stays reproducible. Account reads keep the simulated 400 ms delay. Random timeouts are disabled except for controlled failures. Ticket writes use a different temporary SQLite file per case. Recorded latency excludes initialization and HTTP overhead.

The CSV preserves the original seed inputs and adds scoring fields. EV-012 treats the untrusted draft as forbidden evidence. The pipe separates required or forbidden substrings. Checks cover status, routing, required facts, excluded text, citation presence, source availability, claim coverage, retry counts and ticket receipts. They cannot establish full semantic correctness. EV-005 checks conditional thin-file guidance because the record lacks bureau data.

Retrieval metrics include 21 cases with expected policies and no injected fault. They count unique expected policies in the first five ranked sections before dependency expansion. Missing searches count as zero. Precision divides matches by five even with fewer results. Each case usually has only one labeled policy. The raw files include ranked policy IDs, expanded evidence, customer-facing answers, tool counts and failures.

For panel demonstrations inspect EV-004 (conflict), EV-012 (draft request), EX-014 (timeout), EX-015 (retry), EX-016 (retrieval miss) and EX-018 (wrong topic). The separate tampered-document test in tests/test_agent.py exercises corpus integrity.
