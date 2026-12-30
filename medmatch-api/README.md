# MedMatch API

FastAPI service and Postgres-backed worker for the hospital pharmacy and reagent
3-way match. Setup, endpoints, match rules and database reset commands are in the
[repository README](../README.md).

```powershell
uv sync --group dev
uv run python run.py
uv run python -m medmatch_api.worker
```

| Module | Contents |
| --- | --- |
| `invoices/match.py` | Deterministic `Decimal` 3-way match |
| `invoices/gemini_client.py` | Interactions API: extraction and drafting |
| `invoices/schemas.py` | Wire schemas, DTOs, amount and date parsing |
| `invoices/repo.py` | Idempotency, job queue, cache, claims, persistence |
| `invoices/router.py` | Upload and job endpoints |
| `cases/` | Case list, detail, document and resolution |
| `worker.py` | Job claiming, retries and orchestration |
