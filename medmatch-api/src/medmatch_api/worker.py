"""Postgres-backed match worker. Run: python -m medmatch_api.worker"""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
from botocore.exceptions import ConnectionError as S3ConnectionError
from botocore.exceptions import ReadTimeoutError
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from medmatch_api.config import Settings
from medmatch_api.db import db_lifespan
from medmatch_api.invoices import repo
from medmatch_api.invoices.drafting import draft_facts, with_retry
from medmatch_api.invoices.gemini_client import (
    GeminiMatchClient,
    is_transient_gemini_error,
)
from medmatch_api.invoices.match import MismatchType, evaluate_match
from medmatch_api.invoices.schemas import InvoiceExtraction, normalize_invoice_ref
from medmatch_api.storage import ObjectStorage, create_storage

logger = logging.getLogger("medmatch_api.worker")


def error_text(error: BaseException) -> str:
    return f"{type(error).__name__}: {str(error)[:900]}"


def is_transient_error(error: BaseException) -> bool:
    return isinstance(
        error,
        (psycopg.OperationalError, PoolTimeout, S3ConnectionError, ReadTimeoutError),
    ) or is_transient_gemini_error(error)


def retry_at(
    job: dict[str, Any], error: BaseException, settings: Settings
) -> datetime | None:
    """Next run time with exponential backoff, or None if the job should fail."""
    if not is_transient_error(error) or job["attempts"] >= job["max_attempts"]:
        return None
    delay = min(
        settings.worker_retry_max_seconds,
        settings.worker_retry_base_seconds * 2 ** max(0, job["attempts"] - 1),
    )
    return datetime.now(UTC) + timedelta(seconds=delay)


@asynccontextmanager
async def file_lock(pool: AsyncConnectionPool, key: str):
    """Session advisory lock (no open transaction) so one file is read once."""
    async with pool.connection() as connection:
        await connection.execute(
            "SELECT pg_advisory_lock(hashtextextended(%s, 0))", (key,)
        )
        await connection.commit()
        try:
            yield
        finally:
            await connection.execute(
                "SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,)
            )
            await connection.commit()


async def extract_for_job(
    job: dict[str, Any],
    *,
    pool: AsyncConnectionPool,
    storage: ObjectStorage,
    client: GeminiMatchClient,
) -> tuple[InvoiceExtraction, int | None]:
    """Return the extraction and, on an exact file repeat, the original invoice."""
    scope, sha = job["vendor_scope"], job["file_sha256"]
    async with file_lock(pool, f"{scope}:{sha}"):
        blob = await repo.get_blob(pool, scope, sha)
        if blob is not None:
            canonical = blob["canonical_invoice_id"]
            return (
                InvoiceExtraction.model_validate(blob["extracted_json"]),
                canonical if canonical != job["invoice_id"] else None,
            )
        document = await storage.get(job["storage_key"])
        extraction = await client.extract(document, job["mime_type"])
        await repo.save_blob(
            pool,
            vendor_scope=scope,
            file_sha256=sha,
            invoice_id=job["invoice_id"],
            extraction=extraction.model_dump(mode="json"),
        )
        return extraction, None


def _text(value: object) -> str | None:
    return None if value is None else str(value)


async def process_job(
    job: dict[str, Any],
    *,
    pool: AsyncConnectionPool,
    storage: ObjectStorage,
    settings: Settings,
    client: GeminiMatchClient,
) -> None:
    try:
        extraction, file_duplicate_of = await extract_for_job(
            job, pool=pool, storage=storage, client=client
        )
    except Exception as error:  # noqa: BLE001 - every failure is recorded on the job
        when = retry_at(job, error, settings)
        logger.warning(
            "Extraction failed for invoice %s (retry=%s): %s",
            job["invoice_id"],
            when is not None,
            error_text(error),
        )
        await repo.fail_job(
            pool,
            job,
            error=error_text(error),
            retry_at=when,
            extraction_failed=True,
        )
        return

    vendor_hint = (
        None
        if job["vendor_scope"] == settings.default_vendor_scope
        else job["vendor_scope"]
    )
    procurement, not_found_reason = await repo.find_procurement(
        pool,
        job["po_number_hint"] or extraction.po_ref,
        job["grn_number_hint"] or extraction.grn_ref,
        vendor_hint,
    )

    # Claim only once the vendor is known, so a corrected PO hint can be retried.
    normalized_ref = normalize_invoice_ref(extraction.invoice_ref)
    ref_duplicate_of = None
    if procurement is not None and normalized_ref is not None:
        owner = await repo.claim_invoice_ref(
            pool, procurement.vendor_code, normalized_ref, job["invoice_id"]
        )
        if owner != job["invoice_id"]:
            ref_duplicate_of = owner

    result = evaluate_match(
        extraction,
        procurement,
        duplicate=ref_duplicate_of is not None,
        not_found_reason=not_found_reason,
        total_tolerance=settings.invoice_total_tolerance,
        min_confidence=settings.low_ocr_confidence_threshold,
    )

    review_flags = result.codes
    if file_duplicate_of is not None:
        review_flags.append("EXACT_DUPLICATE_FILE")
    if extraction.uncertain_fields:
        review_flags.append("UNCERTAIN_EXTRACTION")
    confidence = extraction.ocr_confidence
    if confidence is not None and confidence < settings.low_ocr_confidence_threshold:
        review_flags.append("LOW_OCR_CONFIDENCE")
    needs_review = result.mismatch_type != MismatchType.MATCHED or bool(review_flags)
    duplicate_of = ref_duplicate_of or file_duplicate_of

    draft = None
    draft_error = None
    if result.mismatch_type != MismatchType.MATCHED:
        try:
            facts = draft_facts(
                extraction,
                result,
                vendor_name=procurement.vendor_name if procurement else None,
                po_number=procurement.po_number if procurement else None,
                grn_number=procurement.grn_number if procurement else None,
            )
            draft = await with_retry(
                lambda: client.draft_dispute(facts), is_transient_error, settings
            )
        except Exception as error:  # noqa: BLE001 - the deterministic case stands
            draft_error = f"Draft unavailable: {error_text(error)}"
            logger.warning(
                "Prompt 2 failed for invoice %s: %s", job["invoice_id"], draft_error
            )

    po_id = procurement.po_id if procurement else None
    grn_id = procurement.grn_id if procurement else None
    case = {
        "vendor_invoice_id": job["invoice_id"],
        "po_id": po_id,
        "grn_id": grn_id,
        "duplicate_of_invoice_id": duplicate_of,
        "mismatch_type": result.mismatch_type.value,
        "review_flags": review_flags,
        "findings": [f.model_dump(mode="json") for f in result.findings],
        "line_variances": [v.model_dump(mode="json") for v in result.line_variances],
        "expected_total": result.expected_total,
        "invoiced_total": result.invoiced_total,
        "total_variance": result.total_variance,
        # A clean match needs no follow-up, so it never enters the open queue.
        "status": "OPEN" if needs_review else "RESOLVED",
        "manager_summary": draft.manager_summary if draft else None,
        "dispute_email_subject": draft.email_subject if draft else None,
        "dispute_email_body": draft.email_body if draft else None,
    }
    outcome = {
        "case_id": 0,
        "invoice_id": job["invoice_id"],
        **{
            key: case[key]
            for key in (
                "mismatch_type",
                "review_flags",
                "duplicate_of_invoice_id",
                "findings",
                "line_variances",
                "manager_summary",
                "dispute_email_subject",
                "dispute_email_body",
            )
        },
        "expected_total": _text(result.expected_total),
        "invoiced_total": _text(result.invoiced_total),
        "total_variance": _text(result.total_variance),
    }
    await repo.complete_job(
        pool,
        job,
        invoice={
            "invoice_id": job["invoice_id"],
            "vendor_id": procurement.vendor_id if procurement else None,
            "po_id": po_id,
            "grn_id": grn_id,
            "raw_invoice_ref": (extraction.invoice_ref or "")[:200] or None,
            "normalized_invoice_ref": (normalized_ref or "")[:200] or None,
            "extracted_json": extraction.model_dump(mode="json"),
            "ocr_confidence": (
                None if confidence is None else str(min(1.0, max(0.0, confidence)))
            ),
        },
        case=case,
        outcome=outcome,
        job_status="needs_review" if needs_review else "completed",
        error=draft_error,
    )


async def run_job(job: dict[str, Any], **dependencies) -> None:
    """Never let one job stop the worker."""
    pool, settings = dependencies["pool"], dependencies["settings"]
    try:
        await process_job(job, **dependencies)
    except repo.JobLeaseLostError as error:
        logger.warning("%s", error)
    except Exception as error:
        logger.exception("Match job %s failed", job["job_id"])
        try:
            await repo.fail_job(
                pool,
                job,
                error=error_text(error),
                retry_at=retry_at(job, error, settings),
            )
        except Exception:
            logger.exception("Could not record failure; the lease will expire")


async def worker_slot(**dependencies) -> None:
    pool, settings = dependencies["pool"], dependencies["settings"]
    while True:
        try:
            jobs = await repo.claim_jobs(pool, 1)
        except (psycopg.OperationalError, PoolTimeout):
            logger.exception("Could not claim a job; retrying after a delay")
            jobs = []
        if not jobs:
            await asyncio.sleep(settings.worker_poll_interval_seconds)
            continue
        await run_job(jobs[0], **dependencies)


async def main() -> None:
    settings = Settings()
    state = SimpleNamespace(state=SimpleNamespace())
    pool_size = settings.worker_concurrency * 2 + 4
    async with db_lifespan(state, settings.database_url, pool_max_size=pool_size):
        dependencies = {
            "pool": state.state.db_pool,
            "storage": create_storage(settings),
            "settings": settings,
            "client": GeminiMatchClient(
                settings.gemini_api_key,
                settings.gemini_model,
                settings.gemini_timeout_seconds,
            ),
        }
        await asyncio.gather(
            *(worker_slot(**dependencies) for _ in range(settings.worker_concurrency))
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if sys.platform == "win32":
        asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(main())
