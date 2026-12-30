"use client";

import Link from "next/link";
import { DragEvent, FormEvent, useRef, useState } from "react";
import { HowItWorks } from "@/components/how-it-works";
import { MatchReport } from "@/components/match-report";
import { Preview, PreviewDialog, previewFile } from "@/components/preview";
import { card, Icon, Nav, Page } from "@/components/ui";
import { errorText, JobStatus, MatchData, request } from "@/lib/api";

type Job = {
  invoice_id: number;
  job_id: string;
  status: JobStatus;
  error?: string | null;
  result?: (MatchData & { case_id: number }) | null;
};

const samples: [string, string, string][] = [
  ["clean_match", "Clean match", "Everything agrees"],
  ["rate_variance", "Rate variance", "Price is higher than agreed"],
  ["short_quantity", "Short quantity", "Billed for more than arrived"],
  ["missing_bonus", "Missing bonus", "Free units did not arrive"],
  ["vat_discount_mismatch", "VAT / discount", "Agreed discount is missing"],
  ["short_expiry", "Short expiry", "Stock expires too soon"],
  ["duplicate_ref", "Duplicate ref", "Invoice number used before"],
];

const flow = [
  ["Ordered", "Purchase order", "#257de0"],
  ["Received", "Goods received note", "#00b894"],
  ["Billed", "Supplier invoice", "#f47230"],
] as const;

const finished: JobStatus[] = ["completed", "needs_review", "failed"];
const field =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-100";

function Progress({ status }: { status: JobStatus }) {
  const reached = status === "queued" ? 1 : status === "processing" ? 2 : 3;
  return (
    <ol className="grid grid-cols-3 gap-2" aria-label="Processing progress">
      {["Uploaded", "Reading & matching", "Result"].map((step, index) => (
        <li key={step}>
          <div
            className={`h-1.5 rounded-full ${
              index < reached ? "bg-blue-600" : "bg-slate-200"
            } ${index === reached - 1 && reached < 3 ? "animate-pulse" : ""}`}
          />
          <p className="mt-1.5 text-xs font-medium text-slate-600">{step}</p>
        </li>
      ))}
    </ol>
  );
}

export default function IntakePage() {
  const [file, setFile] = useState<File>();
  const [poNumber, setPoNumber] = useState("");
  const [grnNumber, setGrnNumber] = useState("");
  const [vendorCode, setVendorCode] = useState("");
  const [job, setJob] = useState<Job>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState<Preview>();
  const [sample, setSample] = useState("");
  const [result, setResult] = useState<MatchData>();
  // Reused while the same submission is retried, so a retry is not a new invoice.
  const idempotency = useRef<{ fingerprint: string; key: string }>(undefined);

  async function follow(jobId: string) {
    for (let attempt = 0; attempt < 300; attempt += 1) {
      const current = await request<Job>(`/api/jobs/${jobId}`);
      setJob(current);
      if (finished.includes(current.status)) return;
      await new Promise((resolve) => window.setTimeout(resolve, 1000));
    }
    throw new Error("Still processing. Check the case desk shortly.");
  }

  async function run(action: () => Promise<void>) {
    setLoading(true);
    setError("");
    try {
      await action();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setLoading(false);
    }
  }

  function choose(next: File | undefined, sampleName = "") {
    setFile(next);
    setSample(sampleName);
    setJob(undefined);
    setResult(undefined);
    setError("");
  }

  function submission(document: File) {
    const form = new FormData();
    form.set("file", document);
    if (poNumber.trim()) form.set("po_number", poNumber.trim());
    if (grnNumber.trim()) form.set("grn_number", grnNumber.trim());
    if (vendorCode.trim()) form.set("vendor_code", vendorCode.trim());
    return form;
  }

  /** Stores the invoice and opens a case. Samples only do this on request. */
  async function save(document: File) {
    const fingerprint = [
      document.name,
      document.size,
      document.lastModified,
      poNumber,
      grnNumber,
      vendorCode,
    ].join("|");
    if (idempotency.current?.fingerprint !== fingerprint) {
      idempotency.current = { fingerprint, key: crypto.randomUUID() };
    }
    const accepted = await request<Job>("/api/invoices/match", {
      method: "POST",
      headers: { "Idempotency-Key": idempotency.current.key },
      body: submission(document),
    });
    // The server has the submission; the next click is a new one.
    idempotency.current = undefined;
    setResult(undefined);
    setJob(accepted);
    await follow(accepted.job_id);
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!file) {
      setError("Choose an invoice file.");
      return;
    }
    void run(async () => {
      setJob(undefined);
      setResult(undefined);
      if (!sample) return save(file);
      setResult(
        await request<MatchData>("/api/try/sample", {
          method: "POST",
          body: submission(file),
        }),
      );
    });
  }

  function retry(jobId: string) {
    void run(async () => {
      await request(`/api/jobs/${jobId}/retry`, { method: "POST" });
      await follow(jobId);
    });
  }

  async function loadSample(name: string) {
    await run(async () => {
      const response = await fetch(`/sample_invoices/${name}.pdf`);
      if (!response.ok) throw new Error("Could not load the sample invoice.");
      choose(
        new File([await response.blob()], `${name}.pdf`, {
          type: "application/pdf",
        }),
        name,
      );
    });
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    choose(event.dataTransfer.files[0]);
  }

  return (
    <main className="min-h-screen bg-slate-50">
      <Nav active="intake" />
      <Page>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold text-slate-900">
            Catch supplier overcharges before you pay
          </h1>
          <HowItWorks />
        </div>
        <p className="mt-1 text-sm text-slate-600">
          MedMatch checks each supplier invoice against what your pharmacy
          ordered and what actually arrived.
        </p>

        <div className={`${card} mt-4 flex flex-wrap items-center gap-2 p-4`}>
          {flow.map(([name, document, color], index) => (
            <div className="flex items-center gap-2" key={name}>
              {index > 0 && <span className="font-semibold text-slate-400">+</span>}
              <div
                className="rounded-lg border border-l-4 border-slate-200 px-3 py-1.5"
                style={{ borderLeftColor: color }}
              >
                <p className="text-sm font-semibold text-slate-900">{name}</p>
                <p className="text-xs text-slate-500">{document}</p>
              </div>
            </div>
          ))}
          <span className="font-semibold text-slate-400">→</span>
          <p className="rounded-lg bg-blue-600 px-3 py-3 text-sm font-semibold text-white">
            Problems found
          </p>
          <p className="ml-auto text-xs text-slate-500">
            Demo orders and deliveries are already loaded. Mock data only.
          </p>
        </div>

        <div className="mt-6 grid items-start gap-6 lg:grid-cols-12">
          <form className={`${card} p-5 lg:col-span-8`} onSubmit={handleSubmit}>
            <label
              className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-10 text-center transition focus-within:ring-2 focus-within:ring-blue-300 ${
                dragging
                  ? "border-blue-500 bg-blue-50"
                  : "border-slate-300 bg-slate-50 hover:border-blue-400"
              }`}
              onDragLeave={() => setDragging(false)}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDrop={drop}
            >
              <input
                accept="application/pdf,image/jpeg,image/png,image/webp"
                className="sr-only"
                onChange={(event) => {
                  choose(event.target.files?.[0]);
                  event.target.value = "";
                }}
                type="file"
              />
              <span className="flex h-12 w-12 items-center justify-center rounded-full bg-blue-100 text-blue-700">
                <Icon className="h-6 w-6" name={file ? "file" : "upload"} />
              </span>
              <span className="mt-3 font-medium text-slate-900">
                {file ? file.name : "Drop the supplier invoice here"}
              </span>
              <span className="mt-1 text-xs text-slate-500">
                {file ? "Click to choose another" : "or browse · PDF, JPG, PNG, WebP"}
              </span>
            </label>

            {file && (
              <button
                className="mt-2 inline-flex items-center gap-2 text-sm font-semibold text-blue-700 hover:underline"
                onClick={() => setPreview(previewFile(file))}
                type="button"
              >
                <Icon name="eye" /> Preview selected file
              </button>
            )}

            <p className="mt-3 text-sm text-slate-600">
              Using your own invoice? It will not match the demo orders.{" "}
              <Link className="font-semibold text-blue-700 underline" href="/try">
                Test your own →
              </Link>
            </p>

            <details className="mt-4">
              <summary className="cursor-pointer text-sm font-medium text-slate-600">
                Add PO, GRN or vendor (optional)
              </summary>
              <div className="mt-3 grid gap-3 sm:grid-cols-3">
                {(
                  [
                    ["PO number", poNumber, setPoNumber, "PO-2026-001"],
                    ["GRN number", grnNumber, setGrnNumber, "GRN-2026-001"],
                    ["Vendor code", vendorCode, setVendorCode, "PDD"],
                  ] as const
                ).map(([name, value, set, placeholder]) => (
                  <label className="text-xs font-medium text-slate-600" key={name}>
                    {name}
                    <input
                      className={field}
                      onChange={(event) => set(event.target.value)}
                      placeholder={placeholder}
                      value={value}
                    />
                  </label>
                ))}
              </div>
            </details>

            {error && (
              <p className="mt-4 text-sm text-red-700" role="alert">
                {error}
              </p>
            )}
            <button
              className="mt-4 w-full rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
              disabled={loading || !file}
            >
              {loading ? "Working…" : sample ? "2. Run match" : "Run match"}
            </button>
          </form>

          <aside className={`${card} order-first p-5 lg:order-none lg:col-span-4`}>
            <h2 className="text-sm font-semibold text-slate-900">
              1. Pick a sample, then run it
            </h2>
            <ul className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-1">
              {samples.map(([name, text, hint]) => (
                <li className="flex gap-2" key={name}>
                  <button
                    aria-pressed={file?.name === `${name}.pdf`}
                    className="flex min-w-0 flex-1 flex-col rounded-lg border border-slate-200 px-3 py-1.5 text-left hover:border-blue-400 hover:bg-blue-50 disabled:opacity-50 aria-pressed:border-blue-500 aria-pressed:bg-blue-50"
                    disabled={loading}
                    onClick={() => void loadSample(name)}
                    type="button"
                  >
                    <span className="text-sm font-medium text-slate-900">{text}</span>
                    <span className="text-xs text-slate-500">{hint}</span>
                  </button>
                  <button
                    aria-label={`Preview the ${text} invoice`}
                    className="shrink-0 rounded-lg border border-slate-200 px-3 text-slate-600 hover:border-blue-400 hover:bg-blue-50 hover:text-blue-700"
                    onClick={() =>
                      setPreview({
                        url: `/sample_invoices/${name}.pdf`,
                        title: `${text} — sample invoice`,
                        isImage: false,
                      })
                    }
                    title="Preview invoice"
                    type="button"
                  >
                    <Icon name="eye" />
                  </button>
                </li>
              ))}
            </ul>
          </aside>
        </div>

        {(loading || result) && sample && !job && (
          <section aria-live="polite" className="mt-6 space-y-4">
            {!result ? (
              <p className={`${card} animate-pulse p-5 text-sm text-slate-600`}>
                Reading the invoice and matching…
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200 bg-blue-50 p-4">
                  <p className="text-sm text-blue-900">
                    <strong>Sample run: nothing was saved.</strong> Save it to
                    follow it up on the case desk. Saving the same sample again
                    is flagged as a duplicate.
                  </p>
                  <button
                    className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                    disabled={loading}
                    onClick={() => file && void run(() => save(file))}
                    type="button"
                  >
                    Save to case desk
                  </button>
                </div>
                <MatchReport data={result} />
              </>
            )}
          </section>
        )}

        {job && (
          <section aria-live="polite" className="mt-6 space-y-5">
            {!job.result && job.status !== "failed" && (
              <div className={`${card} p-5`}>
                <Progress status={job.status} />
              </div>
            )}
            {job.status === "failed" && (
              <div className="rounded-2xl border border-red-200 bg-red-50 p-5 text-sm text-red-900">
                <p className="font-semibold">Processing failed</p>
                <p className="mt-1 break-words">{job.error}</p>
                <button
                  className="mt-3 rounded-lg bg-red-700 px-3 py-2 font-semibold text-white disabled:opacity-50"
                  disabled={loading}
                  onClick={() => retry(job.job_id)}
                  type="button"
                >
                  Retry saved invoice
                </button>
              </div>
            )}
            {job.result && (
              <>
                <MatchReport data={job.result} />
                <Link
                  className="inline-block text-sm font-semibold text-blue-700"
                  href="/cases"
                >
                  Open case desk →
                </Link>
              </>
            )}
          </section>
        )}
      </Page>
      {preview && (
        <PreviewDialog onClose={() => setPreview(undefined)} preview={preview} />
      )}
    </main>
  );
}
