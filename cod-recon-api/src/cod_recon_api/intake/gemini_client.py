import base64
import json
import re
from typing import Any

from google import genai
from google.genai import types

from cod_recon_api.intake.schemas import FollowUpDraft, IntakeExtraction

EXTRACTION_PROMPT = """
You extract candidate logistics and payment-proof data from Banglish/Bangla
order messages and slip images in Bangladesh.

Rules:
- Identify slip_type accurately: ANNOTATED_CHALLAN for printed invoices with
  handwritten edits/cross-outs; BKASH_SCREENSHOT or NAGAD_SCREENSHOT for MFS
  screenshots; CASH_COLLECTION_SLIP for rider cash slips; HUB_DEPOSIT_SLIP
  for bulk deposit slips.
- Never guess scratched-out, blurred, or ambiguous digits. Return null and
  list the field in uncertain_fields.
- Convert Bangla digits to ASCII digits in order_ref and amount strings.
- For a crossed-out printed amount and handwritten replacement, put the
  original in printed_amount_bdt and crossed_out_text, and the final
  collected amount in amount_collected_bdt. Set has_handwritten_edit=true.
- If a message or handwritten note claims an advance payment, record it in
  claimed_advance_bdt and set claimed_adjustment_reason="ADVANCE_PAID".
- Do not decide whether a claim is true or accuse anyone. Extract only what
  is visible or stated.
- Return valid JSON only, matching the supplied schema.
"""

DRAFT_PROMPT = """
You are a logistics operations assistant in Dhaka. Given backend-verified
reconciliation facts, write concise Bangla manager and follow-up copy.

Rules:
- Use only exact BDT amounts and facts in the input. Never recalculate or
  invent numbers.
- Treat claimed adjustments as unverified. Do not blame the rider or claim
  that a payment is authentic.
- For claimed adjustments and delivery-charge disputes, ask the merchant to
  verify neutrally.
- For DUPLICATE_TXN_REF, require manual audit before closing.
- For SHORT_COLLECTION, politely request clarification and proof.
- For HANDWRITTEN_OVERRIDE_MATCH, say the amount matches but needs audit sign-off.
- Return valid JSON only, matching the supplied schema.
"""


class GeminiIntakeClient:
    def __init__(self, api_key: str | None, model: str) -> None:
        self.api_key = api_key
        self.model = model
        self.client = genai.Client(api_key=api_key) if api_key else None

    async def extract(
        self,
        message: str,
        image_base64: str | None = None,
        mime_type: str | None = None,
        order_code_hint: str | None = None,
    ) -> IntakeExtraction:
        if self.client is None:
            return self._fallback(message, order_code_hint)

        prompt = (
            f"{EXTRACTION_PROMPT}\n\n"
            f"Order-code hint: {order_code_hint or 'none'}\n"
            f"Unstructured message:\n{message or '(none)'}"
        )
        content_parts: list[types.Part] = [types.Part.from_text(text=prompt)]
        if image_base64:
            content_parts.append(
                types.Part.from_bytes(
                    data=base64.b64decode(image_base64, validate=True),
                    mime_type=mime_type or "image/jpeg",
                )
            )

        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=content_parts,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=IntakeExtraction,
            ),
        )
        if not response.text:
            raise ValueError("Gemini returned an empty extraction response")
        payload: Any = json.loads(response.text)
        return IntakeExtraction.model_validate(payload)

    async def draft_follow_up(self, facts: dict[str, Any]) -> FollowUpDraft:
        if self.client is None:
            return self._fallback_draft(facts)

        prompt = (
            f"{DRAFT_PROMPT}\n\nBackend-verified facts:\n"
            f"{json.dumps(facts, ensure_ascii=False)}"
        )
        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=[prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=FollowUpDraft,
            ),
        )
        if not response.text:
            raise ValueError("Gemini returned an empty follow-up response")
        payload: Any = json.loads(response.text)
        return FollowUpDraft.model_validate(payload)

    @staticmethod
    def _fallback(message: str, order_code_hint: str | None) -> IntakeExtraction:
        bangla_digits = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
        order_match = re.search(
            r"(?:order|ord)[^0-9০-৯]*([0-9০-৯]+)", message, re.IGNORECASE
        )
        if not order_match:
            order_match = re.search(r"#([0-9০-৯]+)", message)
        order_ref = order_code_hint or (
            order_match.group(1).translate(bangla_digits) if order_match else None
        )
        amount_match = re.findall(
            r"(?:৳|BDT)\s*([0-9০-৯][0-9০-৯,]*(?:\.[0-9]+)?)",
            message,
            re.IGNORECASE,
        )
        amount = (
            amount_match[0].translate(bangla_digits) if len(amount_match) == 1 else None
        )
        uncertain_fields = [] if amount else ["slip.amount_collected_bdt"]
        return IntakeExtraction(
            order_ref=order_ref,
            slip={"amount_collected_bdt": amount},
            uncertain_fields=uncertain_fields,
        )

    @staticmethod
    def _fallback_draft(facts: dict[str, Any]) -> FollowUpDraft:
        order_ref = facts.get("tracking_code") or "অজানা"
        mismatch_type = facts.get("mismatch_type")
        amount = facts.get("discrepancy_amount")
        expected_amount = facts.get("expected_amount") or "অজানা"
        slip_amount = facts.get("slip_amount") or "অজানা"

        if mismatch_type == "DUPLICATE_TXN_REF":
            return FollowUpDraft(
                headline_bn=f"অর্ডার #{order_ref}: লেনদেন রেফারেন্সে পুনরাবৃত্তি",
                tone="AUDIT_ALERT",
                reason_bn=(
                    "এই লেনদেন রেফারেন্সটি আগের একটি ইনটেকে পাওয়া গেছে। "
                    "যাচাই শেষ না হওয়া পর্যন্ত কেসটি বন্ধ করবেন না।"
                ),
                rider_followup_bn=(
                    "অনুগ্রহ করে মূল লেনদেনের প্রমাণ দিন; যাচাই না হওয়া পর্যন্ত এই কেসটি খোলা থাকবে।"
                ),
                merchant_followup_bn=(
                    "একই লেনদেন রেফারেন্স একাধিক ইনটেকে পাওয়া গেছে। "
                    "অনুগ্রহ করে মূল লেনদেনটি যাচাই করুন।"
                ),
                recommended_action_bn="আগের ইনটেকের সঙ্গে TxnID মিলিয়ে ম্যানুয়াল অডিট করুন।",
            )

        if mismatch_type == "SHORT_COLLECTION":
            return FollowUpDraft(
                headline_bn=f"অর্ডার #{order_ref}: সংগ্রহে অমিল",
                tone="POLITE_FOLLOWUP",
                reason_bn=(
                    f"সিস্টেমে প্রত্যাশিত টাকা ৳{expected_amount}, "
                    f"স্লিপে সংগৃহীত ৳{slip_amount}।"
                ),
                rider_followup_bn=(
                    f"অর্ডার #{order_ref}-এ কম সংগ্রহের কারণ ও প্রমাণটি অনুগ্রহ করে জানান।"
                ),
                merchant_followup_bn=(
                    f"অর্ডার #{order_ref}-এর সংগ্রহের অমিলটি অনুগ্রহ করে যাচাই করে প্রমাণ দিন।"
                ),
                recommended_action_bn=f"৳{amount} অমিলের কারণ ও প্রমাণ যাচাই করুন।",
            )

        if mismatch_type == "HANDWRITTEN_OVERRIDE_MATCH":
            return FollowUpDraft(
                headline_bn=f"অর্ডার #{order_ref}: হাতে লেখা পরিবর্তন অডিট করুন",
                tone="INFO_NOTE",
                reason_bn="পরিমাণ মিলে গেছে, তবে হাতে লেখা পরিবর্তনটি অডিটে নথিভুক্ত করুন।",
                rider_followup_bn="পরিবর্তিত চালানটি পর্যালোচনার জন্য জমা দেওয়ার জন্য ধন্যবাদ।",
                merchant_followup_bn="পরিমাণ মিলে গেছে; চালানের হাতে লেখা পরিবর্তনটি অডিটে নথিভুক্ত করুন।",
                recommended_action_bn="চালানের পরিবর্তনটি মানব পর্যালোচনায় অনুমোদন করুন।",
            )

        if mismatch_type == "MISSING_SIGNATURE":
            return FollowUpDraft(
                headline_bn=f"অর্ডার #{order_ref}: স্বাক্ষর যাচাই প্রয়োজন",
                tone="INFO_NOTE",
                reason_bn="টাকার অঙ্ক মিলে গেছে, তবে স্লিপে প্রয়োজনীয় স্বাক্ষর নেই।",
                rider_followup_bn="পরবর্তী স্লিপে প্রয়োজনীয় স্বাক্ষর নেওয়ার বিষয়টি নিশ্চিত করুন।",
                merchant_followup_bn="সংযুক্ত স্লিপে স্বাক্ষর নেই; অনুগ্রহ করে রেকর্ডের জন্য যাচাই করুন।",
                recommended_action_bn="স্বাক্ষরবিহীন স্লিপটি নীতিমালা অনুযায়ী পর্যালোচনা করুন।",
            )

        if mismatch_type == "ORDER_NOT_FOUND":
            return FollowUpDraft(
                headline_bn=f"অর্ডার #{order_ref}: রেকর্ড পাওয়া যায়নি",
                tone="NEUTRAL_VERIFY",
                reason_bn="এই ট্র্যাকিং কোডে কোনো অর্ডার রেকর্ড পাওয়া যায়নি।",
                rider_followup_bn="অনুগ্রহ করে সঠিক ট্র্যাকিং কোড বা অর্ডারের তথ্য দিন।",
                merchant_followup_bn="অর্ডারটি খুঁজে পাওয়া যায়নি; ট্র্যাকিং কোডটি যাচাই করুন।",
                recommended_action_bn="ট্র্যাকিং কোড যাচাই করে অর্ডার রেকর্ড খুঁজুন।",
            )

        return FollowUpDraft(
            headline_bn=f"অর্ডার #{order_ref}: অতিরিক্ত যাচাই প্রয়োজন",
            tone="NEUTRAL_VERIFY",
            reason_bn=(
                f"সিস্টেমে প্রত্যাশিত টাকা ৳{expected_amount}, স্লিপে সংগৃহীত ৳{slip_amount}।"
            ),
            possible_causes_bn=[],
            rider_followup_bn=(
                f"অর্ডার #{order_ref}-এর সংগ্রহের তথ্যটি অনুগ্রহ করে যাচাই করে প্রমাণসহ জানান।"
            ),
            merchant_followup_bn=(
                f"অর্ডার #{order_ref}-এর টাকা/সমন্বয়টি অনুগ্রহ করে যাচাই করুন।"
            ),
            recommended_action_bn=(
                f"৳{amount} অমিলের কারণ ও প্রয়োজনীয় প্রমাণ যাচাই করুন।"
                if amount is not None
                else "স্লিপের টাকার অঙ্কটি ম্যানুয়ালি যাচাই করুন।"
            ),
        )
