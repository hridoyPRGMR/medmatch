const titles: Record<string, string> = {
  MATCHED: "Matched",
  DUPLICATE_INVOICE_REF: "Duplicate invoice",
  PO_OR_GRN_NOT_FOUND: "PO or GRN not found",
  MANUAL_CHECK_NEEDED: "Manual check needed",
  RATE_VARIANCE: "Rate variance",
  SHORT_QUANTITY: "Short quantity",
  MISSING_BONUS_UNITS: "Missing bonus units",
  VAT_OR_DISCOUNT_MISMATCH: "VAT / discount mismatch",
  SHORT_EXPIRY_BATCH: "Short-expiry batch",
  EXACT_DUPLICATE_FILE: "Same file uploaded before",
  UNCERTAIN_EXTRACTION: "Some fields uncertain",
  LOW_OCR_CONFIDENCE: "Low reading confidence",
  OPEN: "Open",
  FOLLOWUP_SENT: "Follow-up sent",
  RESOLVED: "Resolved",
};

export const title = (code: string) => titles[code] ?? code.replaceAll("_", " ");

/** Integer paisa, so totals are added without floating point drift. */
export function cents(value: string | null): number {
  if (value === null) return 0;
  const [whole, fraction = ""] = value.replace("-", "").split(".");
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, "0").slice(0, 2));
  return value.startsWith("-") ? -amount : amount;
}

const group = (digits: string) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");

export function money(value: string | null): string {
  if (value === null) return "—";
  const [whole, fraction = "00"] = value.replace("-", "").split(".");
  const sign = value.startsWith("-") ? "−" : "";
  return `${sign}৳${group(whole)}.${fraction}`;
}

export const moneyFromCents = (amount: number) =>
  money(
    `${amount < 0 ? "-" : ""}${Math.trunc(Math.abs(amount) / 100)}.${String(
      Math.abs(amount) % 100,
    ).padStart(2, "0")}`,
  );

/** "300.00" -> "300", "2.50" -> "2.5" */
export const qty = (value: string | null) =>
  value === null ? "?" : value.replace(/\.0+$|(\.\d*?)0+$/, "$1");
