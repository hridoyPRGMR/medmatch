"""Small builders shared by the unit tests."""

from datetime import date
from decimal import Decimal

from medmatch_api.invoices.match import Procurement, PurchaseOrderLine, ReceivedLine
from medmatch_api.invoices.schemas import ExtractedLine, InvoiceExtraction


def po_line(**overrides) -> PurchaseOrderLine:
    values = {
        "sku": "PCM-500",
        "item_name": "Paracetamol 500mg tablet strip",
        "ordered_qty": Decimal(100),
        "bonus_qty": Decimal(10),
        "unit_rate": Decimal("12.00"),
        "vat_percent": Decimal(15),
        "discount_percent": Decimal(2),
        "min_expiry_months": 12,
        **overrides,
    }
    return PurchaseOrderLine(**values)


def grn_line(**overrides) -> ReceivedLine:
    values = {
        "sku": "PCM-500",
        "received_qty": Decimal(100),
        "received_bonus_qty": Decimal(10),
        "batch_no": "B1",
        "expiry_date": date(2028, 11, 30),
        **overrides,
    }
    return ReceivedLine(**values)


def procurement(po_lines=None, grn_lines=None) -> Procurement:
    return Procurement(
        po_id=1,
        po_number="PO-2026-001",
        vendor_id=1,
        vendor_code="PDD",
        vendor_name="Padma Demo Pharma Distributors",
        grn_id=1,
        grn_number="GRN-2026-001",
        received_date=date(2026, 12, 10),
        po_lines=po_lines or [po_line()],
        grn_lines=grn_lines or [grn_line()],
    )


def invoice_line(**overrides) -> ExtractedLine:
    values = {
        "sku": "PCM-500",
        "item_name": "Paracetamol 500mg tablet strip",
        "qty": "100",
        "bonus_qty": "10",
        "unit_rate": "12.00",
        "vat_percent": "15",
        "discount_percent": "2",
        "batch_no": "B1",
        "expiry_date": "2028-11",
        **overrides,
    }
    return ExtractedLine(**values)


def invoice(lines=None, **overrides) -> InvoiceExtraction:
    values = {
        "vendor_name": "Padma Demo Pharma Distributors",
        "invoice_ref": "INV-001",
        "po_ref": "PO-2026-001",
        "lines": lines if lines is not None else [invoice_line()],
        # 100 x 12.00, less 2%, plus 15% VAT
        "total_amount": "1,352.40",
        "ocr_confidence": 0.95,
        **overrides,
    }
    return InvoiceExtraction(**values)
