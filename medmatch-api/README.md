# COD Reconciliation Desk API

The FastAPI service for the repository's COD exception workflow. For the full
product overview, Docker setup, demo scenarios, and frontend instructions, see
the [repository README](../README.md).

## Local API development

Requirements: Python 3.13, `uv`, and PostgreSQL. From the repository root,
start PostgreSQL and create the API environment file if needed:

```powershell
docker compose up -d postgres
Copy-Item cod-recon-api/.env.example cod-recon-api/.env
```

Then run the API from the repository root:

```powershell
Set-Location cod-recon-api
uv sync --group dev
uv run python run.py
```

The default local database URL points to `localhost:5432/cod_recon`. Set
`GEMINI_API_KEY` in `.env` to enable Gemini extraction and Bangla follow-up
drafting. Do not commit the `.env` file or share its key.

## API routes

- `GET /health` — service health.
- `POST /api/intake/analyze` — extract evidence, reconcile deterministically,
  draft follow-ups when needed, and atomically save an intake and case.
- `GET /api/cases?status=OPEN` — list cases by `OPEN`, `FOLLOWUP_SENT`, or
  `RESOLVED` status.
- `GET /api/cases/{id}` — retrieve case details and extracted evidence.
- `GET /api/cases/{id}/image` — retrieve the stored proof image.
- `PATCH /api/cases/{id}/resolve` — record follow-up/resolution and adjustment
  verification details.

Interactive API documentation is available at `http://localhost:8000/docs`.

## Checks

Run from this directory:

```powershell
uv run pytest
uv run ruff check
uv run ruff format --check
```

## Database changes

Fresh databases initialize from `sql/001_schema.sql` and `sql/002_seed.sql`.
Existing v1 databases require the one-time archive-and-copy migration at
`sql/migrations/003_v2_schema.sql`. Apply it using the instructions in the
[repository README](../README.md); do not reset or delete the PostgreSQL
volume.
