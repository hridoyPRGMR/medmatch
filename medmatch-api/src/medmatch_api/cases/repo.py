from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

_SELECT = """
    SELECT c.id, c.vendor_invoice_id, v.name AS vendor_name, i.raw_invoice_ref,
           po.po_number, grn.grn_number, c.mismatch_type, c.review_flags,
           c.expected_total, c.invoiced_total, c.total_variance, c.status,
           c.created_at{extra}
    FROM reconciliation_cases AS c
    JOIN vendor_invoices AS i ON i.id = c.vendor_invoice_id
    LEFT JOIN vendors AS v ON v.id = i.vendor_id
    LEFT JOIN purchase_orders AS po ON po.id = c.po_id
    LEFT JOIN goods_received_notes AS grn ON grn.id = c.grn_id
"""

_DETAIL_COLUMNS = """,
    c.po_id, c.grn_id, c.duplicate_of_invoice_id, earlier.id AS duplicate_case_id,
    c.findings, c.line_variances, c.manager_summary, c.dispute_email_subject,
    c.dispute_email_body, c.resolution_note, c.resolved_at, i.mime_type,
    i.storage_key IS NOT NULL AS has_document, i.extracted_json
"""


async def _query(
    pool: AsyncConnectionPool, query: str, params: tuple
) -> list[dict[str, Any]]:
    async with (
        pool.connection() as connection,
        connection.cursor(row_factory=dict_row) as cursor,
    ):
        await cursor.execute(query, params)
        return await cursor.fetchall()


async def list_cases(
    pool: AsyncConnectionPool, status: str | None, limit: int
) -> list[dict[str, Any]]:
    return await _query(
        pool,
        _SELECT.format(extra="")
        + " WHERE (%s::VARCHAR IS NULL OR c.status = %s)"
        + " ORDER BY c.created_at DESC, c.id DESC LIMIT %s",
        (status, status, limit),
    )


async def get_case(pool: AsyncConnectionPool, case_id: int) -> dict[str, Any] | None:
    rows = await _query(
        pool,
        _SELECT.format(extra=_DETAIL_COLUMNS)
        + " LEFT JOIN reconciliation_cases AS earlier"
        + " ON earlier.vendor_invoice_id = c.duplicate_of_invoice_id"
        + " WHERE c.id = %s",
        (case_id,),
    )
    return rows[0] if rows else None


async def get_document(
    pool: AsyncConnectionPool, case_id: int
) -> dict[str, Any] | None:
    rows = await _query(
        pool,
        """
        SELECT i.storage_key, i.mime_type
        FROM reconciliation_cases AS c
        JOIN vendor_invoices AS i ON i.id = c.vendor_invoice_id
        WHERE c.id = %s AND i.storage_key IS NOT NULL
        """,
        (case_id,),
    )
    return rows[0] if rows else None


async def resolve_case(
    pool: AsyncConnectionPool, case_id: int, status: str, note: str | None
) -> bool:
    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
            UPDATE reconciliation_cases
            SET status = %s,
                resolution_note = COALESCE(%s, resolution_note),
                resolved_at = CASE WHEN %s = 'RESOLVED' THEN NOW() END
            WHERE id = %s
            """,
            (status, note, status, case_id),
        )
        return cursor.rowcount == 1
