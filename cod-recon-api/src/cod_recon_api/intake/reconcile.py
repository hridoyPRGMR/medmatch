import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
ADDRESS_RISK_FLAGS = {
    "INCOMPLETE_ADDRESS",
    "MISSING_PHONE",
    "NO_HOUSE_NUMBER",
}


class MismatchType(StrEnum):
    MATCHED = "MATCHED"
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    DUPLICATE_TXN_REF = "DUPLICATE_TXN_REF"
    MANUAL_CHECK_NEEDED = "MANUAL_CHECK_NEEDED"
    SHORT_COLLECTION = "SHORT_COLLECTION"
    OVER_COLLECTION = "OVER_COLLECTION"
    CLAIMED_ADVANCE_UNVERIFIED = "CLAIMED_ADVANCE_UNVERIFIED"
    PARTIAL_DELIVERY_PENDING = "PARTIAL_DELIVERY_PENDING"
    DELIVERY_CHARGE_MISMATCH = "DELIVERY_CHARGE_MISMATCH"
    MISSING_SIGNATURE = "MISSING_SIGNATURE"
    HANDWRITTEN_OVERRIDE_MATCH = "HANDWRITTEN_OVERRIDE_MATCH"
    INCOMPLETE_ADDRESS = "INCOMPLETE_ADDRESS"


class SlipType(StrEnum):
    ANNOTATED_CHALLAN = "ANNOTATED_CHALLAN"
    BKASH_SCREENSHOT = "BKASH_SCREENSHOT"
    NAGAD_SCREENSHOT = "NAGAD_SCREENSHOT"
    CASH_COLLECTION_SLIP = "CASH_COLLECTION_SLIP"
    HUB_DEPOSIT_SLIP = "HUB_DEPOSIT_SLIP"
    BANK_RECEIPT = "BANK_RECEIPT"
    UNKNOWN = "UNKNOWN"


class ClaimedAdjustmentReason(StrEnum):
    NONE = "NONE"
    ADVANCE_PAID = "ADVANCE_PAID"
    PARTIAL_DELIVERY = "PARTIAL_DELIVERY"
    ITEM_RETURNED = "ITEM_RETURNED"
    SPOT_DISCOUNT = "SPOT_DISCOUNT"
    DELIVERY_CHARGE_DISPUTE = "DELIVERY_CHARGE_DISPUTE"
    CASH_OUT_FEE_DEDUCTION = "CASH_OUT_FEE_DEDUCTION"
    COUNTING_ERROR = "COUNTING_ERROR"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ReconciliationResult:
    mismatch_type: MismatchType
    expected_amount: Decimal | None
    slip_amount: Decimal | None
    discrepancy_amount: Decimal | None
    needs_followup: bool
    claimed_matches_gap: bool | None = None
    duplicate_of_intake_id: int | None = None


def normalize_order_code(raw: str | None) -> str | None:
    """Convert raw order refs like '#৪০২' or 'ORD-402' to '402'."""
    if not raw:
        return None

    converted = raw.translate(BANGLA_DIGITS).strip().upper().lstrip("# ")
    without_prefix = re.sub(r"^(ORDER|ORD)\s*", "", converted)
    cleaned = re.sub(r"[^A-Z0-9]", "", without_prefix)
    return cleaned or None


def evaluate_reconciliation(
    expected_amount: Decimal | None,
    slip_amount: Decimal | None,
    has_signature: bool | None = True,
    risk_flags: list[str] | None = None,
    *,
    claimed_adjustment_reason: ClaimedAdjustmentReason = ClaimedAdjustmentReason.NONE,
    claimed_advance_amount: Decimal | None = None,
    delivery_charge: Decimal | None = None,
    has_handwritten_edit: bool | None = False,
    duplicate_of_intake_id: int | None = None,
) -> ReconciliationResult:
    """Compute exact BDT discrepancy and classify the reconciliation case."""
    if expected_amount is None:
        return ReconciliationResult(
            mismatch_type=MismatchType.ORDER_NOT_FOUND,
            expected_amount=None,
            slip_amount=slip_amount,
            discrepancy_amount=None,
            needs_followup=True,
        )

    if duplicate_of_intake_id is not None:
        return ReconciliationResult(
            mismatch_type=MismatchType.DUPLICATE_TXN_REF,
            expected_amount=expected_amount,
            slip_amount=slip_amount,
            discrepancy_amount=(
                expected_amount - slip_amount if slip_amount is not None else None
            ),
            needs_followup=True,
            duplicate_of_intake_id=duplicate_of_intake_id,
        )

    if slip_amount is None:
        return ReconciliationResult(
            mismatch_type=MismatchType.MANUAL_CHECK_NEEDED,
            expected_amount=expected_amount,
            slip_amount=None,
            discrepancy_amount=None,
            needs_followup=True,
        )

    discrepancy = expected_amount - slip_amount
    flags = set(risk_flags or [])
    claimed_matches_gap = (
        claimed_advance_amount == discrepancy
        if discrepancy > Decimal(0) and claimed_advance_amount is not None
        else None
    )

    if discrepancy < Decimal(0):
        mismatch_type = MismatchType.OVER_COLLECTION
    elif (
        discrepancy > Decimal(0)
        and claimed_adjustment_reason == ClaimedAdjustmentReason.ADVANCE_PAID
    ):
        mismatch_type = MismatchType.CLAIMED_ADVANCE_UNVERIFIED
    elif discrepancy > Decimal(0) and claimed_adjustment_reason in {
        ClaimedAdjustmentReason.PARTIAL_DELIVERY,
        ClaimedAdjustmentReason.ITEM_RETURNED,
        ClaimedAdjustmentReason.SPOT_DISCOUNT,
    }:
        mismatch_type = MismatchType.PARTIAL_DELIVERY_PENDING
    elif discrepancy > Decimal(0) and (
        claimed_adjustment_reason == ClaimedAdjustmentReason.DELIVERY_CHARGE_DISPUTE
        or (delivery_charge is not None and discrepancy == delivery_charge)
    ):
        mismatch_type = MismatchType.DELIVERY_CHARGE_MISMATCH
    elif discrepancy > Decimal(0):
        mismatch_type = MismatchType.SHORT_COLLECTION
    elif has_signature is False:
        mismatch_type = MismatchType.MISSING_SIGNATURE
    elif has_handwritten_edit is True:
        mismatch_type = MismatchType.HANDWRITTEN_OVERRIDE_MATCH
    elif flags & ADDRESS_RISK_FLAGS:
        mismatch_type = MismatchType.INCOMPLETE_ADDRESS
    else:
        mismatch_type = MismatchType.MATCHED

    return ReconciliationResult(
        mismatch_type=mismatch_type,
        expected_amount=expected_amount,
        slip_amount=slip_amount,
        discrepancy_amount=discrepancy,
        needs_followup=mismatch_type != MismatchType.MATCHED,
        claimed_matches_gap=claimed_matches_gap,
    )
