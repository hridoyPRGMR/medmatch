"use client";

import Link from "next/link";
import Image from "next/image";
import { useEffect, useState } from "react";

type CaseRecord = {
  id: number;
  tracking_code: string;
  mismatch_type: string;
  slip_type: string;
  expected_amount: number | string | null;
  slip_amount: number | string | null;
  discrepancy_amount: number | string | null;
  claimed_matches_gap: boolean | null;
  has_handwritten_edit: boolean | null;
  duplicate_of_intake_id: number | null;
  status: string;
  ai_headline_bn: string | null;
  ai_reason_bn: string | null;
  merchant_followup_bn: string | null;
  rider_followup_bn: string | null;
  resolved_at: string | null;
};

type CaseDetail = CaseRecord & {
  intake_id: number;
  order_id: number | null;
  claimed_adjustment_reason: string;
  duplicate_case_id: number | null;
  adjustment_verified: boolean;
  verified_adjustment_amount: number | string;
  resolution_note: string | null;
  raw_message: string | null;
  extracted_txn_ref: string | null;
  extracted_json: Record<string, unknown>;
  slip_image_mime_type: string | null;
};

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "";
const caseStatuses = ["OPEN", "FOLLOWUP_SENT", "RESOLVED"] as const;

export default function CasesPage() {
  const [cases, setCases] = useState<CaseRecord[]>([]);
  const [status, setStatus] = useState<string>("OPEN");
  const [selectedId, setSelectedId] = useState<number>();
  const [selectedCase, setSelectedCase] = useState<CaseDetail>();
  const [resolutionNote, setResolutionNote] = useState("");
  const [adjustmentVerified, setAdjustmentVerified] = useState(false);
  const [verifiedAmount, setVerifiedAmount] = useState("0");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  async function loadCases(filter: string) {
    setError("");
    try {
      const response = await fetch(`${apiUrl}/api/cases?status=${filter}`);
      if (!response.ok) throw new Error(await response.text());
      setCases(await response.json());
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Could not load reconciliation cases.",
      );
    }
  }

  async function openCase(id: number) {
    setSelectedId(id);
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${apiUrl}/api/cases/${id}`);
      if (!response.ok) throw new Error(await response.text());
      const detail: CaseDetail = await response.json();
      setSelectedCase(detail);
      setResolutionNote(detail.resolution_note ?? "");
      setAdjustmentVerified(detail.adjustment_verified);
      setVerifiedAmount(String(detail.verified_adjustment_amount ?? "0"));
    } catch (loadError) {
      setSelectedCase(undefined);
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Could not load case details.",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function loadFilteredCases() {
      try {
        const response = await fetch(`${apiUrl}/api/cases?status=${status}`);
        if (!response.ok) throw new Error(await response.text());
        const data: CaseRecord[] = await response.json();
        if (active) {
          setCases(data);
          setError("");
        }
      } catch (loadError) {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "Could not load reconciliation cases.",
          );
        }
      }
    }
    void loadFilteredCases();
    return () => {
      active = false;
    };
  }, [status]);

  async function updateCase(nextStatus: "FOLLOWUP_SENT" | "RESOLVED") {
    if (selectedId === undefined) return;
    setSaving(true);
    setError("");
    try {
      const response = await fetch(
        `${apiUrl}/api/cases/${selectedId}/resolve`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            status: nextStatus,
            adjustment_verified: adjustmentVerified,
            verified_adjustment_amount: adjustmentVerified ? verifiedAmount || "0" : "0",
            resolution_note: resolutionNote || null,
          }),
        },
      );
      if (!response.ok) throw new Error(await response.text());
      await loadCases(status);
      await openCase(selectedId);
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : "Could not update this case.",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="min-h-screen bg-slate-50">
      <nav className="border-b border-slate-200 bg-white px-6 py-4">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
          <span className="font-semibold text-slate-900">COD Reconciliation Desk</span>
          <Link className="text-sm font-medium text-blue-700" href="/intake">
            New intake
          </Link>
        </div>
      </nav>
      <div className="mx-auto max-w-7xl px-6 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold text-slate-900">Case desk</h1>
            <p className="mt-1 text-sm text-slate-600">
              Review source proof and unverified claims before recording a decision.
            </p>
          </div>
          <label className="text-sm font-medium text-slate-700">
            Status
            <select
              className="ml-2 rounded-lg border border-slate-300 bg-white px-3 py-2"
              onChange={(event) => setStatus(event.target.value)}
              value={status}
            >
              {caseStatuses.map((item) => (
                <option key={item} value={item}>{item.replaceAll("_", " ")}</option>
              ))}
            </select>
          </label>
        </div>
        {error && (
          <p className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </p>
        )}
        <div className="mt-6 grid items-start gap-5 lg:grid-cols-[minmax(18rem,0.8fr)_minmax(0,1.4fr)]">
          <section className="space-y-3">
            {cases.map((item) => (
              <button
                className={`w-full rounded-xl border p-4 text-left shadow-sm transition ${
                  selectedId === item.id
                    ? "border-blue-500 bg-blue-50 ring-1 ring-blue-100"
                    : "border-slate-200 bg-white hover:border-slate-300"
                }`}
                key={item.id}
                onClick={() => void openCase(item.id)}
                type="button"
              >
                <div className="flex items-start justify-between gap-3">
                  <span className="text-xs font-bold uppercase tracking-wide text-amber-800">
                    {item.mismatch_type.replaceAll("_", " ")}
                  </span>
                  <span className="text-xs text-slate-500">{item.status.replaceAll("_", " ")}</span>
                </div>
                <h2 className="mt-2 font-semibold text-slate-900">
                  Order #{item.tracking_code}
                </h2>
                <p className="mt-1 line-clamp-2 text-sm text-slate-600">
                  {item.ai_headline_bn ?? item.ai_reason_bn ?? "Review evidence and amounts"}
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Badge>{item.slip_type.replaceAll("_", " ")}</Badge>
                  {item.has_handwritten_edit && <Badge>Handwritten edit</Badge>}
                  {item.claimed_matches_gap && <Badge>Claim matches gap · unverified</Badge>}
                  {item.duplicate_of_intake_id && <Badge>Duplicate transaction</Badge>}
                </div>
                <p className="mt-3 text-xs text-slate-500">
                  Expected {formatAmount(item.expected_amount)} · Collected {formatAmount(item.slip_amount)}
                </p>
              </button>
            ))}
            {!cases.length && !error && (
              <p className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-500">
                No {status.toLowerCase().replaceAll("_", " ")} cases.
              </p>
            )}
          </section>

          <section className="min-w-0 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            {loading ? (
              <p className="text-sm text-slate-500">Loading case…</p>
            ) : !selectedCase ? (
              <p className="text-sm text-slate-500">Select a case to inspect its evidence.</p>
            ) : (
              <div className="space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-xs font-bold uppercase text-amber-800">
                      {selectedCase.mismatch_type.replaceAll("_", " ")}
                    </p>
                    <h2 className="mt-1 text-xl font-semibold text-slate-900">
                      Order #{selectedCase.tracking_code}
                    </h2>
                    <p className="mt-1 text-sm text-slate-500">
                      Case #{selectedCase.id} · Intake #{selectedCase.intake_id} · {selectedCase.status.replaceAll("_", " ")}
                    </p>
                  </div>
                  <Badge>{selectedCase.slip_type.replaceAll("_", " ")}</Badge>
                </div>

                <div className="grid gap-3 sm:grid-cols-3">
                  <Amount label="Expected COD" value={selectedCase.expected_amount} />
                  <Amount label="Collected" value={selectedCase.slip_amount} />
                  <Amount label="Discrepancy" value={selectedCase.discrepancy_amount} />
                </div>

                {selectedCase.slip_image_mime_type && (
                  <div>
                    <h3 className="mb-2 text-sm font-semibold text-slate-800">Uploaded proof</h3>
                    <Image
                      alt={`Uploaded slip for order ${selectedCase.tracking_code}`}
                      className="max-h-[32rem] w-full rounded-lg border border-slate-200 bg-slate-50 object-contain"
                      height={800}
                      src={`${apiUrl}/api/cases/${selectedCase.id}/image`}
                      unoptimized
                      width={1200}
                    />
                  </div>
                )}

                <div className="grid gap-4 md:grid-cols-2">
                  <Info label="Claimed adjustment" value={selectedCase.claimed_adjustment_reason.replaceAll("_", " ")} />
                  <Info label="Claim matches gap" value={
                    selectedCase.claimed_matches_gap === null
                      ? "Not established"
                      : selectedCase.claimed_matches_gap
                        ? "Yes — still unverified"
                        : "No"
                  } />
                  <Info label="Txn reference" value={selectedCase.extracted_txn_ref ?? "Not extracted"} />
                  <Info label="Handwritten edit" value={selectedCase.has_handwritten_edit ? "Yes — audit required" : "No"} />
                </div>

                {selectedCase.duplicate_of_intake_id && (
                  <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
                    Duplicate of intake #{selectedCase.duplicate_of_intake_id}.{" "}
                    {selectedCase.duplicate_case_id && (
                      <button
                        className="font-semibold underline"
                        onClick={() => {
                          const duplicateCaseId = selectedCase.duplicate_case_id;
                          if (duplicateCaseId !== null) void openCase(duplicateCaseId);
                        }}
                        type="button"
                      >
                        Open earlier case #{selectedCase.duplicate_case_id}
                      </button>
                    )}
                  </div>
                )}

                <div className="grid gap-4 md:grid-cols-2">
                  <CopyPanel label="Manager reason" value={selectedCase.ai_reason_bn} />
                  <CopyPanel label="Merchant follow-up" value={selectedCase.merchant_followup_bn} />
                  <CopyPanel label="Rider follow-up" value={selectedCase.rider_followup_bn} />
                </div>

                {selectedCase.raw_message && (
                  <div>
                    <h3 className="text-sm font-semibold text-slate-800">Source message</h3>
                    <p className="mt-1 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
                      {selectedCase.raw_message}
                    </p>
                  </div>
                )}

                <details className="rounded-lg border border-slate-200 p-3">
                  <summary className="cursor-pointer text-sm font-semibold text-slate-700">
                    Extracted fields
                  </summary>
                  <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs text-slate-600">
                    {JSON.stringify(selectedCase.extracted_json, null, 2)}
                  </pre>
                </details>

                {selectedCase.status !== "RESOLVED" && (
                  <div className="space-y-3 border-t border-slate-200 pt-4">
                    <label className="block text-sm font-medium text-slate-700">
                      Resolution / verification note
                      <textarea
                        className="mt-1 min-h-20 w-full rounded-lg border border-slate-300 p-3"
                        onChange={(event) => setResolutionNote(event.target.value)}
                        value={resolutionNote}
                      />
                    </label>
                    <label className="flex items-center gap-2 text-sm text-slate-700">
                      <input
                        checked={adjustmentVerified}
                        onChange={(event) => setAdjustmentVerified(event.target.checked)}
                        type="checkbox"
                      />
                      Adjustment verified by an authoritative source or human review
                    </label>
                    {adjustmentVerified && (
                      <label className="block text-sm font-medium text-slate-700">
                        Verified adjustment amount (BDT)
                        <input
                          className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2"
                          min="0"
                          onChange={(event) => setVerifiedAmount(event.target.value)}
                          type="number"
                          value={verifiedAmount}
                        />
                      </label>
                    )}
                    <div className="flex flex-wrap gap-2">
                      <button
                        className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-semibold text-slate-700 disabled:opacity-50"
                        disabled={saving}
                        onClick={() => void updateCase("FOLLOWUP_SENT")}
                        type="button"
                      >
                        Mark follow-up sent
                      </button>
                      <button
                        className="rounded-lg bg-emerald-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                        disabled={saving}
                        onClick={() => void updateCase("RESOLVED")}
                        type="button"
                      >
                        {saving ? "Saving…" : "Resolve case"}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  );
}

function formatAmount(value: number | string | null) {
  return value === null ? "—" : `৳${value}`;
}

function Badge({ children }: { children: React.ReactNode }) {
  return (
    <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-medium text-slate-700">
      {children}
    </span>
  );
}

function Amount({ label, value }: { label: string; value: number | string | null }) {
  return (
    <div className="rounded-lg bg-slate-50 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 font-semibold text-slate-900">{formatAmount(value)}</p>
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-sm text-slate-800">{value}</p>
    </div>
  );
}

function CopyPanel({ label, value }: { label: string; value: string | null }) {
  if (!value) return null;
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</h3>
      <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">{value}</p>
      <button
        className="mt-2 text-xs font-semibold text-blue-700"
        onClick={() => void navigator.clipboard.writeText(value)}
        type="button"
      >
        Copy
      </button>
    </div>
  );
}
