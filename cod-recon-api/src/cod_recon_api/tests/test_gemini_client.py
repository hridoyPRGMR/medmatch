from decimal import Decimal

from cod_recon_api.intake.gemini_client import GeminiIntakeClient
from cod_recon_api.intake.schemas import parse_bdt_amount


def test_fallback_extracts_bangla_order_ref_and_currency_amount() -> None:
    extracted = GeminiIntakeClient._fallback("Order #৪০২, collected ৳১,৫৫০", None)
    assert extracted.order_ref == "402"
    assert parse_bdt_amount(extracted.slip.amount_collected_bdt) == Decimal(1550)


def test_fallback_draft_uses_audit_tone_for_duplicate_transaction() -> None:
    draft = GeminiIntakeClient._fallback_draft(
        {"tracking_code": "405", "mismatch_type": "DUPLICATE_TXN_REF"}
    )
    assert draft.tone == "AUDIT_ALERT"
    assert "TxnID" in draft.recommended_action_bn


def test_fallback_does_not_guess_between_multiple_money_amounts() -> None:
    extracted = GeminiIntakeClient._fallback(
        "Order #402 expected ৳1,850, collected ৳1,550", None
    )
    assert extracted.slip.amount_collected_bdt is None
    assert "slip.amount_collected_bdt" in extracted.uncertain_fields
