import base64
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from google.genai.errors import APIError
from psycopg_pool import AsyncConnectionPool
from pydantic import ValidationError

from cod_recon_api.cases.repo import (
    get_duplicate_txn_ref,
    get_order_by_code,
    insert_intake_case,
)
from cod_recon_api.db import get_db_pool
from cod_recon_api.intake.gemini_client import GeminiIntakeClient
from cod_recon_api.intake.reconcile import evaluate_reconciliation, normalize_order_code
from cod_recon_api.intake.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    parse_bdt_amount,
)

router = APIRouter(prefix="/api/intake", tags=["intake"])
pool_dependency = Depends(get_db_pool)


def amount_text(amount: Decimal | None) -> str | None:
    return f"{amount:.2f}" if amount is not None else None


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_intake(
    payload: AnalyzeRequest,
    http_request: Request,
    pool: AsyncConnectionPool = pool_dependency,
) -> AnalyzeResponse:
    settings = http_request.app.state.settings
    client = GeminiIntakeClient(settings.gemini_api_key, settings.gemini_model)
    try:
        extracted = await client.extract(
            payload.message or "",
            payload.image_base64,
            payload.mime_type,
            payload.order_code_hint,
        )
    except APIError as error:
        raise HTTPException(
            status_code=502,
            detail=f"Gemini request failed: {error}",
        ) from error
    except (ValueError, ValidationError) as error:
        raise HTTPException(
            status_code=502,
            detail="Gemini returned invalid structured output",
        ) from error

    order_code = normalize_order_code(extracted.order_ref) or normalize_order_code(
        payload.order_code_hint
    )
    order = await get_order_by_code(pool, order_code) if order_code else None
    transaction_ref = (extracted.slip.txn_ref or "").strip() or None
    duplicate_of_intake_id = await get_duplicate_txn_ref(pool, transaction_ref)
    expected_amount = (
        Decimal(str(order["cod_expected_amount"])) if order is not None else None
    )
    delivery_charge = (
        Decimal(str(order["delivery_charge"])) if order is not None else None
    )
    slip_amount = parse_bdt_amount(extracted.slip.amount_collected_bdt)
    claimed_advance_amount = parse_bdt_amount(extracted.slip.claimed_advance_bdt)
    result = evaluate_reconciliation(
        expected_amount=expected_amount,
        slip_amount=slip_amount,
        has_signature=extracted.slip.has_signature,
        risk_flags=extracted.address.risk_flags,
        claimed_adjustment_reason=extracted.slip.claimed_adjustment_reason,
        claimed_advance_amount=claimed_advance_amount,
        delivery_charge=delivery_charge,
        has_handwritten_edit=extracted.slip.has_handwritten_edit,
        duplicate_of_intake_id=duplicate_of_intake_id,
    )

    follow_up_draft = None
    if result.needs_followup:
        draft_facts = {
            "tracking_code": order_code,
            "mismatch_type": result.mismatch_type.value,
            "slip_type": extracted.slip.slip_type.value,
            "expected_amount": amount_text(result.expected_amount),
            "slip_amount": amount_text(result.slip_amount),
            "discrepancy_amount": amount_text(result.discrepancy_amount),
            "delivery_charge": amount_text(delivery_charge),
            "claimed_adjustment_reason": (
                extracted.slip.claimed_adjustment_reason.value
            ),
            "claimed_advance_bdt": amount_text(claimed_advance_amount),
            "claimed_matches_gap": result.claimed_matches_gap,
            "extracted_txn_ref": transaction_ref,
            "has_handwritten_edit": extracted.slip.has_handwritten_edit,
            "handwritten_note": extracted.slip.handwritten_note,
            "is_duplicate_txn": duplicate_of_intake_id is not None,
            "duplicate_of_intake_id": duplicate_of_intake_id,
            "uncertain_fields": extracted.uncertain_fields,
        }
        try:
            follow_up_draft = await client.draft_follow_up(draft_facts)
        except APIError as error:
            raise HTTPException(
                status_code=502,
                detail=f"Gemini follow-up draft failed: {error}",
            ) from error
        except (ValueError, ValidationError) as error:
            raise HTTPException(
                status_code=502,
                detail="Gemini returned invalid follow-up output",
            ) from error

    image_data = (
        base64.b64decode(payload.image_base64, validate=True)
        if payload.image_base64
        else None
    )
    extracted_json = extracted.model_dump(mode="json")
    persisted = await insert_intake_case(
        pool,
        {
            "order_id": order["id"] if order else None,
            "raw_message": payload.message,
            "slip_image_mime_type": payload.mime_type,
            "slip_image_data": image_data,
            "slip_type": extracted.slip.slip_type.value,
            "has_handwritten_edit": extracted.slip.has_handwritten_edit,
            "printed_amount_on_slip": parse_bdt_amount(
                extracted.slip.printed_amount_bdt
            ),
            "collected_amount_on_slip": slip_amount,
            "claimed_advance_amount": claimed_advance_amount,
            "claimed_adjustment_reason": (
                extracted.slip.claimed_adjustment_reason.value
            ),
            "handwritten_note": extracted.slip.handwritten_note,
            "extracted_txn_ref": transaction_ref,
            "extracted_json": extracted_json,
            "ocr_confidence": extracted.ocr_confidence,
        },
        {
            "order_id": order["id"] if order else None,
            "tracking_code": order_code or extracted.order_ref or "UNKNOWN",
            "slip_type": extracted.slip.slip_type.value,
            "expected_amount": result.expected_amount,
            "slip_amount": result.slip_amount,
            "discrepancy_amount": result.discrepancy_amount,
            "claimed_adjustment_reason": (
                extracted.slip.claimed_adjustment_reason.value
            ),
            "claimed_matches_gap": result.claimed_matches_gap,
            "has_handwritten_edit": extracted.slip.has_handwritten_edit,
            "duplicate_of_intake_id": result.duplicate_of_intake_id,
            "mismatch_type": result.mismatch_type.value,
            "ai_headline_bn": (
                follow_up_draft.headline_bn if follow_up_draft else None
            ),
            "ai_reason_bn": follow_up_draft.reason_bn if follow_up_draft else None,
            "merchant_followup_bn": (
                follow_up_draft.merchant_followup_bn if follow_up_draft else None
            ),
            "rider_followup_bn": (
                follow_up_draft.rider_followup_bn if follow_up_draft else None
            ),
        },
    )

    return AnalyzeResponse(
        case_id=persisted["case_id"],
        intake_id=persisted["intake_id"],
        extracted=extracted,
        slip_type=extracted.slip.slip_type,
        mismatch_type=result.mismatch_type,
        expected_amount=result.expected_amount,
        slip_amount=result.slip_amount,
        discrepancy_amount=result.discrepancy_amount,
        claimed_matches_gap=result.claimed_matches_gap,
        duplicate_of_intake_id=result.duplicate_of_intake_id,
        needs_followup=result.needs_followup,
        manager_summary=(
            follow_up_draft.reason_bn if follow_up_draft else "অর্ডারের পরিমাণ মিলেছে।"
        ),
        rider_message=(follow_up_draft.rider_followup_bn if follow_up_draft else None),
        merchant_message=(
            follow_up_draft.merchant_followup_bn if follow_up_draft else None
        ),
        follow_up_draft=follow_up_draft,
    )
