"""Dry runs: sample and test-your-own matching. Nothing is stored or claimed."""

import asyncio
import logging

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)

from medmatch_api.invoices import repo
from medmatch_api.invoices.drafting import draft_facts, with_retry
from medmatch_api.invoices.files import detect_mime_type
from medmatch_api.invoices.gemini_client import (
    GeminiNotConfiguredError,
    is_transient_gemini_error,
)
from medmatch_api.invoices.match import (
    MatchResult,
    MismatchType,
    Procurement,
    PurchaseOrderLine,
    ReceivedLine,
    evaluate_match,
)
from medmatch_api.invoices.scenarios import build_scenario
from medmatch_api.invoices.schemas import (
    InvoiceExtraction,
    ScenarioRequest,
    ScenarioResult,
    TestMatchRequest,
    TestMatchResult,
    normalize_invoice_ref,
)
from medmatch_api.rate_limit import limit_ai_requests

logger = logging.getLogger("medmatch_api.try")
router = APIRouter(prefix="/api/try", tags=["test your own invoice"])
limited = [Depends(limit_ai_requests)]

# Must stay below the frontend proxy timeout.
EXTRACT_DEADLINE_SECONDS = 150
DRAFT_DEADLINE_SECONDS = 45


@router.post("/extract", response_model=InvoiceExtraction, dependencies=limited)
async def extract_invoice(request: Request, file: UploadFile = File(...)):  # noqa: B008
    settings = request.app.state.settings
    document = await file.read(settings.max_upload_bytes + 1)
    if len(document) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File is too large")
    mime_type = detect_mime_type(document)
    if mime_type is None:
        raise HTTPException(
            status_code=422, detail="Upload a PDF, JPEG, PNG or WebP invoice"
        )
    client = request.app.state.gemini
    try:
        async with asyncio.timeout(EXTRACT_DEADLINE_SECONDS):
            return await with_retry(
                lambda: client.extract(document, mime_type),
                is_transient_gemini_error,
                settings,
            )
    except GeminiNotConfiguredError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        logger.warning("Test extraction failed: %s", type(error).__name__)
        if is_transient_gemini_error(error):
            raise HTTPException(
                status_code=503,
                detail="The reading service is busy. Try again in a minute.",
            ) from error
        raise HTTPException(
            status_code=422, detail="Could not read this invoice"
        ) from error


@router.post("/scenario", response_model=ScenarioResult)
async def scenario(payload: ScenarioRequest):
    return build_scenario(payload.invoice, payload.scenario, payload.received_date)


@router.post("/match", response_model=TestMatchResult, dependencies=limited)
async def match(payload: TestMatchRequest, request: Request):
    settings = request.app.state.settings
    invoice = payload.invoice
    procurement = Procurement(
        po_id=0,
        po_number="TEST-PO",
        vendor_id=0,
        vendor_code="TEST",
        vendor_name=invoice.vendor_name or invoice.vendor_ref or "Test vendor",
        grn_id=0,
        grn_number="TEST-GRN",
        received_date=payload.received_date,
        po_lines=[PurchaseOrderLine(**ln.model_dump()) for ln in payload.po_lines],
        grn_lines=[ReceivedLine(**ln.model_dump()) for ln in payload.grn_lines],
    )
    result = evaluate_match(
        invoice,
        procurement,
        duplicate=payload.simulate_duplicate,
        total_tolerance=settings.invoice_total_tolerance,
        min_confidence=settings.low_ocr_confidence_threshold,
    )
    return await respond(request, invoice, procurement, result)


@router.post("/sample", response_model=TestMatchResult, dependencies=limited)
async def match_sample(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    po_number: str | None = Form(None),
    grn_number: str | None = Form(None),
    vendor_code: str | None = Form(None),
):
    """Match against the loaded orders without saving, so it can be repeated.

    Only seeded history counts as a duplicate: what reviewers have saved to the
    case desk must not change what a sample shows.
    """
    settings = request.app.state.settings
    pool = request.app.state.db_pool
    invoice = await extract_invoice(request, file)
    procurement, not_found_reason = await repo.find_procurement(
        pool,
        po_number or invoice.po_ref,
        grn_number or invoice.grn_ref,
        vendor_code,
    )
    duplicate = False
    ref = normalize_invoice_ref(invoice.invoice_ref)
    if procurement is not None and ref is not None:
        duplicate = await repo.is_seeded_ref(pool, procurement.vendor_code, ref)
    result = evaluate_match(
        invoice,
        procurement,
        duplicate=duplicate,
        not_found_reason=not_found_reason,
        total_tolerance=settings.invoice_total_tolerance,
        min_confidence=settings.low_ocr_confidence_threshold,
    )
    return await respond(request, invoice, procurement, result)


async def respond(
    request: Request,
    invoice: InvoiceExtraction,
    procurement: Procurement | None,
    result: MatchResult,
) -> TestMatchResult:
    settings = request.app.state.settings
    draft = None
    if result.mismatch_type != MismatchType.MATCHED:
        facts = draft_facts(
            invoice,
            result,
            vendor_name=procurement.vendor_name if procurement else None,
            po_number=procurement.po_number if procurement else None,
            grn_number=procurement.grn_number if procurement else None,
        )
        try:
            async with asyncio.timeout(DRAFT_DEADLINE_SECONDS):
                draft = await with_retry(
                    lambda: request.app.state.gemini.draft_dispute(facts),
                    is_transient_gemini_error,
                    settings,
                )
        except Exception as error:  # noqa: BLE001 - the deterministic result stands
            logger.warning("Test draft failed: %s", type(error).__name__)

    review_flags = result.codes
    if invoice.uncertain_fields:
        review_flags.append("UNCERTAIN_EXTRACTION")
    return TestMatchResult(
        mismatch_type=result.mismatch_type,
        review_flags=review_flags,
        expected_total=result.expected_total,
        invoiced_total=result.invoiced_total,
        total_variance=result.total_variance,
        findings=result.findings,
        line_variances=result.line_variances,
        manager_summary=draft.manager_summary if draft else None,
        dispute_email_subject=draft.email_subject if draft else None,
        dispute_email_body=draft.email_body if draft else None,
    )
