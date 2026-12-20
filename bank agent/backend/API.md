# Local banking API

Run from `bank agent/backend` in PowerShell with Python 3.11 and the supplied workspace layout. Keep the assessment's `data` directory alongside `bank agent`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe check_retrieval.py --download
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Only the last command is needed after setup. The model download requires internet access. MiniLM, account lookup and answer generation run locally. When local rules cannot classify a question, the API sends the screened question text to OpenRouter. Use synthetic questions only. The classifier receives no separate account record, policy text or chat history. It cannot authorize a service request.

Copy `.env.example` to `.env` only if you have no existing configuration. Set the key and both model IDs. For local-only operation, set `LLM_ENABLED=false` or omit the key. Restart the backend after changing settings. The CLI seed walkthrough stays offline.

Open [Swagger UI](http://127.0.0.1:8000/docs) or run this in another PowerShell terminal.

```powershell
$body = @{ customer_id = 'CUST-2000'; question = 'Was my annual fee waived?' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/chat -ContentType application/json -Body $body
```

- GET /health checks process liveness. GET /ready returns 503 if graph initialization failed. Check the policy fingerprints and local model cache, then restart.
- POST /api/v1/chat returns HTTP 200 for agent outcomes. Inspect `status` for answers, declines, referrals, refusals, confirmed requests or handled tool errors. Only a confirmed request includes a request ID.
- Invalid input returns 422. An unavailable graph returns 503. Unexpected failures return 500.
- The optional boolean `create_request` defaults to false. Set it only after explicit confirmation. Supported writes persist in `.banking/requests.sqlite3`. There is no deduplication across submissions. Check the database before retrying an uncertain write.

Use synthetic data on localhost only. This demo trusts the supplied customer ID. A deployment needs authentication and server-side authorization for each account and write.

