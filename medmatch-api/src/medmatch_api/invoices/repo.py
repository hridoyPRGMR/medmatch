"""All SQL for invoice intake, the job queue and match persistence."""

from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from medmatch_api.invoices.match import Procurement, PurchaseOrderLine, ReceivedLine
from medmatch_api.invoices.schemas import normalize_code

LEASE = "INTERVAL '10 minutes'"


class JobLeaseLostError(RuntimeError):
    """Another worker reclaimed the job; this attempt must not write."""


async def _fetch_all(
    pool: AsyncConnectionPool, query: str, params: tuple = ()
) -> list[dict[str, Any]]:
    async with (
        pool.connection() as connection,
        connection.cursor(row_factory=dict_row) as cursor,
    ):
        await cursor.execute(query, params)
        return await cursor.fetchall()


async def _fetch_one(
    pool: AsyncConnectionPool, query: str, params: tuple = ()
) -> dict[str, Any] | None:
    rows = await _fetch_all(pool, query, params)
    return rows[0] if rows else None


# --- Idempotency and intake ---


async def reserve_idempotency(
    pool: AsyncConnectionPool, vendor_scope: str, key: str, request_sha256: str
) -> dict[str, Any]:
    """Atomically reserve (vendor_scope, key). Returns the row plus `is_new`."""
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor(row_factory=dict_row) as cursor,
    ):
        # A reservation abandoned by a crashed request can be taken over.
        await cursor.execute(
            f"""
            INSERT INTO invoice_idempotency AS held
                (vendor_scope, idempotency_key, request_sha256)
            VALUES (%s, %s, %s)
            ON CONFLICT (vendor_scope, idempotency_key) DO UPDATE
            SET created_at = NOW()
            WHERE held.status = 'in_progress'
              AND held.request_sha256 = EXCLUDED.request_sha256
              AND held.created_at < NOW() - {LEASE}
            """,
            (vendor_scope, key, request_sha256),
        )
        is_new = cursor.rowcount == 1
        await cursor.execute(
            """
            SELECT request_sha256, status, response_json
            FROM invoice_idempotency
            WHERE vendor_scope = %s AND idempotency_key = %s
            """,
            (vendor_scope, key),
        )
        row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("Could not reserve the idempotency key")
    return {**row, "is_new": is_new}


async def release_idempotency(
    pool: AsyncConnectionPool, vendor_scope: str, key: str
) -> None:
    async with pool.connection() as connection:
        await connection.execute(
            """
            DELETE FROM invoice_idempotency
            WHERE vendor_scope = %s AND idempotency_key = %s
              AND status = 'in_progress'
            """,
            (vendor_scope, key),
        )


async def create_invoice_job(
    pool: AsyncConnectionPool,
    *,
    job_id: UUID,
    invoice: dict[str, Any],
    max_attempts: int,
    idempotency_key: str | None,
) -> int:
    """Invoice row, job row and idempotency completion in one transaction."""
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor() as cursor,
    ):
        await cursor.execute(
            """
            INSERT INTO vendor_invoices (
                vendor_scope, po_number_hint, grn_number_hint, storage_key,
                file_sha256, mime_type
            )
            VALUES (
                %(vendor_scope)s, %(po_number_hint)s, %(grn_number_hint)s,
                %(storage_key)s, %(file_sha256)s, %(mime_type)s
            )
            RETURNING id
            """,
            invoice,
        )
        invoice_id = (await cursor.fetchone())[0]
        await cursor.execute(
            "INSERT INTO match_jobs (id, invoice_id, max_attempts) VALUES (%s, %s, %s)",
            (job_id, invoice_id, max_attempts),
        )
        if idempotency_key is not None:
            response = {
                "invoice_id": invoice_id,
                "job_id": str(job_id),
                "status": "queued",
            }
            await cursor.execute(
                """
                UPDATE invoice_idempotency
                SET status = 'completed', invoice_id = %s, job_id = %s,
                    response_json = %s
                WHERE vendor_scope = %s AND idempotency_key = %s
                  AND status = 'in_progress'
                """,
                (
                    invoice_id,
                    job_id,
                    Jsonb(response),
                    invoice["vendor_scope"],
                    idempotency_key,
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Idempotency reservation was lost")
    return invoice_id


# --- Jobs ---


async def get_job(pool: AsyncConnectionPool, job_id: UUID) -> dict[str, Any] | None:
    return await _fetch_one(
        pool,
        """
        SELECT id AS job_id, invoice_id, status, attempts, max_attempts,
               next_run_at, last_error AS error, result_json AS result
        FROM match_jobs WHERE id = %s
        """,
        (job_id,),
    )


async def retry_failed_job(pool: AsyncConnectionPool, job_id: UUID) -> bool:
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor() as cursor,
    ):
        await cursor.execute(
            """
            UPDATE match_jobs
            SET status = 'queued', attempts = 0, next_run_at = NOW(),
                last_error = NULL, updated_at = NOW()
            WHERE id = %s AND status = 'failed'
            RETURNING invoice_id
            """,
            (job_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return False
        await cursor.execute(
            """
            UPDATE vendor_invoices
            SET extraction_status = 'PENDING_EXTRACTION', extraction_error = NULL
            WHERE id = %s AND extraction_status = 'EXTRACTION_FAILED'
            """,
            (row[0],),
        )
    return True


async def claim_jobs(pool: AsyncConnectionPool, limit: int) -> list[dict[str, Any]]:
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor(row_factory=dict_row) as cursor,
    ):
        # Jobs whose worker died during the last attempt can never be reclaimed.
        await cursor.execute(
            f"""
            WITH dead AS (
                UPDATE match_jobs
                SET status = 'failed', updated_at = NOW(),
                    last_error = COALESCE(
                        last_error, 'Worker lease expired after the final attempt'
                    )
                WHERE status = 'processing' AND attempts >= max_attempts
                  AND updated_at < NOW() - {LEASE}
                RETURNING invoice_id
            )
            UPDATE vendor_invoices SET extraction_status = 'EXTRACTION_FAILED'
            WHERE id IN (SELECT invoice_id FROM dead)
              AND extraction_status = 'PENDING_EXTRACTION'
            """
        )
        await cursor.execute(
            f"""
            WITH candidates AS (
                SELECT id FROM match_jobs
                WHERE attempts < max_attempts
                  AND (
                      (status = 'queued' AND next_run_at <= NOW())
                      OR (status = 'processing' AND updated_at < NOW() - {LEASE})
                  )
                ORDER BY next_run_at, created_at
                FOR UPDATE SKIP LOCKED
                LIMIT %s
            )
            UPDATE match_jobs AS job
            SET status = 'processing', attempts = job.attempts + 1,
                updated_at = NOW()
            FROM candidates, vendor_invoices AS invoice
            WHERE job.id = candidates.id AND invoice.id = job.invoice_id
            RETURNING job.id AS job_id, job.invoice_id, job.attempts,
                      job.max_attempts, invoice.vendor_scope, invoice.storage_key,
                      invoice.file_sha256, invoice.mime_type,
                      invoice.po_number_hint, invoice.grn_number_hint
            """,
            (limit,),
        )
        return await cursor.fetchall()


async def fail_job(
    pool: AsyncConnectionPool,
    job: dict[str, Any],
    *,
    error: str,
    retry_at: datetime | None,
    extraction_failed: bool = False,
) -> None:
    """Requeue at `retry_at`, or mark failed when it is None. Files are kept."""
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor() as cursor,
    ):
        await cursor.execute(
            """
            UPDATE match_jobs
            SET status = %s, next_run_at = COALESCE(%s, next_run_at),
                last_error = %s, updated_at = NOW()
            WHERE id = %s AND status = 'processing' AND attempts = %s
            """,
            (
                "failed" if retry_at is None else "queued",
                retry_at,
                error,
                job["job_id"],
                job["attempts"],
            ),
        )
        if cursor.rowcount != 1:
            return
        if extraction_failed:
            await cursor.execute(
                """
                UPDATE vendor_invoices
                SET extraction_status = %s, extraction_error = %s
                WHERE id = %s
                """,
                (
                    "EXTRACTION_FAILED" if retry_at is None else "PENDING_EXTRACTION",
                    error,
                    job["invoice_id"],
                ),
            )


# --- Extraction cache ---


async def get_blob(
    pool: AsyncConnectionPool, vendor_scope: str, file_sha256: str
) -> dict[str, Any] | None:
    return await _fetch_one(
        pool,
        """
        SELECT canonical_invoice_id, extracted_json FROM invoice_blobs
        WHERE vendor_scope = %s AND file_sha256 = %s
        """,
        (vendor_scope, file_sha256),
    )


async def save_blob(
    pool: AsyncConnectionPool,
    *,
    vendor_scope: str,
    file_sha256: str,
    invoice_id: int,
    extraction: dict[str, Any],
) -> None:
    async with pool.connection() as connection:
        await connection.execute(
            """
            INSERT INTO invoice_blobs (
                vendor_scope, file_sha256, canonical_invoice_id, extracted_json
            )
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (vendor_scope, file_sha256) DO NOTHING
            """,
            (vendor_scope, file_sha256, invoice_id, Jsonb(extraction)),
        )


# --- PO / GRN resolution and invoice reference claims ---


async def find_procurement(
    pool: AsyncConnectionPool,
    po_number: str | None,
    grn_number: str | None,
    vendor_code: str | None = None,
) -> tuple[Procurement | None, str]:
    """Resolve one PO + GRN, or explain why that is not possible."""
    normalized = "regexp_replace(upper({}), '[^A-Z0-9]', '', 'g') = %s"
    if not (po_key := normalize_code(po_number)):
        return None, "No purchase order reference was supplied or printed"
    po = await _fetch_one(
        pool,
        f"""
        SELECT po.id, po.po_number, v.id AS vendor_id, v.vendor_code, v.name
        FROM purchase_orders AS po JOIN vendors AS v ON v.id = po.vendor_id
        WHERE {normalized.format("po.po_number")}
        """,
        (po_key,),
    )
    if po is None:
        return None, f"Purchase order {po_number} was not found"
    if vendor_code and normalize_code(vendor_code) != normalize_code(po["vendor_code"]):
        return None, f"Purchase order {po_number} belongs to a different vendor"

    grns = await _fetch_all(
        pool,
        """
        SELECT id, grn_number, received_date FROM goods_received_notes
        WHERE po_id = %s ORDER BY id
        """,
        (po["id"],),
    )
    if grn_key := normalize_code(grn_number):
        grns = [g for g in grns if normalize_code(g["grn_number"]) == grn_key]
    if not grns:
        return None, "No matching goods received note exists for this purchase order"
    if len(grns) > 1:
        return None, "Several goods received notes exist; supply grn_number"
    grn = grns[0]

    po_lines = await _fetch_all(
        pool,
        """
        SELECT sku, item_name, ordered_qty, bonus_qty, unit_rate, vat_percent,
               discount_percent, min_expiry_months
        FROM purchase_order_lines WHERE po_id = %s ORDER BY id
        """,
        (po["id"],),
    )
    grn_lines = await _fetch_all(
        pool,
        """
        SELECT sku, received_qty, received_bonus_qty, batch_no, expiry_date
        FROM grn_lines WHERE grn_id = %s ORDER BY id
        """,
        (grn["id"],),
    )
    return (
        Procurement(
            po_id=po["id"],
            po_number=po["po_number"],
            vendor_id=po["vendor_id"],
            vendor_code=po["vendor_code"],
            vendor_name=po["name"],
            grn_id=grn["id"],
            grn_number=grn["grn_number"],
            received_date=grn["received_date"],
            po_lines=[PurchaseOrderLine(**line) for line in po_lines],
            grn_lines=[ReceivedLine(**line) for line in grn_lines],
        ),
        "",
    )


async def claim_invoice_ref(
    pool: AsyncConnectionPool, vendor_scope: str, normalized_ref: str, invoice_id: int
) -> int:
    """Claim the reference and return the invoice id that owns it."""
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor() as cursor,
    ):
        await cursor.execute(
            """
            INSERT INTO claimed_invoice_refs (
                vendor_scope, normalized_invoice_ref, canonical_invoice_id
            )
            VALUES (%s, %s, %s)
            ON CONFLICT (vendor_scope, normalized_invoice_ref) DO NOTHING
            """,
            (vendor_scope, normalized_ref, invoice_id),
        )
        await cursor.execute(
            """
            SELECT canonical_invoice_id FROM claimed_invoice_refs
            WHERE vendor_scope = %s AND normalized_invoice_ref = %s
            """,
            (vendor_scope, normalized_ref),
        )
        row = await cursor.fetchone()
    if row is None:
        raise RuntimeError("Could not resolve the invoice reference claim")
    return row[0]


async def is_seeded_ref(
    pool: AsyncConnectionPool, vendor_scope: str, normalized_ref: str
) -> bool:
    """True when the seed data, not an upload, already holds this reference."""
    row = await _fetch_one(
        pool,
        """
        SELECT 1 AS found FROM claimed_invoice_refs AS claim
        JOIN vendor_invoices AS invoice ON invoice.id = claim.canonical_invoice_id
        WHERE claim.vendor_scope = %s AND claim.normalized_invoice_ref = %s
          AND invoice.file_sha256 = repeat('0', 64)
        """,
        (vendor_scope, normalized_ref),
    )
    return row is not None


# --- Result persistence ---


async def complete_job(
    pool: AsyncConnectionPool,
    job: dict[str, Any],
    *,
    invoice: dict[str, Any],
    case: dict[str, Any],
    outcome: dict[str, Any],
    job_status: str,
    error: str | None,
) -> int:
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor() as cursor,
    ):
        # Lock the job first so a stale attempt cannot write anything.
        await cursor.execute(
            """
            SELECT 1 FROM match_jobs
            WHERE id = %s AND status = 'processing' AND attempts = %s
            FOR UPDATE
            """,
            (job["job_id"], job["attempts"]),
        )
        if await cursor.fetchone() is None:
            raise JobLeaseLostError(f"Lost the lease on job {job['job_id']}")
        await cursor.execute(
            """
            UPDATE vendor_invoices
            SET vendor_id = %(vendor_id)s, po_id = %(po_id)s, grn_id = %(grn_id)s,
                raw_invoice_ref = %(raw_invoice_ref)s,
                normalized_invoice_ref = %(normalized_invoice_ref)s,
                extracted_json = %(extracted_json)s,
                ocr_confidence = %(ocr_confidence)s,
                extraction_status = 'EXTRACTED', extraction_error = NULL
            WHERE id = %(invoice_id)s
            """,
            {**invoice, "extracted_json": Jsonb(invoice["extracted_json"])},
        )
        await cursor.execute(
            """
            INSERT INTO reconciliation_cases (
                vendor_invoice_id, po_id, grn_id, duplicate_of_invoice_id,
                mismatch_type, review_flags, findings, line_variances,
                expected_total, invoiced_total, total_variance, status,
                manager_summary, dispute_email_subject, dispute_email_body,
                resolved_at
            )
            VALUES (
                %(vendor_invoice_id)s, %(po_id)s, %(grn_id)s,
                %(duplicate_of_invoice_id)s, %(mismatch_type)s, %(review_flags)s,
                %(findings)s, %(line_variances)s, %(expected_total)s,
                %(invoiced_total)s, %(total_variance)s, %(status)s::VARCHAR,
                %(manager_summary)s, %(dispute_email_subject)s,
                %(dispute_email_body)s,
                CASE WHEN %(status)s::VARCHAR = 'RESOLVED' THEN NOW() END
            )
            RETURNING id
            """,
            {
                **case,
                "findings": Jsonb(case["findings"]),
                "line_variances": Jsonb(case["line_variances"]),
            },
        )
        case_id = (await cursor.fetchone())[0]
        await cursor.execute(
            """
            UPDATE match_jobs
            SET status = %s, last_error = %s, result_json = %s, updated_at = NOW()
            WHERE id = %s
            """,
            (job_status, error, Jsonb({**outcome, "case_id": case_id}), job["job_id"]),
        )
    return case_id
