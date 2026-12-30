"use client";

import { useEffect, useState } from "react";
import { MatchReport } from "@/components/match-report";
import { card, Icon, Nav, Page, StatusDot } from "@/components/ui";
import { apiUrl, errorText, MatchData, request } from "@/lib/api";
import { cents, money, moneyFromCents, title } from "@/lib/format";

const statuses = ["OPEN", "FOLLOWUP_SENT", "RESOLVED"] as const;
type CaseStatus = (typeof statuses)[number];

type CaseSummary = {
  id: number;
  vendor_invoice_id: number;
  vendor_name: string | null;
  raw_invoice_ref: string | null;
  po_number: string | null;
  grn_number: string | null;
  mismatch_type: string;
  total_variance: string | null;
  status: CaseStatus;
};

type CaseDetail = CaseSummary &
  MatchData & {
    duplicate_of_invoice_id: number | null;
    duplicate_case_id: number | null;
    resolution_note: string | null;
    has_document: boolean;
    extracted_json: Record<string, unknown> | null;
  };

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className={`${card} p-4`}>
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-slate-900">{value}</p>
    </div>
  );
}

/** Magnitude by category: one hue, sorted, each bar labelled with its count. */
function IssueChart({ cases }: { cases: CaseSummary[] }) {
  const counts = new Map<string, number>();
  for (const item of cases) {
    counts.set(item.mismatch_type, (counts.get(item.mismatch_type) ?? 0) + 1);
  }
  const rows = [...counts].sort((a, b) => b[1] - a[1]);
  const max = rows[0]?.[1] ?? 0;
  return (
    <div className={`${card} p-4`}>
      <p className="text-xs text-slate-500">Cases by issue</p>
      <ul className="mt-2 space-y-1.5">
        {rows.map(([code, count]) => (
          <li
            className="grid grid-cols-[minmax(0,11rem)_1fr_2rem] items-center gap-2 text-xs"
            key={code}
            title={`${title(code)}: ${count}`}
          >
            <span className="truncate text-slate-700">{title(code)}</span>
            <div className="h-2.5">
              <div
                className="h-full rounded-r bg-[#257de0]"
                style={{ width: `${(100 * count) / max}%` }}
              />
            </div>
            <span className="text-right font-semibold tabular-nums">{count}</span>
          </li>
        ))}
        {!rows.length && <li className="text-sm text-slate-500">No cases</li>}
      </ul>
    </div>
  );
}

export default function CasesPage() {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [status, setStatus] = useState<CaseStatus>("OPEN");
  const [selected, setSelected] = useState<CaseDetail>();
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    request<CaseSummary[]>(`/api/cases?status=${status}&limit=500`)
      .then((data) => {
        if (!active) return;
        setCases(data);
        setError("");
      })
      .catch((failure) => active && setError(errorText(failure)));
    return () => {
      active = false;
    };
  }, [status, version]);

  async function openCase(id: number) {
    try {
      const detail = await request<CaseDetail>(`/api/cases/${id}`);
      setSelected(detail);
      setNote(detail.resolution_note ?? "");
      setError("");
    } catch (failure) {
      setSelected(undefined);
      setError(errorText(failure));
    }
  }

  async function updateCase(id: number, nextStatus: CaseStatus) {
    setSaving(true);
    try {
      setSelected(
        await request<CaseDetail>(`/api/cases/${id}/resolve`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            status: nextStatus,
            resolution_note: note || null,
          }),
        }),
      );
      setVersion((current) => current + 1);
      setError("");
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setSaving(false);
    }
  }

  const overbilled = cases.reduce(
    // A duplicate repeats another case's money, so it is not added again.
    (sum, item) =>
      item.mismatch_type === "DUPLICATE_INVOICE_REF"
        ? sum
        : sum + Math.max(0, cents(item.total_variance)),
    0,
  );

  return (
    <main className="min-h-screen bg-slate-50">
      <Nav active="cases" />
      <Page>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-2xl font-semibold text-slate-900">Case desk</h1>
          <div className="flex rounded-xl border border-slate-200 bg-white p-1">
            {statuses.map((item) => (
              <button
                aria-pressed={status === item}
                className="rounded-lg px-3 py-1.5 text-sm font-medium text-slate-600 aria-pressed:bg-blue-600 aria-pressed:text-white"
                key={item}
                onClick={() => {
                  setStatus(item);
                  setSelected(undefined);
                }}
                type="button"
              >
                {title(item)}
              </button>
            ))}
          </div>
        </div>
        {error && (
          <p
            className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            role="alert"
          >
            {error}
          </p>
        )}

        <div className="mt-5 grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-[1fr_1fr_2fr]">
          <Stat label={`${title(status)} cases`} value={cases.length} />
          <Stat label="Billed above expected" value={moneyFromCents(overbilled)} />
          <IssueChart cases={cases} />
        </div>

        <div className="mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <section className="min-w-0 space-y-2">
            {cases.map((item) => (
              <button
                aria-pressed={selected?.id === item.id}
                className={`${card} flex w-full items-start gap-3 p-3 text-left hover:border-blue-300 aria-pressed:border-blue-500 aria-pressed:ring-2 aria-pressed:ring-blue-100`}
                key={item.id}
                onClick={() => void openCase(item.id)}
                type="button"
              >
                <StatusDot
                  tone={
                    item.mismatch_type === "MATCHED"
                      ? "good"
                      : item.mismatch_type === "MANUAL_CHECK_NEEDED"
                        ? "warn"
                        : "bad"
                  }
                />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-semibold text-slate-900">
                    {title(item.mismatch_type)}
                  </span>
                  <span className="block truncate text-xs text-slate-500">
                    {item.raw_invoice_ref ?? `Invoice #${item.vendor_invoice_id}`}
                    {item.vendor_name && ` · ${item.vendor_name}`}
                  </span>
                </span>
                <span className="text-sm font-semibold tabular-nums text-slate-900">
                  {money(item.total_variance)}
                </span>
              </button>
            ))}
            {!cases.length && !error && (
              <p className={`${card} p-5 text-sm text-slate-500`}>
                Nothing here.
              </p>
            )}
          </section>

          <section className="min-w-0">
            {!selected ? (
              <p className="rounded-2xl border border-dashed border-slate-300 p-10 text-center text-sm text-slate-500">
                Select a case to see the comparison.
              </p>
            ) : (
              <div className="space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-semibold text-slate-900">
                      {selected.raw_invoice_ref ??
                        `Invoice #${selected.vendor_invoice_id}`}
                    </h2>
                    <p className="text-sm text-slate-500">
                      {selected.po_number ?? "No PO"} ·{" "}
                      {selected.grn_number ?? "No GRN"} ·{" "}
                      {title(selected.status)}
                    </p>
                  </div>
                  {selected.has_document && (
                    <a
                      className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
                      href={`${apiUrl}/api/cases/${selected.id}/document`}
                      rel="noreferrer"
                      target="_blank"
                    >
                      <Icon name="file" /> Invoice file
                    </a>
                  )}
                </div>

                {selected.duplicate_case_id && (
                  <button
                    className="text-sm font-semibold text-red-700 underline"
                    onClick={() => void openCase(selected.duplicate_case_id!)}
                    type="button"
                  >
                    Open the earlier case #{selected.duplicate_case_id}
                  </button>
                )}

                <MatchReport data={selected} />

                <details className={`${card} p-4`}>
                  <summary className="cursor-pointer text-sm font-semibold text-slate-900">
                    Extracted fields
                  </summary>
                  <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs text-slate-600">
                    {JSON.stringify(selected.extracted_json, null, 2)}
                  </pre>
                </details>

                <div className={`${card} space-y-3 p-4`}>
                  <label className="block text-sm font-semibold text-slate-900">
                    Resolution note
                    <textarea
                      className="mt-2 min-h-20 w-full rounded-lg border border-slate-300 p-3 text-sm font-normal"
                      maxLength={2000}
                      onChange={(event) => setNote(event.target.value)}
                      value={note}
                    />
                  </label>
                  <div className="flex flex-wrap justify-end gap-2">
                    <button
                      className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 disabled:opacity-50"
                      disabled={saving}
                      onClick={() => void updateCase(selected.id, "FOLLOWUP_SENT")}
                      type="button"
                    >
                      Mark follow-up sent
                    </button>
                    <button
                      className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                      disabled={saving}
                      onClick={() => void updateCase(selected.id, "RESOLVED")}
                      type="button"
                    >
                      Resolve case
                    </button>
                  </div>
                </div>
              </div>
            )}
          </section>
        </div>
      </Page>
    </main>
  );
}
