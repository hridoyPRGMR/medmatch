from decimal import Decimal

import pytest

from cod_recon_api.intake.reconcile import (
    ClaimedAdjustmentReason,
    MismatchType,
    evaluate_reconciliation,
    normalize_order_code,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("#৪০২", "402"),
        ("order #৪০২", "402"),
        ("#ORD-402", "402"),
        ("ORD-402", "402"),
        ("  ord  # 402 ", "402"),
        ("ORDER-ABC-12", "ABC12"),
        ("০১২০", "0120"),
        ("###", None),
        ("   ", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_order_code(raw: str | None, expected: str | None) -> None:
    assert normalize_order_code(raw) == expected


def test_short_collection() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal("1850.00"),
        slip_amount=Decimal("1550.00"),
    )
    assert result.mismatch_type == MismatchType.SHORT_COLLECTION
    assert result.discrepancy_amount == Decimal("300.00")
    assert result.needs_followup is True


def test_over_collection() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal("1850.00"),
        slip_amount=Decimal("2000.00"),
    )
    assert result.mismatch_type == MismatchType.OVER_COLLECTION
    assert result.discrepancy_amount == Decimal("-150.00")
    assert result.needs_followup is True


def test_exact_match_ignores_non_address_flag() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal("1850.00"),
        slip_amount=Decimal("1850.00"),
        has_signature=True,
        risk_flags=["HOLIDAY_RESTRICTION"],
    )
    assert result.mismatch_type == MismatchType.MATCHED
    assert result.discrepancy_amount == Decimal("0.00")
    assert result.needs_followup is False


def test_missing_signature_when_amount_matches() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal("1850.00"),
        slip_amount=Decimal("1850.00"),
        has_signature=False,
    )
    assert result.mismatch_type == MismatchType.MISSING_SIGNATURE
    assert result.discrepancy_amount == Decimal("0.00")
    assert result.needs_followup is True


def test_incomplete_address_flag() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal("1850.00"),
        slip_amount=Decimal("1850.00"),
        has_signature=True,
        risk_flags=["NO_HOUSE_NUMBER"],
    )
    assert result.mismatch_type == MismatchType.INCOMPLETE_ADDRESS
    assert result.needs_followup is True


def test_unreadable_slip_amount_needs_manual_check() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal("1850.00"),
        slip_amount=None,
    )
    assert result.mismatch_type == MismatchType.MANUAL_CHECK_NEEDED
    assert result.discrepancy_amount is None
    assert result.needs_followup is True


def test_order_not_found() -> None:
    result = evaluate_reconciliation(
        expected_amount=None,
        slip_amount=Decimal("1550.00"),
    )
    assert result.mismatch_type == MismatchType.ORDER_NOT_FOUND
    assert result.discrepancy_amount is None
    assert result.needs_followup is True


def test_claimed_advance_explains_gap_but_is_not_verified() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(1850),
        slip_amount=Decimal(1550),
        claimed_adjustment_reason=ClaimedAdjustmentReason.ADVANCE_PAID,
        claimed_advance_amount=Decimal(300),
    )
    assert result.mismatch_type == MismatchType.CLAIMED_ADVANCE_UNVERIFIED
    assert result.claimed_matches_gap is True
    assert result.needs_followup is True


def test_claimed_advance_gap_match_is_unknown_without_claimed_amount() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(1850),
        slip_amount=Decimal(1550),
        claimed_adjustment_reason=ClaimedAdjustmentReason.ADVANCE_PAID,
    )
    assert result.claimed_matches_gap is None


def test_claim_that_does_not_equal_gap_is_not_confirmed() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(1850),
        slip_amount=Decimal(1550),
        claimed_adjustment_reason=ClaimedAdjustmentReason.ADVANCE_PAID,
        claimed_advance_amount=Decimal(250),
    )
    assert result.mismatch_type == MismatchType.CLAIMED_ADVANCE_UNVERIFIED
    assert result.claimed_matches_gap is False


def test_partial_delivery_claim_is_separate_from_generic_short_collection() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(2400),
        slip_amount=Decimal(1800),
        claimed_adjustment_reason=ClaimedAdjustmentReason.ITEM_RETURNED,
    )
    assert result.mismatch_type == MismatchType.PARTIAL_DELIVERY_PENDING
    assert result.discrepancy_amount == Decimal(600)


def test_delivery_charge_gap_is_flagged_for_verification() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(1270),
        slip_amount=Decimal(1200),
        delivery_charge=Decimal(70),
    )
    assert result.mismatch_type == MismatchType.DELIVERY_CHARGE_MISMATCH


def test_duplicate_transaction_reference_takes_priority_over_missing_amount() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(1850),
        slip_amount=None,
        duplicate_of_intake_id=12,
    )
    assert result.mismatch_type == MismatchType.DUPLICATE_TXN_REF
    assert result.duplicate_of_intake_id == 12
    assert result.discrepancy_amount is None


def test_missing_order_takes_priority_over_duplicate_reference() -> None:
    result = evaluate_reconciliation(
        expected_amount=None,
        slip_amount=Decimal(1550),
        duplicate_of_intake_id=12,
    )
    assert result.mismatch_type == MismatchType.ORDER_NOT_FOUND
    assert result.duplicate_of_intake_id is None


def test_handwritten_match_requires_audit_followup() -> None:
    result = evaluate_reconciliation(
        expected_amount=Decimal(1850),
        slip_amount=Decimal(1850),
        has_handwritten_edit=True,
    )
    assert result.mismatch_type == MismatchType.HANDWRITTEN_OVERRIDE_MATCH
    assert result.needs_followup is True
