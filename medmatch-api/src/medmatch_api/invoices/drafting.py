"""Shared Prompt 2 input and transient-error retry."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from medmatch_api.config import Settings
from medmatch_api.invoices.match import MatchResult
from medmatch_api.invoices.schemas import InvoiceExtraction

# Kept small so extraction plus drafting stays well inside the job lease.
DRAFT_ATTEMPTS = 3


async def with_retry[T](
    call: Callable[[], Awaitable[T]],
    is_transient: Callable[[BaseException], bool],
    settings: Settings,
) -> T:
    for attempt in range(1, DRAFT_ATTEMPTS):
        try:
            return await call()
        except Exception as error:
            if not is_transient(error):
                raise
            await asyncio.sleep(
                min(
                    settings.worker_retry_max_seconds,
                    settings.worker_retry_base_seconds * 2 ** (attempt - 1),
                )
            )
    return await call()


def draft_facts(
    extraction: InvoiceExtraction,
    result: MatchResult,
    *,
    vendor_name: str | None,
    po_number: str | None,
    grn_number: str | None,
) -> dict[str, Any]:
    """Only backend-computed variance data reaches Prompt 2."""

    def text(value: object) -> str | None:
        return None if value is None else str(value)

    return {
        "currency": "BDT",
        "vendor_name": vendor_name,
        "invoice_ref": extraction.invoice_ref,
        "po_number": po_number,
        "grn_number": grn_number,
        "mismatch_type": result.mismatch_type.value,
        "findings": [f.model_dump(mode="json") for f in result.findings],
        "line_variances": [v.model_dump(mode="json") for v in result.line_variances],
        "expected_total": text(result.expected_total),
        "invoiced_total": text(result.invoiced_total),
        "total_variance": text(result.total_variance),
    }
