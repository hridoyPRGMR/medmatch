# MedMatch — Hospital Pharmacy & Reagent 3-Way Match

Checks a supplier invoice (PDF or image) against the **purchase order** and the
**goods received note** before it is paid, and drafts a neutral supplier query
when they disagree. Hospital procurement data only: there is no patient or PHI
field anywhere, and patient information must not be uploaded.

Gemini reads the document and words the drafts. All matching and money math is
plain Python `Decimal` over PostgreSQL `NUMERIC(12,2)`. A person resolves every
exception.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as FastAPI
    participant D as PostgreSQL
    participant S as Private storage
    participant W as Worker
    participant G as Gemini

    C->>A: POST /api/invoices/match (file, Idempotency-Key)
    A->>D: reserve (vendor_scope, key)
    A->>S: save file
    A->>D: invoice + queued job (one transaction)
    A-->>C: 202 invoice_id, job_id
    W->>D: claim job (FOR UPDATE SKIP LOCKED)
    W->>D: look up file_sha256 in invoice_blobs
    opt not cached
        W->>G: Prompt 1: transcribe the invoice
    end
    W->>D: load PO + GRN, claim invoice ref
    W->>W: deterministic 3-way match
    opt not MATCHED
        W->>G: Prompt 2: word the computed variances
    end
    W->>D: invoice, case and job result (one transaction)
    C->>A: GET /api/jobs/{job_id}
```

No database transaction is open during a Gemini call. There is no Redis, Celery
or in-process background task: the `match_jobs` table is the queue.

## Run with Docker

```powershell
Copy-Item medmatch-api/.env.example medmatch-api/.env   # then set GEMINI_API_KEY
docker compose up -d --build
```

Open <http://localhost:3000>; API docs are at <http://localhost:8000/docs>.
The compose database is `medmatch` in its own volume, created and seeded on
first start.

## Run locally

Requirements: Python 3.13, `uv`, PostgreSQL, Node 24.

```powershell
docker compose up -d postgres
Set-Location medmatch-api
Copy-Item .env.example .env        # set GEMINI_API_KEY
uv sync --group dev
uv run python run.py               # API on :8000
uv run python -m medmatch_api.worker   # second terminal
```

```powershell
Set-Location frontend
npm ci
npm run dev
```

If PostgreSQL is also installed natively, it may already own port 5432. Start
compose with another port and match it in `DATABASE_URL`:

```powershell
$env:POSTGRES_PORT = "5434"
docker compose up -d postgres
```

## Database setup and reset

There is no migration from the previous courier schema; use a new database.

- **Docker:** nothing to do. The new `medmatch_postgres_data` volume
  initialises itself, and any old volume is left untouched.
- **Your own PostgreSQL** (from `medmatch-api/`):

  ```powershell
  createdb -U postgres medmatch
  psql -U postgres -d medmatch -f sql/001_schema.sql -f sql/002_seed.sql
  ```

- **Wipe and reseed `medmatch`** (destroys its data):

  ```powershell
  psql -U postgres -d medmatch -f sql/dev/reset.sql
  ```

## API

| Method and path | Purpose |
| --- | --- |
| `POST /api/invoices/match` | Multipart `file`, optional `po_number`, `grn_number`, `vendor_code`; optional `Idempotency-Key` header. Returns `202`. |
| `GET /api/jobs/{job_id}` | Job status, error and match result |
| `POST /api/jobs/{job_id}/retry` | Requeue a `failed` job |
| `GET /api/cases?status=OPEN&limit=100` | `OPEN`, `FOLLOWUP_SENT` or `RESOLVED` |
| `GET /api/cases/{id}` | Variances, findings, drafts, duplicate link |
| `GET /api/cases/{id}/document` | The uploaded invoice |
| `PATCH /api/cases/{id}/resolve` | `{"status": "RESOLVED", "resolution_note": "..."}` |
| `POST /api/try/extract` | Read a file and return its fields (nothing stored) |
| `POST /api/try/scenario` | Build a test PO and GRN from those fields |
| `POST /api/try/match` | Match against the edited test data (nothing stored) |
| `POST /api/try/sample` | Match a file against the loaded orders (nothing stored) |
| `GET /health` | Liveness |

```powershell
curl.exe -X POST http://localhost:8000/api/invoices/match `
  -H "Idempotency-Key: demo-1" `
  -F "file=@frontend/public/sample_invoices/rate_variance.pdf"
```

A retry with the same key and the same request returns the original `202` body.
The same key with a different request, or while the first request is still being
saved, returns `409`.

The API has **no authentication**. Keep it on a trusted network.

## Match rules

All findings are recorded; the case takes the first type in this order.

| Type | Raised when |
| --- | --- |
| `DUPLICATE_INVOICE_REF` | The vendor's normalized invoice ref is already claimed |
| `PO_OR_GRN_NOT_FOUND` | No PO, a different vendor's PO, no GRN, or several GRNs and no `grn_number` |
| `MANUAL_CHECK_NEEDED` | Missing or unreadable total, ref or line value; low confidence; uncertain money fields; unknown line; different vendor name; total off with no line explanation |
| `RATE_VARIANCE` | Invoiced unit rate differs from the PO |
| `SHORT_QUANTITY` | Invoiced more than received, or received less than ordered |
| `MISSING_BONUS_UNITS` | Received or invoiced bonus below the PO bonus |
| `VAT_OR_DISCOUNT_MISMATCH` | VAT or discount percent differs from the PO |
| `SHORT_EXPIRY_BATCH` | Batch expires within `min_expiry_months` of the GRN date |
| `MATCHED` | None of the above |

- Expected total per line is `min(ordered, received) × PO rate`, less discount,
  plus VAT, rounded half up. `INVOICE_TOTAL_TOLERANCE` (default 1.00) absorbs
  supplier rounding.
- Invoice lines are matched to PO lines by SKU, then by exact item name.
- A `MATCHED` case with no review flags is stored as `RESOLVED`; everything else
  opens as `OPEN` and its job ends `needs_review`.

## Duplicates and failures

- Every submission keeps its own audit row, including duplicates.
- An identical file (`file_sha256`, same vendor scope) reuses the cached
  extraction, is still matched, and links to the first invoice.
- An invoice ref is claimed only after its PO and GRN resolve, so an upload with
  a wrong PO number can be corrected and resubmitted.
- Timeouts, `429` and `5xx` back off exponentially. Permanent or exhausted
  extraction errors mark the job `failed`; the file is kept for a retry.
- If drafting fails after its short retries, the case is saved without a draft.

## Sample data

`sql/002_seed.sql` holds fictional vendors with one PO and GRN per scenario.
The matching PDFs are in `frontend/public/sample_invoices/` and on the upload
page; regenerate them with `uv run python scripts/make_sample_invoices.py`.
Each file can be matched once: a second upload is correctly reported as a
duplicate.

## Sample runs

Samples on the upload page run through `/api/try/sample`: matched against the
seeded orders but not saved, so each gives the same result every time. **Save to
case desk** then submits the file for real; submitting one twice is flagged as a
duplicate.

## Test your own invoice

The **Test your own** page (`/try`) lets a reviewer use their own document
without any seeded order. The app reads the invoice, builds a test PO and GRN
with the chosen problem planted in them, lets the reviewer edit the values, and
runs the same matching rules.

This demonstrates the checks; it does not verify the invoice, because the order
is made from the invoice itself. Results are not saved and never reach the case
desk, and "Sent twice" is simulated. The file is still sent to Gemini.

## Hosting

See [docs/deploy-azure.md](docs/deploy-azure.md) to run a demo on Azure for
Students. Endpoints that call Gemini are limited per visitor per hour and for
everyone per day (`RATE_LIMIT_PER_HOUR`, `RATE_LIMIT_PER_DAY`).

## Configuration

See [`medmatch-api/.env.example`](medmatch-api/.env.example). Files are stored
privately on disk by default; set `STORAGE_BACKEND=s3` and the `S3_*` values for
a private S3-compatible bucket.

## Checks

```powershell
Set-Location medmatch-api
uv run pytest -v
uv run ruff check
uv run ruff format --check
```

Database tests are skipped unless `TEST_DATABASE_URL` points at PostgreSQL. They
work inside a temporary schema that they drop afterwards.

```powershell
$env:TEST_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/medmatch"
uv run pytest -v
```
