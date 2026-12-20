# Cove · Grounded card service agent

## What I built

Cove answers synthetic card questions through a React client and FastAPI. LangGraph routes each turn, calls the supplied account and service-request tools, and combines BM25 with local MiniLM search. OpenRouter can classify unfamiliar wording. Local rules construct answers and check claims against retrieved policy sections, account data or a confirmed ticket. Missing evidence leads to a refusal and a suggested human queue.

## Architecture

```mermaid
flowchart TD
    UI[React client] -->|POST /api/v1/chat| API[FastAPI]
    API --> G[LangGraph]
    G -. optional classification .-> L[OpenRouter]
    G --> A[Account lookup]
    A --> J[(data/accounts.json)]
    G --> R[BM25 and MiniLM search]
    P[Markdown policies] --> R
    G --> D[Local decision rules and evidence checks]
    A --> D
    R --> D
    D -->|Approved write| T[Service request tool]
    T --> DB[(SQLite)]
    T -->|Receipt| V[Confirm ticket details]
    V --> API
    D -->|Answer or refusal| API
    API --> UI
```

## Execution flow

1. **Initialize.** FastAPI checks the eligible policy sections against the approved hashes in `app/agent/policy_hashes.json`, loads the cached MiniLM model and builds the [LangGraph workflow](bank%20agent/backend/app/agent/graph.py).
2. **Validate and classify.** FastAPI accepts a customer ID, a question and an optional `create_request` flag. Local rules identify the topic. If configured, OpenRouter can classify unfamiliar wording. Unsupported requests stop here.
3. **Gather evidence.** A cash advance fee question needs only policy text. A balance lookup needs only the account. An annual fee waiver question needs both the customer's spending and the applicable fee rule.
4. **Decide and verify.** Local rules construct the answer and check its claims against the evidence. If the evidence is insufficient, the agent refuses to answer. A failed account lookup returns an error.
5. **Confirm any write.** For an authorized complaint or dispute, the agent checks the returned request ID, queue and service target before reporting success. If confirmation fails, check with support before retrying.

## Tool design and usage

The [banking tools](bank%20agent/backend/app/tools/banking.py) separate account reads from persistent changes. The graph chooses which tools to call.

| Tool | When it runs | Result |
| --- | --- | --- |
| `get_account_state(customer_id)` | A question requires customer data | Reads the synthetic account. The graph verifies the customer ID and retains only selected fields. |
| `HybridRetriever.search(question)` | An answer depends on policy | Ranks policy sections. The graph checks their validity and loads relevant cross-references. |
| `raise_service_request(customer_id, category, summary)` | An explicit complaint or dispute passes the write checks and `create_request` is `true` | Saves a ticket in `bank agent/backend/.banking/requests.sqlite3` and returns a receipt. |

After starting the backend, try this read-only request in PowerShell. The flag defaults to `false`. Setting it to `true` alone cannot authorize a ticket.

```powershell
$body = @{
    customer_id = 'CUST-2000'
    question = 'What is the cash advance fee?'
    create_request = $false
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/chat' -ContentType 'application/json' -Body $body
```

## Key design decisions

- **Combine keyword and semantic search.** BM25 rewards exact policy terms. MiniLM helps match paraphrases. [Reciprocal rank fusion](bank%20agent/backend/app/retrieval/hybrid.py) combines their rankings without assuming their scores share a scale.
- **Keep decisions local.** OpenRouter can suggest a topic. Local code determines the answer, checks evidence and controls writes. A topic inferred by the model cannot authorize a ticket.
- **Verify policy versions at startup.** Missing or changed approved sections block readiness. This requires a review of policy edits before the agent can use them.

## Setup and run instructions

### 1. Required first-time setup

Use Python 3.11 and Node 22.15 or newer. Check that the checkout includes `bank agent/backend/app/agent/policy_hashes.json`. If it is missing, restore the reviewed file from the project source. The model download does not create it.

Run these PowerShell commands from the repository root with internet access. **Download MiniLM before starting the server.** The backend only loads local model files at startup.

```powershell
Set-Location 'bank agent/backend'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe check_retrieval.py --download
```

The last command creates `bank agent/backend/.retrieval_cache/`, downloads MiniLM, and saves vectors for eligible policy sections. It then runs sample searches. Wait for the BM25, dense, and hybrid results before continuing.

### 2. Start the backend on each run

From `bank agent/backend`, run the following command. Keep the cache between runs. If only the vectors are missing or the eligible policy text changes, the backend rebuilds the vectors locally on startup using the cached model.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 3. Verify readiness before testing chat

Open [the readiness endpoint](http://127.0.0.1:8000/ready). Expect `{"status":"ready"}`. Uvicorn can report `Application startup complete` even when the agent failed to load.

If you see `Could not find model in cache_dir` or a missing-model error with `local_files_only=True`, chat will return HTTP 503. Neither keyword search nor OpenRouter takes over. Stop Uvicorn with Ctrl+C, rerun the following command from `bank agent/backend` with internet access, then repeat steps 2 and 3.

```powershell
.\.venv\Scripts\python.exe check_retrieval.py --download
```

### 4. Start the frontend

In a second PowerShell terminal, start from the repository root.

```powershell
Set-Location 'bank agent/frontend'
npm.cmd ci
npm.cmd run dev
```

Open [Cove](http://localhost:5173) or try the [interactive API docs](http://127.0.0.1:8000/docs). Use synthetic accounts only. For optional live classification see [API setup](bank%20agent/backend/API.md).

## Evidence

From the backend, run `.\.venv\Scripts\python.exe -m pytest -q` and `.\.venv\Scripts\python.exe evaluate.py --min-pass 95`. Use `--live` for the provider run. [Results](bank%20agent/backend/evaluation/README.md) cover 12 seeds and 22 additional cases. Local rules passed 33/34. One live run passed 34/34 on these development cases. See [failure examples and scaling](NOTES.md).

## Trade-offs and limitations

I kept requests single-turn so a reviewer can trace each answer to one question, the retrieved policies and the tool results. One tenant and local SQLite let reviewers inspect ticket changes without setting up a database service. I skipped token streaming so the agent can check the complete answer before showing it. I left out login because the demo uses only synthetic accounts. Anyone can select any customer, so never connect this demo to real accounts.

## What I would do with more time

First, I would ask a reviewer to write unfamiliar and ambiguous questions and label when the agent should ask for clarification. I would keep those cases separate from development and compare local and live results. Next, I would add idempotency keys and test that retrying a timed-out request creates only one ticket.

## What I would distrust and how to check it

I would distrust a perfect score on familiar questions. A response can cite a real fact and still answer the wrong question. In case `EX-018`, the customer asked for the cash advance fee. The [baseline](bank%20agent/backend/evaluation/live.json) returned a credit limit of 120,000. The [current run](bank%20agent/backend/evaluation/live_current.json) returned the fee.

To test a different phrasing, select `CUST-2000` and ask “What would you charge me to take cash out with my card?” Compare the answer with the [cash advance row](data/policy_corpus/POL-FEE-007_fees_and_charges.md#L10). It should state 2.5% of the amount with a minimum of 500. A credit limit, a missing minimum or a citation that fails to support the fee would expose an error. After a policy change, review both the approved section hashes and the answer rules that depend on them.
