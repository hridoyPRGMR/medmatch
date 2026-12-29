from decimal import Decimal
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool


async def get_order_by_code(
    pool: AsyncConnectionPool, tracking_code: str
) -> dict[str, Any] | None:
    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
                SELECT id, tracking_code, cod_expected_amount, delivery_charge
                FROM orders
                WHERE UPPER(tracking_code) = UPPER(%s)
                """,
            (tracking_code,),
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    return dict(
        zip(
            ("id", "tracking_code", "cod_expected_amount", "delivery_charge"),
            row,
            strict=True,
        )
    )


async def get_duplicate_txn_ref(
    pool: AsyncConnectionPool, transaction_ref: str | None
) -> int | None:
    if transaction_ref is None or not transaction_ref.strip():
        return None

    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
                SELECT id
                FROM intake_records
                WHERE UPPER(extracted_txn_ref) = UPPER(%s)
                ORDER BY created_at, id
                LIMIT 1
                """,
            (transaction_ref.strip(),),
        )
        row = await cursor.fetchone()
    return int(row[0]) if row else None


async def insert_intake_case(
    pool: AsyncConnectionPool,
    intake: dict[str, Any],
    case: dict[str, Any],
) -> dict[str, Any]:
    async with (
        pool.connection() as connection,
        connection.transaction(),
        connection.cursor() as cursor,
    ):
        await cursor.execute(
            """
                    INSERT INTO intake_records (
                        order_id, raw_message, slip_image_mime_type,
                        slip_image_data, slip_type, has_handwritten_edit,
                        printed_amount_on_slip, collected_amount_on_slip,
                        claimed_advance_amount, claimed_adjustment_reason,
                        handwritten_note, extracted_txn_ref, extracted_json,
                        ocr_confidence
                    )
                    VALUES (
                        %(order_id)s, %(raw_message)s, %(slip_image_mime_type)s,
                        %(slip_image_data)s, %(slip_type)s,
                        %(has_handwritten_edit)s, %(printed_amount_on_slip)s,
                        %(collected_amount_on_slip)s, %(claimed_advance_amount)s,
                        %(claimed_adjustment_reason)s, %(handwritten_note)s,
                        %(extracted_txn_ref)s, %(extracted_json)s,
                        %(ocr_confidence)s
                    )
                    RETURNING id, created_at
                    """,
            {
                **intake,
                "extracted_json": Jsonb(intake["extracted_json"]),
            },
        )
        intake_row = await cursor.fetchone()
        if intake_row is None:
            raise RuntimeError("Failed to create intake record")
        intake_id, created_at = intake_row

        await cursor.execute(
            """
                    INSERT INTO reconciliation_cases (
                        order_id, intake_id, tracking_code, slip_type,
                        expected_amount, slip_amount, discrepancy_amount,
                        claimed_adjustment_reason, claimed_matches_gap,
                        has_handwritten_edit, duplicate_of_intake_id,
                        mismatch_type, status, ai_headline_bn, ai_reason_bn,
                        merchant_followup_bn, rider_followup_bn
                    )
                    VALUES (
                        %(order_id)s, %(intake_id)s, %(tracking_code)s,
                        %(slip_type)s, %(expected_amount)s, %(slip_amount)s,
                        %(discrepancy_amount)s, %(claimed_adjustment_reason)s,
                        %(claimed_matches_gap)s, %(has_handwritten_edit)s,
                        %(duplicate_of_intake_id)s, %(mismatch_type)s, 'OPEN',
                        %(ai_headline_bn)s, %(ai_reason_bn)s,
                        %(merchant_followup_bn)s, %(rider_followup_bn)s
                    )
                    RETURNING id
                    """,
            {
                **case,
                "intake_id": intake_id,
            },
        )
        case_row = await cursor.fetchone()
        if case_row is None:
            raise RuntimeError("Failed to create reconciliation case")

    return {"case_id": case_row[0], "intake_id": intake_id, "created_at": created_at}


async def list_cases(
    pool: AsyncConnectionPool, status: str | None = None
) -> list[dict[str, Any]]:
    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
                SELECT id, tracking_code, mismatch_type, slip_type,
                       expected_amount, slip_amount, discrepancy_amount,
                       claimed_matches_gap, has_handwritten_edit,
                       duplicate_of_intake_id, status, ai_headline_bn,
                       ai_reason_bn, merchant_followup_bn, rider_followup_bn,
                       resolved_at, created_at
                FROM reconciliation_cases
                WHERE (%s::VARCHAR IS NULL OR status = %s)
                ORDER BY created_at DESC
                """,
            (status, status),
        )
        rows = await cursor.fetchall()
        columns = (
            "id",
            "tracking_code",
            "mismatch_type",
            "slip_type",
            "expected_amount",
            "slip_amount",
            "discrepancy_amount",
            "claimed_matches_gap",
            "has_handwritten_edit",
            "duplicate_of_intake_id",
            "status",
            "ai_headline_bn",
            "ai_reason_bn",
            "merchant_followup_bn",
            "rider_followup_bn",
            "resolved_at",
            "created_at",
        )
    return [dict(zip(columns, row, strict=True)) for row in rows]


async def get_case(pool: AsyncConnectionPool, case_id: int) -> dict[str, Any] | None:
    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
                SELECT c.id, c.order_id, c.intake_id, c.tracking_code,
                       c.slip_type, c.expected_amount, c.slip_amount,
                       c.discrepancy_amount, c.claimed_adjustment_reason,
                       c.claimed_matches_gap, c.has_handwritten_edit,
                       c.duplicate_of_intake_id, c.mismatch_type, c.status,
                       c.adjustment_verified, c.verified_adjustment_amount,
                       c.ai_headline_bn, c.ai_reason_bn,
                       c.merchant_followup_bn, c.rider_followup_bn,
                       c.resolution_note, c.resolved_at, c.created_at,
                       i.raw_message, i.extracted_txn_ref, i.extracted_json,
                       i.slip_image_mime_type, duplicate_case.id
                FROM reconciliation_cases AS c
                JOIN intake_records AS i ON i.id = c.intake_id
                LEFT JOIN reconciliation_cases AS duplicate_case
                    ON duplicate_case.intake_id = c.duplicate_of_intake_id
                WHERE c.id = %s
                """,
            (case_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    columns = (
        "id",
        "order_id",
        "intake_id",
        "tracking_code",
        "slip_type",
        "expected_amount",
        "slip_amount",
        "discrepancy_amount",
        "claimed_adjustment_reason",
        "claimed_matches_gap",
        "has_handwritten_edit",
        "duplicate_of_intake_id",
        "mismatch_type",
        "status",
        "adjustment_verified",
        "verified_adjustment_amount",
        "ai_headline_bn",
        "ai_reason_bn",
        "merchant_followup_bn",
        "rider_followup_bn",
        "resolution_note",
        "resolved_at",
        "created_at",
        "raw_message",
        "extracted_txn_ref",
        "extracted_json",
        "slip_image_mime_type",
        "duplicate_case_id",
    )
    return dict(zip(columns, row, strict=True))


async def get_case_image(
    pool: AsyncConnectionPool, case_id: int
) -> tuple[bytes, str] | None:
    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
                SELECT i.slip_image_data, i.slip_image_mime_type
                FROM reconciliation_cases AS c
                JOIN intake_records AS i ON i.id = c.intake_id
                WHERE c.id = %s AND i.slip_image_data IS NOT NULL
                """,
            (case_id,),
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    return bytes(row[0]), row[1] or "application/octet-stream"


async def resolve_case(
    pool: AsyncConnectionPool,
    case_id: int,
    *,
    status: str,
    adjustment_verified: bool,
    verified_adjustment_amount: Decimal,
    resolution_note: str | None,
) -> dict[str, Any] | None:
    async with pool.connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
                UPDATE reconciliation_cases
                SET status = %s,
                    adjustment_verified = %s,
                    verified_adjustment_amount = %s,
                    resolution_note = %s,
                    resolved_at = CASE
                        WHEN %s = 'RESOLVED' THEN NOW()
                        ELSE NULL
                    END
                WHERE id = %s
                RETURNING id, tracking_code, mismatch_type, status,
                          adjustment_verified, verified_adjustment_amount,
                          resolution_note, resolved_at
                """,
            (
                status,
                adjustment_verified,
                verified_adjustment_amount,
                resolution_note,
                status,
                case_id,
            ),
        )
        row = await cursor.fetchone()
    if row is None:
        return None
    columns = (
        "id",
        "tracking_code",
        "mismatch_type",
        "status",
        "adjustment_verified",
        "verified_adjustment_amount",
        "resolution_note",
        "resolved_at",
    )
    return dict(zip(columns, row, strict=True))
