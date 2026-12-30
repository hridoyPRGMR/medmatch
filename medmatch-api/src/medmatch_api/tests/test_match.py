from datetime import date
from decimal import Decimal

import pytest

from medmatch_api.invoices.match import (
    MismatchType,
    add_months,
    evaluate_match,
    line_amount,
)
from medmatch_api.tests.factories import (
    grn_line,
    invoice,
    invoice_line,
    po_line,
    procurement,
)


def test_clean_match_uses_exact_decimals() -> None:
    result = evaluate_match(invoice(), procurement())

    assert result.mismatch_type == MismatchType.MATCHED
    assert result.findings == []
    assert result.expected_total == Decimal("1352.40")
    assert result.total_variance == Decimal("0.00")
    assert isinstance(result.line_variances[0].expected_amount, Decimal)


def test_line_amount_applies_discount_then_vat_and_rounds_half_up() -> None:
    assert line_amount(Decimal(3), Decimal("0.35"), Decimal(10), Decimal(0)) == Decimal(
        "0.95"
    )
    assert line_amount(Decimal(1), Decimal("0.10"), Decimal(0), Decimal(5)) == Decimal(
        "0.11"
    )


@pytest.mark.parametrize(
    ("line", "total", "expected"),
    [
        ({"unit_rate": "12.01"}, "1353.53", MismatchType.RATE_VARIANCE),
        ({"qty": "101"}, "1365.92", MismatchType.SHORT_QUANTITY),
        ({"bonus_qty": "9"}, "1352.40", MismatchType.MISSING_BONUS_UNITS),
        ({"bonus_qty": None}, "1352.40", MismatchType.MISSING_BONUS_UNITS),
        ({"vat_percent": "17.5"}, "1381.80", MismatchType.VAT_OR_DISCOUNT_MISMATCH),
        (
            {"discount_percent": None},
            "1380.00",
            MismatchType.VAT_OR_DISCOUNT_MISMATCH,
        ),
        ({"expiry_date": "2027-11"}, "1352.40", MismatchType.SHORT_EXPIRY_BATCH),
    ],
)
def test_single_line_rules(line, total, expected) -> None:
    result = evaluate_match(
        invoice([invoice_line(**line)], total_amount=total), procurement()
    )

    assert result.mismatch_type == expected
    assert result.codes == [expected.value]


def test_goods_received_short_of_po_is_short_quantity() -> None:
    result = evaluate_match(
        invoice([invoice_line(qty="80")], total_amount="1081.92"),
        procurement(grn_lines=[grn_line(received_qty=Decimal(80))]),
    )

    assert result.mismatch_type == MismatchType.SHORT_QUANTITY
    assert result.expected_total == Decimal("1081.92")
    assert result.total_variance == Decimal("0.00")


def test_batches_and_repeated_invoice_lines_are_summed() -> None:
    result = evaluate_match(
        invoice(
            [
                invoice_line(qty="60", bonus_qty="6"),
                invoice_line(qty="40", bonus_qty="4", batch_no="B2"),
            ]
        ),
        procurement(
            grn_lines=[
                grn_line(received_qty=Decimal(60), received_bonus_qty=Decimal(6)),
                grn_line(
                    received_qty=Decimal(40),
                    received_bonus_qty=Decimal(4),
                    batch_no="B2",
                ),
            ]
        ),
    )

    assert result.mismatch_type == MismatchType.MATCHED


def test_short_expiry_threshold_counts_from_goods_receipt() -> None:
    on_threshold = grn_line(expiry_date=date(2027, 12, 10))
    inside = grn_line(expiry_date=date(2027, 12, 9))
    bill = invoice([invoice_line(expiry_date=None)])

    assert evaluate_match(bill, procurement(grn_lines=[on_threshold])).codes == []
    assert evaluate_match(bill, procurement(grn_lines=[inside])).codes == [
        "SHORT_EXPIRY_BATCH"
    ]


def test_add_months_clamps_to_month_end() -> None:
    assert add_months(date(2027, 11, 30), 3) == date(2028, 2, 29)


@pytest.mark.parametrize(
    "overrides",
    [
        {"total_amount": None},
        {"total_amount": "13?2.40"},
        {"invoice_ref": None},
        {"ocr_confidence": 0.4},
        {"uncertain_fields": ["total_amount"]},
        {"lines": []},
        {"total_amount": "1400.00"},
        {"vendor_name": "Somebody Else Traders"},
    ],
)
def test_manual_check_needed(overrides) -> None:
    result = evaluate_match(invoice(**overrides), procurement())

    assert result.mismatch_type == MismatchType.MANUAL_CHECK_NEEDED


@pytest.mark.parametrize("field", ["qty", "unit_rate"])
def test_unreadable_line_numbers_are_never_guessed(field) -> None:
    result = evaluate_match(invoice([invoice_line(**{field: None})]), procurement())

    assert result.mismatch_type == MismatchType.MANUAL_CHECK_NEEDED
    assert result.line_variances[0].invoiced_amount is None


def test_uncertain_blank_vat_is_not_treated_as_zero() -> None:
    result = evaluate_match(
        invoice(
            [invoice_line(vat_percent=None)],
            uncertain_fields=["lines[0].vat_percent"],
        ),
        procurement(),
    )

    assert result.codes == ["MANUAL_CHECK_NEEDED"]


def test_rounding_within_tolerance_matches() -> None:
    assert (
        evaluate_match(invoice(total_amount="1353"), procurement()).mismatch_type
        == MismatchType.MATCHED
    )


def test_unmatched_invoice_line_needs_a_human() -> None:
    result = evaluate_match(
        invoice([invoice_line(), invoice_line(sku="XYZ", item_name="Gauze")]),
        procurement(),
    )

    assert result.mismatch_type == MismatchType.MANUAL_CHECK_NEEDED


def test_missing_po_and_duplicate_priority() -> None:
    missing = evaluate_match(invoice(), None)
    duplicate = evaluate_match(invoice(), None, duplicate=True)

    assert missing.mismatch_type == MismatchType.PO_OR_GRN_NOT_FOUND
    assert missing.expected_total is None
    assert duplicate.mismatch_type == MismatchType.DUPLICATE_INVOICE_REF


def test_every_finding_is_kept_under_the_top_priority_type() -> None:
    result = evaluate_match(
        invoice(
            [invoice_line(unit_rate="13.00", bonus_qty="0")], total_amount="1465.10"
        ),
        procurement(po_lines=[po_line()]),
    )

    assert result.mismatch_type == MismatchType.RATE_VARIANCE
    assert result.codes == ["RATE_VARIANCE", "MISSING_BONUS_UNITS"]
    assert result.total_variance == Decimal("112.70")
