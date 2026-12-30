"""Write one mock supplier invoice PDF per seeded scenario (stdlib only).

Run from medmatch-api:  uv run python scripts/make_sample_invoices.py
"""

import json
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "public" / "sample_invoices"

PDD = "Padma Demo Pharma Distributors"
MDS = "Meghna Demo Diagnostics Supply"
JRS = "Jamuna Demo Reagents and Surgicals"

# Line: sku, item, qty, bonus, rate, discount%, VAT%, batch, expiry
SAMPLES = {
    "clean_match": {
        "vendor": PDD,
        "invoice_ref": "PDD/INV-0701",
        "po": "PO-2026-001",
        "total": "4,141.15",
        "lines": [
            ["PCM-500", "Paracetamol 500mg tablet strip", "100", "10", "12.00",
             "2", "15", "PCM2611", "2028-11"],
            ["OMP-20", "Omeprazole 20mg capsule strip", "50", "0", "48.50",
             "0", "15", "OMP2610", "2028-10"],
        ],
    },
    "rate_variance": {
        "vendor": PDD,
        "invoice_ref": "PDD/INV-0702",
        "po": "PO-2026-002",
        "total": "34,960.00",
        "lines": [
            ["CEF-1G", "Ceftriaxone 1g injection vial", "200", "0", "152.00",
             "0", "15", "CEF2609", "2028-09"],
        ],
    },
    "short_quantity": {
        "vendor": MDS,
        "invoice_ref": "MDS-2026-0311",
        "po": "PO-2026-003",
        "total": "38,850.00",
        "lines": [
            ["GLU-KIT", "Glucose reagent kit 4x100ml", "20", "0", "1850.00",
             "0", "5", "GLU2608", "2027-12"],
        ],
    },
    "missing_bonus": {
        "vendor": PDD,
        "invoice_ref": "PDD/INV-0704",
        "po": "PO-2026-004",
        "total": "12,650.00",
        "lines": [
            ["AZI-500", "Azithromycin 500mg tablet strip", "100", "12", "110.00",
             "0", "15", "AZI2611", "2028-11"],
        ],
    },
    "vat_discount_mismatch": {
        "vendor": JRS,
        "invoice_ref": "JRS-INV-5505",
        "po": "PO-2026-005",
        "total": "21,390.00",
        "lines": [
            ["NS-500", "Normal saline 0.9% 500ml bag", "300", "0", "62.00",
             "0", "15", "NS2611", "2028-11"],
        ],
    },
    "short_expiry": {
        "vendor": MDS,
        "invoice_ref": "MDS-2026-0316",
        "po": "PO-2026-006",
        "total": "33,600.00",
        "lines": [
            ["CBC-DIL", "CBC analyzer diluent 20L", "10", "0", "3200.00",
             "0", "5", "CBC2604", "2027-04"],
        ],
    },
    "duplicate_ref": {
        "vendor": PDD,
        "invoice_ref": "PDD/INV-0700",
        "po": "PO-2026-007",
        "total": "16,800.00",
        "lines": [
            ["INS-R", "Regular insulin 100IU/ml vial", "40", "0", "420.00",
             "0", "0", "INS2611", "2028-05"],
        ],
    },
}  # fmt: skip

COLUMNS = (40, 95, 300, 335, 372, 425, 460, 492, 545)
HEADERS = (
    "SKU", "Item", "Qty", "Bonus", "Rate", "Disc%", "VAT%", "Batch", "Expiry"
)  # fmt: skip


def text_op(x: int, y: int, size: int, text: str) -> str:
    escaped = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    return f"BT /F1 {size} Tf {x} {y} Td ({escaped}) Tj ET"


def page_content(sample: dict) -> str:
    ops = [
        text_op(40, 800, 16, sample["vendor"]),
        text_op(40, 780, 9, "MOCK DATA FOR SOFTWARE TESTING - NOT A REAL INVOICE"),
        text_op(40, 750, 11, f"Invoice No: {sample['invoice_ref']}"),
        text_op(40, 734, 11, f"PO No: {sample['po']}"),
        text_op(40, 718, 11, "Invoice Date: 2026-12-12     Currency: BDT"),
    ]
    ops += [text_op(x, 690, 8, label) for x, label in zip(COLUMNS, HEADERS)]
    for row, line in enumerate(sample["lines"]):
        y = 672 - row * 18
        for index, (x, value) in enumerate(zip(COLUMNS, line, strict=True)):
            ops.append(text_op(x, y, 7 if index == 1 else 8, value))
    ops.append(text_op(372, 600, 12, f"Total payable: {sample['total']}"))
    return "\n".join(ops)


def build_pdf(content: str) -> bytes:
    stream = content.encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    pdf += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(pdf)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, sample in SAMPLES.items():
        (OUTPUT / f"{name}.pdf").write_bytes(build_pdf(page_content(sample)))
    print(json.dumps(sorted(SAMPLES)))


if __name__ == "__main__":
    main()
