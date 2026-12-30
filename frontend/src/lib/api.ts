export const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "";

export type JobStatus =
  | "queued"
  | "processing"
  | "completed"
  | "needs_review"
  | "failed";

export type Finding = {
  code: string;
  detail: string;
  sku: string | null;
  batch_no: string | null;
  expected: string | null;
  actual: string | null;
};

// Money arrives as strings so it is never rounded through a float.
export type LineVariance = {
  sku: string;
  item_name: string;
  ordered_qty: string;
  received_qty: string;
  invoiced_qty: string | null;
  po_bonus_qty: string;
  received_bonus_qty: string;
  invoiced_bonus_qty: string | null;
  po_unit_rate: string;
  invoiced_unit_rate: string | null;
  expected_amount: string;
  invoiced_amount: string | null;
  amount_variance: string | null;
};

export type MatchData = {
  mismatch_type: string;
  review_flags: string[];
  expected_total: string | null;
  invoiced_total: string | null;
  total_variance: string | null;
  findings: Finding[];
  line_variances: LineVariance[];
  manager_summary: string | null;
  dispute_email_subject: string | null;
  dispute_email_body: string | null;
};

const fieldNames: Record<string, string> = {
  ordered_qty: "Ordered",
  received_qty: "Received",
  bonus_qty: "Bonus",
  received_bonus_qty: "Received bonus",
  unit_rate: "Rate",
  vat_percent: "VAT %",
  discount_percent: "Discount %",
  min_expiry_months: "Min. months",
};

/** FastAPI validation errors arrive as a list; say which value is wrong. */
function validationText(
  issues: { loc: (string | number)[]; msg: string }[],
): string {
  return issues
    .slice(0, 3)
    .map(({ loc, msg }) => {
      const field = String(loc.at(-1));
      const row = loc.findLast((part) => typeof part === "number");
      const where = row === undefined ? "" : `, row ${Number(row) + 1}`;
      return `${fieldNames[field] ?? field}${where}: ${msg}.`;
    })
    .join(" ");
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiUrl}${path}`, init);
  const body = await response.json().catch(() => undefined);
  if (!response.ok) {
    throw new Error(
      typeof body?.detail === "string"
        ? body.detail
        : Array.isArray(body?.detail)
          ? validationText(body.detail)
          : `Request failed (${response.status}).`,
    );
  }
  return body as T;
}

export function errorText(failure: unknown) {
  return failure instanceof Error ? failure.message : "Request failed.";
}
