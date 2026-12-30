import json
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from medmatch_api.invoices.files import detect_mime_type
from medmatch_api.invoices.schemas import (
    InvoiceExtraction,
    ResolveCaseRequest,
    normalize_invoice_ref,
    parse_amount,
    parse_expiry,
)


@pytest.mark.parametrize(
    "raw",
    ["INV-001/26", " inv 001 26 ", "Inv#001.26", "ＩＮＶ００１２６", "INV-০০১/২৬"],
)
def test_invoice_ref_normalization(raw) -> None:
    assert normalize_invoice_ref(raw) == "INV00126"


@pytest.mark.parametrize("raw", [None, "", " - / "])
def test_blank_invoice_ref_is_none(raw) -> None:
    assert normalize_invoice_ref(raw) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1,352.40", Decimal("1352.40")),
        ("৳ ১,৩৫২.৪০", Decimal("1352.40")),
        ("Tk. 500/-", Decimal(500)),
        ("BDT 0.10", Decimal("0.10")),
        ("12.5%", Decimal("12.5")),
        ("(25.00)", Decimal("-25.00")),
        (None, None),
        ("", None),
        ("12.3.4", None),
        ("1?50", None),
        ("10 strips", None),
        ("99999999999", None),
    ],
)
def test_amount_parsing_never_guesses(raw, expected) -> None:
    assert parse_amount(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2028-11-05", date(2028, 11, 5)),
        ("2028-02", date(2028, 2, 29)),
        ("11/2028", date(2028, 11, 30)),
        ("Nov 2028", date(2028, 11, 30)),
        ("05/06/2028", None),
        ("2028-13", None),
    ],
)
def test_expiry_parsing(raw, expected) -> None:
    assert parse_expiry(raw) == expected


def test_wire_schema_keeps_money_as_unconstrained_nullable_strings() -> None:
    schema = InvoiceExtraction.model_json_schema()
    line = schema["$defs"]["ExtractedLine"]["properties"]

    for field in ("qty", "bonus_qty", "unit_rate", "vat_percent", "discount_percent"):
        assert line[field]["anyOf"] == [{"type": "string"}, {"type": "null"}]
    for keyword in ("pattern", "minimum", "maximum", "minLength", "maxLength"):
        assert keyword not in json.dumps(schema)


def test_resolve_request_only_allows_forward_statuses() -> None:
    with pytest.raises(ValidationError):
        ResolveCaseRequest(status="OPEN")


def test_mime_type_is_sniffed_from_content() -> None:
    assert detect_mime_type(b"%PDF-1.7") == "application/pdf"
    assert detect_mime_type(b"\x89PNG\r\n\x1a\n") == "image/png"
    assert detect_mime_type(b"<html>") is None
