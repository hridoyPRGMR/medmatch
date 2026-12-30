"""Wire schemas for Gemini, API DTOs, and deterministic text parsers."""

import calendar
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

JobStatus = Literal["queued", "processing", "completed", "needs_review", "failed"]
CaseStatus = Literal["OPEN", "FOLLOWUP_SENT", "RESOLVED"]

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
MAX_AMOUNT = Decimal("9999999999.99")  # NUMERIC(12,2)
_CURRENCY = re.compile(r"(?i)৳|\bBDT\b|\bTK\.?|\$|%|/-")
_NUMBER = re.compile(r"-?\d+(\.\d+)?")


def parse_amount(value: str | None) -> Decimal | None:
    """Parse a money, quantity, or percent string. Anything ambiguous is None."""
    if value is None:
        return None
    text = _CURRENCY.sub("", str(value).translate(BANGLA_DIGITS))
    text = text.replace(",", "").strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    if not _NUMBER.fullmatch(text):
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    if abs(amount) > MAX_AMOUNT:
        return None
    return -amount if negative else amount


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_expiry(value: str | None) -> date | None:
    """Parse ISO dates or month precision expiry (month precision = month end)."""
    if not value:
        return None
    text = value.translate(BANGLA_DIGITS).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text)
        if match := re.fullmatch(r"(\d{4})[-/](\d{1,2})", text):
            return _month_end(int(match[1]), int(match[2]))
        if match := re.fullmatch(r"(\d{1,2})[-/](\d{4})", text):
            return _month_end(int(match[2]), int(match[1]))
        for pattern in ("%b %Y", "%B %Y", "%b-%Y"):
            try:
                parsed = datetime.strptime(text, pattern)
            except ValueError:
                continue
            return _month_end(parsed.year, parsed.month)
    except ValueError:
        return None
    return None


def normalize_code(value: str | None) -> str | None:
    """Canonical form for invoice refs, PO/GRN numbers and SKUs."""
    if not value:
        return None
    text = unicodedata.normalize("NFKC", value).translate(BANGLA_DIGITS).upper()
    return "".join(char for char in text if char.isalnum()) or None


normalize_invoice_ref = normalize_code


# --- Prompt 1 wire schema: money and quantities stay unconstrained strings. ---


class ExtractedLine(BaseModel):
    sku: str | None = None
    item_name: str | None = None
    qty: str | None = None
    bonus_qty: str | None = None
    unit_rate: str | None = None
    vat_percent: str | None = None
    discount_percent: str | None = None
    batch_no: str | None = None
    expiry_date: str | None = None


class InvoiceExtraction(BaseModel):
    vendor_ref: str | None = None
    vendor_name: str | None = None
    invoice_ref: str | None = None
    po_ref: str | None = None
    grn_ref: str | None = None
    lines: list[ExtractedLine] = Field(default_factory=list)
    total_amount: str | None = None
    ocr_confidence: float | None = None
    uncertain_fields: list[str] = Field(default_factory=list)


# --- Prompt 2 wire schema ---


class DisputeDraft(BaseModel):
    manager_summary: str
    email_subject: str
    email_body: str


# --- API DTOs ---


class Finding(BaseModel):
    code: str
    detail: str
    sku: str | None = None
    batch_no: str | None = None
    expected: str | None = None
    actual: str | None = None


class LineVariance(BaseModel):
    sku: str
    item_name: str
    ordered_qty: Decimal
    received_qty: Decimal
    invoiced_qty: Decimal | None
    po_bonus_qty: Decimal
    received_bonus_qty: Decimal
    invoiced_bonus_qty: Decimal | None
    po_unit_rate: Decimal
    invoiced_unit_rate: Decimal | None
    expected_amount: Decimal
    invoiced_amount: Decimal | None
    amount_variance: Decimal | None


class MatchOutcome(BaseModel):
    case_id: int
    invoice_id: int
    mismatch_type: str
    review_flags: list[str]
    duplicate_of_invoice_id: int | None
    expected_total: Decimal | None
    invoiced_total: Decimal | None
    total_variance: Decimal | None
    findings: list[Finding]
    line_variances: list[LineVariance]
    manager_summary: str | None
    dispute_email_subject: str | None
    dispute_email_body: str | None


class JobAccepted(BaseModel):
    invoice_id: int
    job_id: UUID
    status: JobStatus


class JobDetail(BaseModel):
    invoice_id: int
    job_id: UUID
    status: JobStatus
    attempts: int
    max_attempts: int
    next_run_at: datetime | None
    error: str | None
    result: MatchOutcome | None


class CaseSummary(BaseModel):
    id: int
    vendor_invoice_id: int
    vendor_name: str | None
    raw_invoice_ref: str | None
    po_number: str | None
    grn_number: str | None
    mismatch_type: str
    review_flags: list[str]
    expected_total: Decimal | None
    invoiced_total: Decimal | None
    total_variance: Decimal | None
    status: CaseStatus
    created_at: datetime


class CaseDetail(CaseSummary):
    po_id: int | None
    grn_id: int | None
    duplicate_of_invoice_id: int | None
    duplicate_case_id: int | None
    findings: list[Finding]
    line_variances: list[LineVariance]
    manager_summary: str | None
    dispute_email_subject: str | None
    dispute_email_body: str | None
    resolution_note: str | None
    resolved_at: datetime | None
    mime_type: str | None
    has_document: bool
    extracted_json: dict | None


class ResolveCaseRequest(BaseModel):
    status: Literal["FOLLOWUP_SENT", "RESOLVED"]
    resolution_note: str | None = Field(default=None, max_length=2000)


# --- Test-your-own-invoice DTOs (nothing here is persisted) ---

MAX_TEST_LINES = 100
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]


class PoLineDraft(BaseModel):
    """A generated PO line. None means the user still has to fill it in."""

    sku: str
    item_name: str
    ordered_qty: str | None
    bonus_qty: str | None
    unit_rate: str | None
    vat_percent: str | None
    discount_percent: str | None
    min_expiry_months: int


class GrnLineDraft(BaseModel):
    sku: str
    received_qty: str | None
    received_bonus_qty: str | None
    batch_no: str | None
    expiry_date: date | None


class PoLineIn(BaseModel):
    sku: str = Field(max_length=200)
    item_name: str = Field(max_length=500)
    ordered_qty: Money
    bonus_qty: Money
    unit_rate: Money
    vat_percent: Percent
    discount_percent: Percent
    min_expiry_months: int = Field(ge=0, le=120)


class GrnLineIn(BaseModel):
    sku: str = Field(max_length=200)
    received_qty: Money
    received_bonus_qty: Money
    batch_no: str | None = Field(default=None, max_length=200)
    expiry_date: date | None = None


def _limit_lines(invoice: InvoiceExtraction) -> InvoiceExtraction:
    if len(invoice.lines) > MAX_TEST_LINES:
        raise ValueError(f"At most {MAX_TEST_LINES} invoice lines can be tested")
    return invoice


TestInvoice = Annotated[InvoiceExtraction, AfterValidator(_limit_lines)]
# Keeps month arithmetic well inside the calendar's range.
TestDate = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))]


class ScenarioRequest(BaseModel):
    invoice: TestInvoice
    scenario: Literal[
        "match",
        "overcharged",
        "short_delivery",
        "missing_bonus",
        "missing_discount",
        "short_expiry",
        "duplicate",
    ]
    received_date: TestDate


class ScenarioResult(BaseModel):
    invoice: InvoiceExtraction
    po_lines: list[PoLineDraft]
    grn_lines: list[GrnLineDraft]
    received_date: date
    simulate_duplicate: bool
    changes: list[str]


class TestMatchRequest(BaseModel):
    invoice: TestInvoice
    po_lines: list[PoLineIn] = Field(min_length=1, max_length=MAX_TEST_LINES)
    grn_lines: list[GrnLineIn] = Field(max_length=MAX_TEST_LINES)
    received_date: TestDate
    simulate_duplicate: bool = False


class TestMatchResult(BaseModel):
    mismatch_type: str
    review_flags: list[str]
    expected_total: Decimal | None
    invoiced_total: Decimal | None
    total_variance: Decimal | None
    findings: list[Finding]
    line_variances: list[LineVariance]
    manager_summary: str | None
    dispute_email_subject: str | None
    dispute_email_body: str | None
