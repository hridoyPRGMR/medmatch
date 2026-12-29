from decimal import Decimal

import pytest
from pydantic import ValidationError

from cod_recon_api.intake.reconcile import (
    ClaimedAdjustmentReason,
    SlipType,
)
from cod_recon_api.intake.schemas import (
    AnalyzeRequest,
    ExtractedIntake,
    IntakeExtraction,
    ResolveCaseRequest,
    parse_bdt_amount,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("৳১,৮৫০", Decimal(1850)),
        ("1850.50", Decimal("1850.50")),
        ("(300)", Decimal(-300)),
        (1850, Decimal(1850)),
        (None, None),
        ("", None),
        ("unknown", None),
    ],
)
def test_parse_bdt_amount(raw, expected: Decimal | None) -> None:
    assert parse_bdt_amount(raw) == expected


def test_extracted_intake_parses_bangla_slip_amount() -> None:
    result = ExtractedIntake.model_validate(
        {"order_code": "#৪০২", "slip_amount": "৳১,৫৫০"}
    )
    assert result.slip_amount == Decimal(1550)


def test_v2_extraction_preserves_wire_money_as_text_and_parses_enums() -> None:
    result = IntakeExtraction.model_validate(
        {
            "order_ref": "#৪০২",
            "slip": {
                "slip_type": "ANNOTATED_CHALLAN",
                "amount_collected_bdt": "৳১,৫৫০",
                "claimed_advance_bdt": "৩০০",
                "claimed_adjustment_reason": "ADVANCE_PAID",
            },
        }
    )
    assert result.order_ref == "#৪০২"
    assert result.slip.slip_type == SlipType.ANNOTATED_CHALLAN
    assert result.slip.claimed_adjustment_reason == (
        ClaimedAdjustmentReason.ADVANCE_PAID
    )
    assert result.slip.amount_collected_bdt == "৳১,৫৫০"
    assert parse_bdt_amount(result.slip.amount_collected_bdt) == Decimal(1550)


def test_analyze_request_accepts_image_without_message() -> None:
    png_1x1 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j8ioAAAAASUVORK5CYII="
    result = AnalyzeRequest(
        image_base64=png_1x1,
        mime_type="image/png",
        order_code_hint="402",
    )
    assert result.message is None
    assert result.order_code_hint == "402"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"order_code_hint": "   "},
        {"image_base64": "not base64", "mime_type": "image/jpeg"},
        {"image_base64": "aGVsbG8="},
        {"image_base64": "aGVsbG8=", "mime_type": "image/jpeg"},
    ],
)
def test_analyze_request_rejects_missing_or_invalid_evidence(payload) -> None:
    with pytest.raises(ValidationError):
        AnalyzeRequest.model_validate(payload)


def test_verified_adjustment_requires_explicit_verification() -> None:
    with pytest.raises(ValidationError):
        ResolveCaseRequest(
            status="RESOLVED",
            verified_adjustment_amount=Decimal(300),
        )
