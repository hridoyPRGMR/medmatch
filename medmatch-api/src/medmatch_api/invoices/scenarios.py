"""Build a test PO and GRN from an extracted invoice, with one planted problem.

This is demo data only: it shows how the rules react, not whether the invoice
is correct.
"""

from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Literal

from medmatch_api.invoices.match import CENT, add_months
from medmatch_api.invoices.schemas import (
    ExtractedLine,
    GrnLineDraft,
    InvoiceExtraction,
    PoLineDraft,
    ScenarioResult,
    normalize_code,
    parse_amount,
    parse_expiry,
)

Scenario = Literal[
    "match",
    "overcharged",
    "short_delivery",
    "missing_bonus",
    "missing_discount",
    "short_expiry",
    "duplicate",
]


def _amount(value: str | None, *, blank: str | None = None) -> Decimal | None:
    """Unreadable stays None; an empty optional field takes `blank`."""
    if value is None or not value.strip():
        return None if blank is None else Decimal(blank)
    parsed = parse_amount(value)
    return None if parsed is None or parsed < 0 else parsed


def _text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def _percent(value: str | None) -> Decimal | None:
    """Empty means 0. Above 100 is not a percentage, so it is left to the user."""
    amount = _amount(value, blank="0")
    return None if amount is None or amount > 100 else amount


def _total(values: list[Decimal | None]) -> Decimal | None:
    return None if any(v is None for v in values) else sum(values, Decimal(0))


def _with_skus(invoice: InvoiceExtraction) -> InvoiceExtraction:
    """Give every line a SKU so it maps to the generated PO line."""
    lines = []
    named: dict[str, str] = {}
    for number, line in enumerate(invoice.lines, start=1):
        sku = line.sku if normalize_code(line.sku) else None
        if sku is None:
            key = (line.item_name or "").strip().casefold() or str(number)
            sku = named.setdefault(key, f"LINE-{number}")
        lines.append(line.model_copy(update={"sku": sku}))
    return invoice.model_copy(update={"lines": lines})


def build_scenario(
    invoice: InvoiceExtraction, scenario: Scenario, received_date: date
) -> ScenarioResult:
    invoice = _with_skus(invoice)
    groups: dict[str, list[ExtractedLine]] = {}
    for line in invoice.lines:
        groups.setdefault(normalize_code(line.sku), []).append(line)

    po_lines: list[PoLineDraft] = []
    grn_lines: list[GrnLineDraft] = []
    for lines in groups.values():
        first = lines[0]
        qty = _text(_total([_amount(line.qty) for line in lines]))
        po_lines.append(
            PoLineDraft(
                sku=first.sku,
                item_name=first.item_name or first.sku,
                ordered_qty=qty,
                bonus_qty=_text(
                    _total([_amount(ln.bonus_qty, blank="0") for ln in lines])
                ),
                unit_rate=_text(_amount(first.unit_rate)),
                vat_percent=_text(_percent(first.vat_percent)),
                discount_percent=_text(_percent(first.discount_percent)),
                min_expiry_months=0,
            )
        )
        for line in lines:
            expiry = parse_expiry(line.expiry_date)
            grn_lines.append(
                GrnLineDraft(
                    sku=first.sku,
                    received_qty=_text(_amount(line.qty)),
                    received_bonus_qty=_text(_amount(line.bonus_qty, blank="0")),
                    batch_no=line.batch_no,
                    expiry_date=expiry,
                )
            )

    changes = _plant(scenario, po_lines, grn_lines, received_date)
    if any(None in (po.vat_percent, po.discount_percent) for po in po_lines):
        changes.append(
            "Some VAT or discount values were unreadable or above 100%, so they "
            "are blank. Enter the percentage that was agreed."
        )
    return ScenarioResult(
        invoice=invoice,
        po_lines=po_lines,
        grn_lines=grn_lines,
        received_date=received_date,
        simulate_duplicate=scenario == "duplicate",
        changes=changes,
    )


def _plant(
    scenario: Scenario,
    po_lines: list[PoLineDraft],
    grn_lines: list[GrnLineDraft],
    received_date: date,
) -> list[str]:
    """Edit the drafts in place and say what was changed."""
    if scenario == "match":
        return ["The test PO and GRN copy your invoice exactly."]
    if scenario == "duplicate":
        return ["Your invoice is treated as if this reference was already billed."]
    impossible = ["The invoice lacks a readable value for this test. Edit by hand."]

    if scenario == "overcharged":
        for po in po_lines:
            rate = parse_amount(po.unit_rate)
            if rate and rate > 0:
                lower = (rate * Decimal("0.9")).quantize(CENT, rounding=ROUND_DOWN)
                po.unit_rate = str(lower)
                return [f"{po.item_name}: PO rate lowered from {rate} to {lower}."]

    if scenario == "short_delivery":
        for grn in grn_lines:
            qty = parse_amount(grn.received_qty)
            if qty and qty > 0:
                step = Decimal(1) if qty == qty.to_integral_value() else CENT
                less = (qty * Decimal("0.8")).quantize(step, rounding=ROUND_DOWN)
                grn.received_qty = _text(less)
                return [f"{grn.sku}: GRN shows {less} received, invoice bills {qty}."]

    if scenario == "missing_bonus":
        for po in po_lines:
            qty = parse_amount(po.ordered_qty)
            bonus = parse_amount(po.bonus_qty)
            if qty and bonus is not None:
                extra = max(Decimal(1), (qty / 10).quantize(Decimal(1)))
                po.bonus_qty = _text(bonus + extra)
                return [f"{po.item_name}: PO promises {bonus + extra} bonus units."]

    if scenario == "missing_discount":
        for po in po_lines:
            discount = parse_amount(po.discount_percent)
            if discount is not None and discount < 100:
                agreed = min(Decimal(100), discount + 5)
                po.discount_percent = _text(agreed)
                return [f"{po.item_name}: PO agrees {agreed}% discount."]

    if scenario == "short_expiry":
        note = []
        dated = [g for g in grn_lines if g.expiry_date]
        if dated:
            grn = dated[0]
        elif grn_lines:
            grn = grn_lines[0]
            grn.expiry_date = add_months(received_date, 2)
            note = ["The invoice has no expiry date, so a test date was added."]
        else:
            return impossible
        po = next(p for p in po_lines if p.sku == grn.sku)
        months = 1
        while add_months(received_date, months) <= grn.expiry_date:
            months += 1
        po.min_expiry_months = months
        return [
            *note,
            f"{po.item_name}: PO requires {months} months of shelf life.",
        ]

    return impossible
