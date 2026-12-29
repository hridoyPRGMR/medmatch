import base64
import binascii
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from cod_recon_api.intake.reconcile import (
    ClaimedAdjustmentReason,
    MismatchType,
    SlipType,
)

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def parse_bdt_amount(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))

    text = str(value).translate(BANGLA_DIGITS).strip()
    if not text:
        return None
    text = text.replace("৳", "").replace("BDT", "").replace(",", "").strip()
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").strip()
    text = re.sub(r"[^\d.-]", "", text)
    if not text:
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    return -amount if negative else amount


class ExtractedIntake(BaseModel):
    order_code: str | None = None
    phone: str | None = None
    address: str | None = None
    delivery_window: str | None = None
    slip_amount: Decimal | None = None
    payment_method: str | None = None
    has_signature: bool | None = None
    risk_flags: list[str] = Field(default_factory=list)
    uncertain_fields: list[str] = Field(default_factory=list)

    @field_validator("slip_amount", mode="before")
    @classmethod
    def validate_slip_amount(cls, value: Any) -> Decimal | None:
        return parse_bdt_amount(value)


class AddressExtraction(BaseModel):
    area: str | None = None
    landmark: str | None = None
    house_or_floor: str | None = None
    delivery_window: str | None = None
    special_note: str | None = None
    risk_flags: list[str] = Field(default_factory=list)


class SlipExtraction(BaseModel):
    slip_type: SlipType = SlipType.UNKNOWN
    printed_amount_bdt: str | None = None
    amount_collected_bdt: str | None = None
    claimed_advance_bdt: str | None = None
    has_handwritten_edit: bool | None = None
    crossed_out_text: str | None = None
    handwritten_note: str | None = None
    claimed_adjustment_reason: ClaimedAdjustmentReason = ClaimedAdjustmentReason.NONE
    payment_method: str = "UNKNOWN"
    slip_date: str | None = None
    has_signature: bool | None = None
    txn_ref: str | None = None


class IntakeExtraction(BaseModel):
    order_ref: str | None = None
    address: AddressExtraction = Field(default_factory=AddressExtraction)
    slip: SlipExtraction = Field(default_factory=SlipExtraction)
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain_fields: list[str] = Field(default_factory=list)


class FollowUpDraft(BaseModel):
    headline_bn: str
    tone: Literal["NEUTRAL_VERIFY", "POLITE_FOLLOWUP", "AUDIT_ALERT", "INFO_NOTE"]
    reason_bn: str
    possible_causes_bn: list[str] = Field(default_factory=list)
    rider_followup_bn: str
    merchant_followup_bn: str
    recommended_action_bn: str


class AnalyzeRequest(BaseModel):
    message: str | None = Field(default=None, max_length=20_000)
    order_code_hint: str | None = Field(default=None, max_length=32)
    image_base64: str | None = Field(default=None, max_length=7_000_000)
    mime_type: Literal["image/jpeg", "image/png", "image/webp"] | None = None

    @field_validator("order_code_hint")
    @classmethod
    def normalize_order_code_hint(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @field_validator("image_base64")
    @classmethod
    def validate_image_base64(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("image_base64 must contain valid base64 data") from error
        return value

    @model_validator(mode="after")
    def require_intake_evidence(self) -> "AnalyzeRequest":
        if not (
            (self.message and self.message.strip())
            or self.order_code_hint
            or self.image_base64
        ):
            raise ValueError("Provide an order message, order-code hint, or slip image")
        if self.image_base64 and self.mime_type is None:
            raise ValueError("mime_type is required when an image is provided")
        if self.image_base64:
            image_bytes = base64.b64decode(self.image_base64, validate=True)
            valid_image = {
                "image/jpeg": image_bytes.startswith(b"\xff\xd8\xff"),
                "image/png": image_bytes.startswith(b"\x89PNG\r\n\x1a\n"),
                "image/webp": (
                    len(image_bytes) >= 12
                    and image_bytes.startswith(b"RIFF")
                    and image_bytes[8:12] == b"WEBP"
                ),
            }[self.mime_type]
            if not valid_image:
                raise ValueError("image data does not match mime_type")
        return self


class AnalyzeResponse(BaseModel):
    case_id: int
    intake_id: int
    extracted: IntakeExtraction
    slip_type: SlipType
    mismatch_type: MismatchType
    expected_amount: Decimal | None = None
    slip_amount: Decimal | None = None
    discrepancy_amount: Decimal | None = None
    claimed_matches_gap: bool | None = None
    duplicate_of_intake_id: int | None = None
    needs_followup: bool
    manager_summary: str
    rider_message: str | None = None
    merchant_message: str | None = None
    follow_up_draft: FollowUpDraft | None = None


class ResolveCaseRequest(BaseModel):
    status: Literal["FOLLOWUP_SENT", "RESOLVED"]
    adjustment_verified: bool = False
    verified_adjustment_amount: Decimal = Field(default=Decimal(0), ge=0)
    resolution_note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_verified_adjustment(self) -> "ResolveCaseRequest":
        if self.verified_adjustment_amount > 0 and not self.adjustment_verified:
            raise ValueError(
                "verified_adjustment_amount requires adjustment_verified=true"
            )
        return self
