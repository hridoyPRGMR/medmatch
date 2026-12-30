"""Deterministic PO vs. GRN vs. supplier invoice matching. No AI, no floats."""

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from medmatch_api.invoices.schemas import (
    MAX_AMOUNT,
    ExtractedLine,
    Finding,
    InvoiceExtraction,
    LineVariance,
    normalize_code,
    normalize_invoice_ref,
    parse_amount,
    parse_expiry,
)


class MismatchType(StrEnum):
    """Declared in priority order: the first finding present names the case."""

    DUPLICATE_INVOICE_REF = "DUPLICATE_INVOICE_REF"
    PO_OR_GRN_NOT_FOUND = "PO_OR_GRN_NOT_FOUND"
    MANUAL_CHECK_NEEDED = "MANUAL_CHECK_NEEDED"
    RATE_VARIANCE = "RATE_VARIANCE"
    SHORT_QUANTITY = "SHORT_QUANTITY"
    MISSING_BONUS_UNITS = "MISSING_BONUS_UNITS"
    VAT_OR_DISCOUNT_MISMATCH = "VAT_OR_DISCOUNT_MISMATCH"
    SHORT_EXPIRY_BATCH = "SHORT_EXPIRY_BATCH"
    MATCHED = "MATCHED"


@dataclass(frozen=True)
class PurchaseOrderLine:
    sku: str
    item_name: str
    ordered_qty: Decimal
    bonus_qty: Decimal
    unit_rate: Decimal
    vat_percent: Decimal
    discount_percent: Decimal
    min_expiry_months: int


@dataclass(frozen=True)
class ReceivedLine:
    sku: str
    received_qty: Decimal
    received_bonus_qty: Decimal
    batch_no: str | None
    expiry_date: date | None


@dataclass(frozen=True)
class Procurement:
    """A resolved PO + GRN pair."""

    po_id: int
    po_number: str
    vendor_id: int
    vendor_code: str
    vendor_name: str
    grn_id: int
    grn_number: str
    received_date: date
    po_lines: Sequence[PurchaseOrderLine]
    grn_lines: Sequence[ReceivedLine]


@dataclass(frozen=True)
class MatchResult:
    mismatch_type: MismatchType
    findings: list[Finding]
    line_variances: list[LineVariance]
    expected_total: Decimal | None
    invoiced_total: Decimal | None
    total_variance: Decimal | None

    @property
    def codes(self) -> list[str]:
        present = {finding.code for finding in self.findings}
        return [code.value for code in MismatchType if code.value in present]


CENT = Decimal("0.01")
ZERO = Decimal(0)
HUNDRED = Decimal(100)
# Substrings of uncertain_fields entries that make the money comparison unsafe.
_MONEY_FIELDS = ("total", "rate", "qty", "vat", "discount", "invoice_ref")
_COMPANY_SUFFIXES = {"ltd", "limited", "plc", "pvt", "private", "co", "inc"}


def add_months(day: date, months: int) -> date:
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def line_amount(
    qty: Decimal, rate: Decimal, discount: Decimal, vat: Decimal
) -> Decimal:
    """Discount applies before VAT; rounded once per line, half up."""
    amount = qty * rate * (HUNDRED - discount) / HUNDRED * (HUNDRED + vat) / HUNDRED
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _name_key(value: str | None) -> str:
    words = "".join(c if c.isalnum() else " " for c in (value or "").casefold())
    return "".join(w for w in words.split() if w not in _COMPANY_SUFFIXES)


def vendor_conflicts(invoice: InvoiceExtraction, code: str, name: str) -> bool:
    """True only when the invoice names a vendor and nothing matches the PO's."""
    printed_name = _name_key(invoice.vendor_name)
    printed_ref = normalize_code(invoice.vendor_ref)
    if not printed_name and not printed_ref:
        return False
    expected = _name_key(name)
    if printed_ref == normalize_code(code):
        return False
    return not (printed_name and (printed_name in expected or expected in printed_name))


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _extraction_findings(
    invoice: InvoiceExtraction, min_confidence: float
) -> list[Finding]:
    code = MismatchType.MANUAL_CHECK_NEEDED
    findings = []

    def add(detail: str) -> None:
        findings.append(Finding(code=code, detail=detail))

    if parse_amount(invoice.total_amount) is None:
        add("Invoice total is missing or unreadable")
    if normalize_invoice_ref(invoice.invoice_ref) is None:
        add("Invoice reference is missing or unreadable")
    if not invoice.lines:
        add("No line items could be read")
    if invoice.ocr_confidence is not None and invoice.ocr_confidence < min_confidence:
        add("Extraction confidence is below the review threshold")
    unsafe = [
        name
        for name in invoice.uncertain_fields
        if any(part in name.lower() for part in _MONEY_FIELDS)
    ]
    if unsafe:
        add(f"Uncertain fields: {', '.join(unsafe)}")
    return findings


def _sum(values: list[Decimal | None]) -> Decimal | None:
    """Sum that stays unknown if any part is unknown."""
    if any(value is None for value in values):
        return None
    return sum(values, ZERO)


def _match_line(
    po: PurchaseOrderLine,
    received: list[ReceivedLine],
    billed: list[ExtractedLine],
    received_date: date,
    uncertain: str,
) -> tuple[list[Finding], LineVariance]:
    findings: list[Finding] = []

    def add(code: MismatchType, detail: str, **values) -> None:
        findings.append(Finding(code=code, detail=detail, sku=po.sku, **values))

    received_qty = sum((line.received_qty for line in received), ZERO)
    received_bonus = sum((line.received_bonus_qty for line in received), ZERO)
    quantities: list[Decimal | None] = []
    bonuses: list[Decimal | None] = []
    amounts: list[Decimal | None] = []
    billed_rate: Decimal | None = None

    for line in billed:
        qty = parse_amount(line.qty)
        rate = parse_amount(line.unit_rate)
        quantities.append(qty)
        if qty is None:
            add(MismatchType.MANUAL_CHECK_NEEDED, "Line quantity is unreadable")
        if rate is None:
            add(MismatchType.MANUAL_CHECK_NEEDED, "Line unit rate is unreadable")
        elif rate != po.unit_rate:
            billed_rate = rate
            add(
                MismatchType.RATE_VARIANCE,
                "Invoiced unit rate differs from the PO",
                expected=_text(po.unit_rate),
                actual=_text(rate),
            )
        elif billed_rate is None:
            billed_rate = rate

        # A blank bonus/VAT/discount means none was given; unreadable is None.
        def optional(value: str | None, field: str) -> Decimal | None:
            if value is None or not value.strip():
                return None if field in uncertain else ZERO
            parsed = parse_amount(value)
            if parsed is None:
                add(MismatchType.MANUAL_CHECK_NEEDED, f"Line {field} is unreadable")
            return parsed

        bonuses.append(optional(line.bonus_qty, "bonus"))
        vat = optional(line.vat_percent, "vat")
        discount = optional(line.discount_percent, "discount")
        for label, actual, expected in (
            ("VAT", vat, po.vat_percent),
            ("Discount", discount, po.discount_percent),
        ):
            if actual is not None and actual != expected:
                add(
                    MismatchType.VAT_OR_DISCOUNT_MISMATCH,
                    f"{label} percent differs from the PO",
                    expected=_text(expected),
                    actual=_text(actual),
                )
        if None in (qty, rate, vat, discount):
            amounts.append(None)
        else:
            amounts.append(line_amount(qty, rate, discount, vat))

    invoiced_qty = _sum(quantities) if billed else ZERO
    invoiced_bonus = _sum(bonuses) if billed else None
    if invoiced_qty is not None and invoiced_qty > received_qty:
        add(
            MismatchType.SHORT_QUANTITY,
            "Invoiced quantity exceeds goods received",
            expected=_text(received_qty),
            actual=_text(invoiced_qty),
        )
    if received_qty < po.ordered_qty:
        add(
            MismatchType.SHORT_QUANTITY,
            "Goods received are short of the PO quantity",
            expected=_text(po.ordered_qty),
            actual=_text(received_qty),
        )
    if po.bonus_qty > ZERO:
        for label, actual in (
            ("Received", received_bonus),
            ("Invoiced", invoiced_bonus),
        ):
            if actual is not None and actual < po.bonus_qty:
                add(
                    MismatchType.MISSING_BONUS_UNITS,
                    f"{label} bonus units are below the PO bonus",
                    expected=_text(po.bonus_qty),
                    actual=_text(actual),
                )

    if po.min_expiry_months:
        threshold = add_months(received_date, po.min_expiry_months)
        batches = [(line.batch_no, line.expiry_date) for line in received]
        for line in billed:
            expiry = parse_expiry(line.expiry_date)
            if expiry is None and line.expiry_date:
                add(MismatchType.MANUAL_CHECK_NEEDED, "Expiry date is unreadable")
            batches.append((line.batch_no, expiry))
        flagged: set[tuple[str | None, date]] = set()
        for batch_no, expiry in batches:
            key = (normalize_code(batch_no), expiry)
            if expiry is None or expiry >= threshold or key in flagged:
                continue
            flagged.add(key)
            add(
                MismatchType.SHORT_EXPIRY_BATCH,
                f"Expiry is inside the {po.min_expiry_months}-month minimum",
                batch_no=batch_no,
                expected=threshold.isoformat(),
                actual=expiry.isoformat(),
            )

    # Pay only for what was both ordered and received.
    expected_amount = line_amount(
        min(po.ordered_qty, received_qty),
        po.unit_rate,
        po.discount_percent,
        po.vat_percent,
    )
    invoiced_amount = _sum(amounts) if billed else ZERO
    variance = LineVariance(
        sku=po.sku,
        item_name=po.item_name,
        ordered_qty=po.ordered_qty,
        received_qty=received_qty,
        invoiced_qty=invoiced_qty,
        po_bonus_qty=po.bonus_qty,
        received_bonus_qty=received_bonus,
        invoiced_bonus_qty=invoiced_bonus,
        po_unit_rate=po.unit_rate,
        invoiced_unit_rate=billed_rate,
        expected_amount=expected_amount,
        invoiced_amount=invoiced_amount,
        amount_variance=(
            None if invoiced_amount is None else invoiced_amount - expected_amount
        ),
    )
    return findings, variance


def evaluate_match(
    invoice: InvoiceExtraction,
    procurement: Procurement | None,
    *,
    duplicate: bool = False,
    not_found_reason: str = "Purchase order or goods received note not found",
    total_tolerance: Decimal = Decimal("1.00"),
    min_confidence: float = 0.65,
) -> MatchResult:
    findings = _extraction_findings(invoice, min_confidence)
    line_variances: list[LineVariance] = []
    expected_total = None
    invoiced_total = parse_amount(invoice.total_amount)
    total_variance = None

    if duplicate:
        findings.append(
            Finding(
                code=MismatchType.DUPLICATE_INVOICE_REF,
                detail="This vendor invoice reference was already submitted",
                actual=invoice.invoice_ref,
            )
        )

    if procurement is None:
        findings.append(
            Finding(code=MismatchType.PO_OR_GRN_NOT_FOUND, detail=not_found_reason)
        )
    else:
        if vendor_conflicts(invoice, procurement.vendor_code, procurement.vendor_name):
            findings.append(
                Finding(
                    code=MismatchType.MANUAL_CHECK_NEEDED,
                    detail="Invoice vendor does not match the purchase order vendor",
                    expected=procurement.vendor_name,
                    actual=invoice.vendor_name or invoice.vendor_ref,
                )
            )
        # Map invoice lines to PO lines by SKU, else by exact normalized name.
        by_sku = {normalize_code(p.sku): p.sku for p in procurement.po_lines}
        by_name = {_name_key(p.item_name): p.sku for p in procurement.po_lines}
        billed: dict[str, list[ExtractedLine]] = {}
        for line in invoice.lines:
            sku = by_sku.get(normalize_code(line.sku)) or by_name.get(
                _name_key(line.item_name)
            )
            if sku is None:
                findings.append(
                    Finding(
                        code=MismatchType.MANUAL_CHECK_NEEDED,
                        detail="Invoice line does not match any PO line",
                        sku=line.sku,
                        actual=line.item_name,
                    )
                )
                continue
            billed.setdefault(sku, []).append(line)

        uncertain = " ".join(invoice.uncertain_fields).lower()
        for po_line in procurement.po_lines:
            line_findings, variance = _match_line(
                po_line,
                [g for g in procurement.grn_lines if g.sku == po_line.sku],
                billed.get(po_line.sku, []),
                procurement.received_date,
                uncertain,
            )
            findings.extend(line_findings)
            line_variances.append(variance)

        expected_total = sum((v.expected_amount for v in line_variances), ZERO)
        if invoiced_total is not None:
            total_variance = (invoiced_total - expected_total).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            if abs(total_variance) > MAX_AMOUNT:
                total_variance = None
            # A line finding already explains the gap; otherwise a human must.
            if (
                total_variance is None or abs(total_variance) > total_tolerance
            ) and all(f.code == MismatchType.DUPLICATE_INVOICE_REF for f in findings):
                findings.append(
                    Finding(
                        code=MismatchType.MANUAL_CHECK_NEEDED,
                        detail="Invoice total differs from the expected total",
                        expected=_text(expected_total),
                        actual=_text(invoiced_total),
                    )
                )

    present = {finding.code for finding in findings}
    mismatch = next(
        (code for code in MismatchType if code.value in present), MismatchType.MATCHED
    )
    return MatchResult(
        mismatch_type=mismatch,
        findings=findings,
        line_variances=line_variances,
        expected_total=expected_total,
        invoiced_total=(
            invoiced_total.quantize(CENT, rounding=ROUND_HALF_UP)
            if invoiced_total is not None
            else None
        ),
        total_variance=total_variance,
    )
