"use client";

import { ChangeEvent, useState } from "react";
import { MatchReport } from "@/components/match-report";
import { Preview, PreviewDialog, previewFile } from "@/components/preview";
import { card, Icon, Nav, Page } from "@/components/ui";
import { errorText, MatchData, request } from "@/lib/api";
import { money } from "@/lib/format";

type Invoice = {
  vendor_name: string | null;
  vendor_ref: string | null;
  invoice_ref: string | null;
  total_amount: string | null;
  lines: {
    sku: string | null;
    item_name: string | null;
    qty: string | null;
    bonus_qty: string | null;
    unit_rate: string | null;
  }[];
};

type Row = Record<string, string | number | null>;

type Draft = {
  invoice: Invoice;
  po_lines: Row[];
  grn_lines: Row[];
  received_date: string;
  simulate_duplicate: boolean;
  changes: string[];
};

const scenarios = [
  ["match", "Everything matches", "The order agrees with the invoice"],
  ["overcharged", "Overcharged price", "Agreed rate was lower"],
  ["short_delivery", "Short delivery", "Fewer items arrived"],
  ["missing_bonus", "Missing bonus", "More free units were promised"],
  ["missing_discount", "Missing discount", "A bigger discount was agreed"],
  ["short_expiry", "Short expiry", "Longer shelf life was required"],
  ["duplicate", "Sent twice", "This reference was billed before"],
] as const;

// [field, heading, required]
type Column = [string, string, boolean];
const poColumns: Column[] = [
  ["ordered_qty", "Ordered", true],
  ["bonus_qty", "Bonus", true],
  ["unit_rate", "Rate (৳)", true],
  ["vat_percent", "VAT %", true],
  ["discount_percent", "Discount %", true],
  ["min_expiry_months", "Min. months", true],
];
const grnColumns: Column[] = [
  ["received_qty", "Received", true],
  ["received_bonus_qty", "Bonus", true],
  ["batch_no", "Batch", false],
  ["expiry_date", "Expiry", false],
];

const today = () => new Date().toISOString().slice(0, 10);

function Step({ number, text }: { number: number; text: string }) {
  return (
    <h2 className="flex items-center gap-2.5 font-semibold text-slate-900">
      <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-600 text-sm text-white">
        {number}
      </span>
      {text}
    </h2>
  );
}

function EditableTable({
  caption,
  columns,
  rows,
  names,
  onChange,
}: {
  caption: string;
  columns: Column[];
  rows: Row[];
  names: string[];
  onChange: (row: number, field: string, value: string) => void;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[36rem] text-left text-xs">
        <caption className="mb-2 text-left text-sm font-semibold text-slate-900">
          {caption}
        </caption>
        <thead className="text-slate-500">
          <tr>
            <th className="pb-1 pr-2 font-medium">Item</th>
            {columns.map(([field, heading]) => (
              <th className="pb-1 pr-2 font-medium" key={field}>
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr className="border-t border-slate-100" key={index}>
              <th className="max-w-44 truncate py-1.5 pr-2 font-medium text-slate-800">
                {names[index]}
              </th>
              {columns.map(([field, heading, required]) => {
                const value = row[field] ?? "";
                return (
                  <td className="py-1.5 pr-2" key={field}>
                    <input
                      aria-invalid={required && value === ""}
                      aria-label={`${caption}, ${names[index]}, ${heading}`}
                      className="w-full min-w-16 rounded-md border border-slate-300 px-2 py-1 tabular-nums focus:border-blue-500 focus:outline-none aria-invalid:border-amber-500 aria-invalid:bg-amber-50"
                      inputMode={field === "batch_no" ? "text" : "decimal"}
                      onChange={(event) =>
                        onChange(index, field, event.target.value)
                      }
                      type={field === "expiry_date" ? "date" : "text"}
                      value={value}
                    />
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function TryPage() {
  const [invoice, setInvoice] = useState<Invoice>();
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Preview>();
  const [scenario, setScenario] = useState("");
  const [draft, setDraft] = useState<Draft>();
  const [result, setResult] = useState<MatchData>();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  async function run(activity: string, action: () => Promise<void>) {
    setBusy(activity);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy("");
    }
  }

  const post = <T,>(path: string, body: unknown) =>
    request<T>(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

  function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    void run("Reading your invoice…", async () => {
      setFile(file);
      setInvoice(undefined);
      setDraft(undefined);
      setResult(undefined);
      setScenario("");
      const form = new FormData();
      form.set("file", file);
      setInvoice(
        await request<Invoice>("/api/try/extract", {
          method: "POST",
          body: form,
        }),
      );
    });
  }

  function choose(name: string) {
    void run("Building test order…", async () => {
      const generated = await post<Draft>("/api/try/scenario", {
        invoice,
        scenario: name,
        received_date: today(),
      });
      setScenario(name);
      setDraft(generated);
      setResult(undefined);
    });
  }

  function edit(table: "po_lines" | "grn_lines", row: number, field: string, value: string) {
    setResult(undefined);
    setDraft(
      (current) =>
        current && {
          ...current,
          [table]: current[table].map((line, index) =>
            index === row ? { ...line, [field]: value } : line,
          ),
        },
    );
  }

  function match() {
    if (!draft) return;
    // An empty optional field means "none", not an empty string.
    const clean = (rows: Row[]) =>
      rows.map((row) => ({
        ...row,
        expiry_date: row.expiry_date || null,
      }));
    void run("Matching…", async () => {
      setResult(
        await post<MatchData>("/api/try/match", {
          invoice: draft.invoice,
          po_lines: draft.po_lines,
          grn_lines: clean(draft.grn_lines),
          received_date: draft.received_date,
          simulate_duplicate: draft.simulate_duplicate,
        }),
      );
    });
  }

  const names = new Map(
    draft?.po_lines.map((line) => [line.sku, String(line.item_name)]),
  );
  const incomplete =
    !draft ||
    !draft.po_lines.length ||
    (
      [
        [draft.po_lines, poColumns],
        [draft.grn_lines, grnColumns],
      ] as const
    ).some(([rows, columns]) =>
      rows.some((row) =>
        columns.some(([field, , required]) => required && (row[field] ?? "") === ""),
      ),
    );

  return (
    <main className="min-h-screen bg-slate-50">
      <Nav active="try" />
      <Page>
        <h1 className="text-2xl font-semibold text-slate-900">
          Test your own invoice
        </h1>
        <p className="mt-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
          <strong>Demo only.</strong> The purchase order and goods received note
          are made up from your invoice, so this shows how the checks work, not
          whether your invoice is correct. Nothing is saved, but the file is sent
          to Google Gemini: no confidential or patient data.
        </p>

        <div className="mt-6 space-y-5">
          <section className={`${card} p-5`}>
            <Step number={1} text="Upload your invoice" />
            <label className="mt-4 flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center hover:border-blue-400 focus-within:ring-2 focus-within:ring-blue-300">
              <input
                accept="application/pdf,image/jpeg,image/png,image/webp"
                className="sr-only"
                disabled={!!busy}
                onChange={upload}
                type="file"
              />
              <Icon className="h-7 w-7 text-blue-600" name={file ? "file" : "upload"} />
              <span className="mt-2 font-medium text-slate-900">
                {file?.name ?? "Choose a file"}
              </span>
              <span className="text-xs text-slate-500">PDF, JPG, PNG, WebP</span>
            </label>
            {file && (
              <button
                className="mt-2 inline-flex items-center gap-2 text-sm font-semibold text-blue-700 hover:underline"
                onClick={() => setPreview(previewFile(file))}
                type="button"
              >
                <Icon name="eye" /> Preview invoice
              </button>
            )}
            {invoice && (
              <dl className="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                {[
                  ["Vendor", invoice.vendor_name ?? invoice.vendor_ref ?? "Not read"],
                  ["Invoice no.", invoice.invoice_ref ?? "Not read"],
                  ["Items", String(invoice.lines.length)],
                  ["Total", invoice.total_amount ? `৳${invoice.total_amount}` : money(null)],
                ].map(([name, value]) => (
                  <div className="rounded-lg bg-slate-50 p-3" key={name}>
                    <dt className="text-xs text-slate-500">{name}</dt>
                    <dd className="truncate font-semibold text-slate-900">{value}</dd>
                  </div>
                ))}
              </dl>
            )}
          </section>

          {invoice && (
            <section className={`${card} p-5`}>
              <Step number={2} text="Pick what should go wrong" />
              <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {scenarios.map(([name, label, hint]) => (
                  <button
                    aria-pressed={scenario === name}
                    className="rounded-xl border border-slate-200 p-3 text-left hover:border-blue-400 disabled:opacity-50 aria-pressed:border-blue-500 aria-pressed:bg-blue-50"
                    disabled={!!busy}
                    key={name}
                    onClick={() => choose(name)}
                    type="button"
                  >
                    <span className="block text-sm font-semibold text-slate-900">
                      {label}
                    </span>
                    <span className="block text-xs text-slate-500">{hint}</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          {draft && (
            <section className={`${card} space-y-5 p-5`}>
              <Step number={3} text="Check the test data, edit if you like" />
              <ul className="space-y-1 rounded-xl bg-blue-50 p-3 text-sm text-blue-900">
                {draft.changes.map((change) => (
                  <li key={change}>{change}</li>
                ))}
              </ul>
              <EditableTable
                caption="Test purchase order"
                columns={poColumns}
                names={draft.po_lines.map((line) => String(line.item_name))}
                onChange={(row, field, value) => edit("po_lines", row, field, value)}
                rows={draft.po_lines}
              />
              <EditableTable
                caption="Test goods received note"
                columns={grnColumns}
                names={draft.grn_lines.map(
                  (line) => names.get(line.sku) ?? String(line.sku),
                )}
                onChange={(row, field, value) => edit("grn_lines", row, field, value)}
                rows={draft.grn_lines}
              />
              {incomplete && (
                <p className="text-sm text-amber-800">
                  Fill in the highlighted boxes to run the match.
                </p>
              )}
              <button
                className="w-full rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                disabled={!!busy || incomplete}
                onClick={match}
                type="button"
              >
                Run test match
              </button>
            </section>
          )}

          <p aria-live="polite" className="text-sm font-medium text-blue-700">
            {busy && <span className="animate-pulse">{busy}</span>}
          </p>
          {error && (
            <p
              className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700"
              role="alert"
            >
              {error}
            </p>
          )}
          {result && <MatchReport data={result} />}
        </div>
      </Page>
      {preview && (
        <PreviewDialog onClose={() => setPreview(undefined)} preview={preview} />
      )}
    </main>
  );
}
