import { Finding, LineVariance, MatchData } from "@/lib/api";
import { cents, money, qty, title } from "@/lib/format";
import { card, Icon, StatusDot, Tone, tones } from "@/components/ui";

const series = { po: "#257de0", grn: "#00b894", invoice: "#f47230" };
const lineCodes = new Set([
  "RATE_VARIANCE",
  "SHORT_QUANTITY",
  "MISSING_BONUS_UNITS",
  "VAT_OR_DISCOUNT_MISMATCH",
  "SHORT_EXPIRY_BATCH",
]);

/** A bar with its value printed beside it, so colour is never the only cue. */
function Bar({
  name,
  color,
  size,
  max,
  text,
}: {
  name: string;
  color: string;
  size: number | null;
  max: number;
  text: string;
}) {
  return (
    <div
      className="grid grid-cols-[4.5rem_1fr_auto] items-center gap-3 text-sm"
      title={`${name}: ${text}`}
    >
      <span className="text-slate-500">{name}</span>
      <div className="h-3">
        <div
          className="h-full rounded-r transition-[width] duration-500"
          style={{
            backgroundColor: color,
            width: size === null || max === 0 ? 0 : `${(100 * size) / max}%`,
          }}
        />
      </div>
      <span className="min-w-12 text-right font-medium tabular-nums text-slate-900">
        {text}
      </span>
    </div>
  );
}

function Verdict({ data }: { data: MatchData }) {
  const matched = data.mismatch_type === "MATCHED";
  const tone: Tone = matched
    ? "good"
    : data.mismatch_type === "MANUAL_CHECK_NEEDED"
      ? "warn"
      : "bad";
  const gap = cents(data.total_variance);
  return (
    <div
      className={`flex flex-wrap items-center justify-between gap-4 rounded-2xl border p-5 ${tones[tone].soft}`}
    >
      <div className="flex items-center gap-3">
        <StatusDot tone={tone} />
        <div>
          <p className="text-lg font-semibold text-slate-900">
            {title(data.mismatch_type)}
          </p>
          <p className="text-sm text-slate-600">
            {matched ? "Safe to process" : "Review before payment"}
          </p>
        </div>
      </div>
      {data.total_variance !== null && (
        <div className="text-right">
          <p className="text-3xl font-semibold text-slate-900">
            {gap > 0 && "+"}
            {money(data.total_variance)}
          </p>
          <p className="text-xs text-slate-600">
            {gap > 0 ? "over expected" : gap < 0 ? "under expected" : "no difference"}
          </p>
        </div>
      )}
    </div>
  );
}

type Check = { name: string; tone: Tone; note: string };

function checks(data: MatchData): Check[] {
  const lines = data.line_variances;
  const run = (
    name: string,
    code: string,
    unread: boolean,
    ok: string,
    describe: (finding: Finding) => string,
  ): Check => {
    const failed = data.findings.filter((f) => f.code === code);
    if (failed.length) {
      return {
        name,
        tone: "bad",
        note:
          describe(failed[0]) +
          (failed.length > 1 ? ` +${failed.length - 1} more` : ""),
      };
    }
    if (!lines.length) return { name, tone: "muted", note: "Not checked" };
    if (unread) return { name, tone: "warn", note: "Could not read" };
    return { name, tone: "good", note: ok };
  };
  const change = (f: Finding) => `${qty(f.expected)} → ${qty(f.actual)}`;
  return [
    run("Quantity", "SHORT_QUANTITY", lines.some((l) => l.invoiced_qty === null), "All received", change),
    run("Unit rate", "RATE_VARIANCE", lines.some((l) => l.invoiced_unit_rate === null), "Same as PO", change),
    run("Bonus units", "MISSING_BONUS_UNITS", lines.some((l) => l.invoiced_bonus_qty === null), "As agreed", change),
    run(
      "VAT / discount",
      "VAT_OR_DISCOUNT_MISMATCH",
      lines.some((l) => l.invoiced_amount === null),
      "Same as PO",
      (f) => `${f.detail.split(" ")[0]} ${qty(f.expected)}% → ${qty(f.actual)}%`,
    ),
    run(
      "Expiry",
      "SHORT_EXPIRY_BATCH",
      data.findings.some((f) => f.detail.startsWith("Expiry date is unreadable")),
      "No short batches",
      (f) => `Expires ${f.actual}`,
    ),
  ];
}

function LineChart({ line }: { line: LineVariance }) {
  const values = [line.ordered_qty, line.received_qty, line.invoiced_qty];
  const max = Math.max(...values.map((v) => Number(v ?? 0)));
  const bars = [
    ["Ordered", series.po, line.ordered_qty],
    ["Received", series.grn, line.received_qty],
    ["Invoiced", series.invoice, line.invoiced_qty],
  ] as const;
  const gap = cents(line.amount_variance);
  const rateChanged =
    line.invoiced_unit_rate !== null &&
    cents(line.invoiced_unit_rate) !== cents(line.po_unit_rate);
  return (
    <article className="rounded-xl border border-slate-200 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h4 className="font-medium text-slate-900">{line.item_name}</h4>
          <p className="text-xs text-slate-500">{line.sku}</p>
        </div>
        <span
          className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
            line.amount_variance === null
              ? "bg-amber-100 text-amber-900"
              : gap === 0
                ? "bg-emerald-100 text-emerald-900"
                : "bg-red-100 text-red-900"
          }`}
        >
          {line.amount_variance === null
            ? "Unreadable"
            : gap === 0
              ? "No difference"
              : `${gap > 0 ? "+" : ""}${money(line.amount_variance)}`}
        </span>
      </div>
      <div className="mt-4 space-y-1.5">
        {bars.map(([name, color, value]) => (
          <Bar
            color={color}
            key={name}
            max={max}
            name={name}
            size={value === null ? null : Number(value)}
            text={qty(value)}
          />
        ))}
      </div>
      <dl className="mt-4 flex flex-wrap gap-x-6 gap-y-1 border-t border-slate-100 pt-3 text-xs">
        <div className="flex gap-1.5">
          <dt className="text-slate-500">Unit rate</dt>
          <dd className="font-medium text-slate-900">
            {money(line.po_unit_rate)}
            {rateChanged && ` → ${money(line.invoiced_unit_rate)}`}
          </dd>
        </div>
        {cents(line.po_bonus_qty) > 0 && (
          <div className="flex gap-1.5">
            <dt className="text-slate-500">Bonus (PO / received / invoiced)</dt>
            <dd className="font-medium text-slate-900">
              {qty(line.po_bonus_qty)} / {qty(line.received_bonus_qty)} /{" "}
              {qty(line.invoiced_bonus_qty)}
            </dd>
          </div>
        )}
      </dl>
    </article>
  );
}

export function MatchReport({ data }: { data: MatchData }) {
  const email = [data.dispute_email_subject, data.dispute_email_body]
    .filter(Boolean)
    .join("\n\n");
  const notices = data.findings.filter((f) => !lineCodes.has(f.code));
  const flags = data.review_flags.filter(
    (f) => !lineCodes.has(f) && !notices.some((n) => n.code === f),
  );
  const totals = [
    ["Expected", series.po, data.expected_total],
    ["Invoiced", series.invoice, data.invoiced_total],
  ] as const;
  const maxTotal = Math.max(...totals.map(([, , v]) => cents(v)));

  return (
    <div className="space-y-5">
      <Verdict data={data} />

      {(notices.length > 0 || flags.length > 0) && (
        <ul className="space-y-2">
          {notices.map((notice, index) => (
            <li
              className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-950"
              key={index}
            >
              <Icon name="alert" />
              {notice.detail}
              {notice.sku && ` (${notice.sku})`}
            </li>
          ))}
          {flags.map((flag) => (
            <li
              className="mr-2 inline-block rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-900"
              key={flag}
            >
              {title(flag)}
            </li>
          ))}
        </ul>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {checks(data).map((check) => (
          <div
            className={`rounded-xl border p-3 ${tones[check.tone].soft}`}
            key={check.name}
          >
            <StatusDot tone={check.tone} />
            <p className="mt-2 text-sm font-semibold text-slate-900">
              {check.name}
            </p>
            <p className="text-xs text-slate-600">{check.note}</p>
          </div>
        ))}
      </div>

      {data.expected_total !== null && (
        <section className={`${card} p-5`}>
          <h3 className="text-sm font-semibold text-slate-900">Invoice total</h3>
          <div className="mt-3 space-y-2">
            {totals.map(([name, color, value]) => (
              <Bar
                color={color}
                key={name}
                max={maxTotal}
                name={name}
                size={value === null ? null : cents(value)}
                text={money(value)}
              />
            ))}
          </div>
        </section>
      )}

      {data.line_variances.length > 0 && (
        <section className={`${card} p-5`}>
          <h3 className="text-sm font-semibold text-slate-900">
            Quantities by item
          </h3>
          <div
            className={`mt-3 grid gap-3 ${data.line_variances.length > 1 ? "xl:grid-cols-2" : ""}`}
          >
            {data.line_variances.map((line) => (
              <LineChart key={line.sku} line={line} />
            ))}
          </div>
        </section>
      )}

      {data.manager_summary && (
        <details className={`${card} p-4`}>
          <summary className="cursor-pointer text-sm font-semibold text-slate-900">
            Written summary
          </summary>
          <p className="mt-2 text-sm leading-6 text-slate-700">
            {data.manager_summary}
          </p>
        </details>
      )}

      {email && (
        <details className={`${card} p-4`}>
          <summary className="cursor-pointer text-sm font-semibold text-slate-900">
            Email to supplier (draft)
          </summary>
          <p className="mt-3 whitespace-pre-wrap rounded-xl bg-slate-50 p-4 text-sm leading-6 text-slate-700">
            {email}
          </p>
          <button
            className="mt-3 inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
            onClick={() => void navigator.clipboard.writeText(email)}
            type="button"
          >
            <Icon name="copy" /> Copy
          </button>
        </details>
      )}
    </div>
  );
}
