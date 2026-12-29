"use client";

import Link from "next/link";
import Image from "next/image";
import { ChangeEvent, DragEvent, FormEvent, useRef, useState } from "react";

type AnalyzeResponse = {
  case_id: number;
  intake_id: number;
  slip_type: string;
  mismatch_type: string;
  manager_summary: string;
  rider_message?: string;
  merchant_message?: string;
  expected_amount?: number | string;
  slip_amount?: number | string;
  discrepancy_amount?: number | string;
  claimed_matches_gap?: boolean;
  duplicate_of_intake_id?: number;
  follow_up_draft?: {
    headline_bn: string;
    reason_bn: string;
    recommended_action_bn: string;
  };
  needs_followup: boolean;
};

type UploadedImage = {
  base64: string;
  mimeType: string;
  previewUrl: string;
  name: string;
  size: number;
};

type DemoCase = {
  id: string;
  title: string;
  orderCode: string;
  expectedAmount: number;
  slipAmount: string;
  outcome: string;
  image: string;
  message: string;
  accent: string;
};

const demoCases: DemoCase[] = [
  {
    id: "short",
    title: "Short collection",
    orderCode: "601",
    expectedAmount: 2450,
    slipAmount: "৳2,150",
    outcome: "৳300 short",
    image: "/test_slips/9b50fc61-5784-40df-b838-62c4495ce4a1.webp",
    message: "COD order #601. Please reconcile the rider's collected amount.",
    accent: "border-amber-200 bg-amber-50 text-amber-800",
  },
  {
    id: "matched",
    title: "Exact match",
    orderCode: "602",
    expectedAmount: 1890,
    slipAmount: "৳1,890",
    outcome: "Amounts match",
    image: "/test_slips/e30c1e3a-c4a9-4576-a286-53dd803056ee.webp",
    message: "COD order #602. Please reconcile the rider's collected amount.",
    accent: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  {
    id: "over",
    title: "Over-collection",
    orderCode: "603",
    expectedAmount: 3200,
    slipAmount: "৳3,500",
    outcome: "৳300 over",
    image: "/test_slips/821600d7-f461-4f6d-bf03-5fcf2b1f04c8.webp",
    message: "COD order #603. Please reconcile the rider's collected amount.",
    accent: "border-rose-200 bg-rose-50 text-rose-800",
  },
  {
    id: "bangla-digits",
    title: "Bangla digits",
    orderCode: "604",
    expectedAmount: 1275,
    slipAmount: "৳১,২৭৫",
    outcome: "Amounts match",
    image: "/test_slips/efb6cc53-9af6-43a7-8777-a281141559a4.webp",
    message: "COD order #604. Please reconcile the rider's collected amount.",
    accent: "border-sky-200 bg-sky-50 text-sky-800",
  },
];

async function resizeImage(file: File): Promise<UploadedImage> {
  const bitmap = await createImageBitmap(file);
  try {
    const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Image processing is not supported");
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const mimeType = "image/jpeg";
    const previewUrl = canvas.toDataURL(mimeType, 0.82);
    return {
      base64: previewUrl.split(",")[1],
      mimeType,
      previewUrl,
      name: file.name,
      size: file.size,
    };
  } finally {
    bitmap.close();
  }
}

export default function IntakePage() {
  const [message, setMessage] = useState("");
  const [orderCodeHint, setOrderCodeHint] = useState("");
  const [image, setImage] = useState<UploadedImage>();
  const [result, setResult] = useState<AnalyzeResponse>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [processingImage, setProcessingImage] = useState(false);
  const [activeDemoId, setActiveDemoId] = useState<string>();
  const fileInput = useRef<HTMLInputElement>(null);

  async function selectImage(file?: File) {
    if (!file) return;
    setError("");
    setActiveDemoId(undefined);
    if (!file.type.startsWith("image/")) {
      setError("Choose an image file, such as JPG, PNG, or WebP.");
      return;
    }

    setProcessingImage(true);
    try {
      setImage(await resizeImage(file));
    } catch {
      setImage(undefined);
      setError("Could not read this image. Try another file.");
    } finally {
      setProcessingImage(false);
    }
  }

  function handleImage(event: ChangeEvent<HTMLInputElement>) {
    void selectImage(event.target.files?.[0]);
    event.target.value = "";
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    void selectImage(event.dataTransfer.files[0]);
  }

  function removeImage() {
    setImage(undefined);
    setActiveDemoId(undefined);
    if (fileInput.current) fileInput.current.value = "";
  }

  async function loadDemoCase(demoCase: DemoCase) {
    setError("");
    setProcessingImage(true);
    try {
      const response = await fetch(demoCase.image);
      if (!response.ok) throw new Error("Demo image could not be loaded");
      const blob = await response.blob();
      const file = new File([blob], `order-${demoCase.orderCode}.webp`, {
        type: blob.type || "image/webp",
      });
      setImage(await resizeImage(file));
      setMessage(demoCase.message);
      setOrderCodeHint(demoCase.orderCode);
      setResult(undefined);
      setActiveDemoId(demoCase.id);
      if (fileInput.current) fileInput.current.value = "";
    } catch {
      setError(`Could not load the sample slip for order #${demoCase.orderCode}.`);
      setActiveDemoId(undefined);
    } finally {
      setProcessingImage(false);
    }
  }

  function formatFileSize(bytes: number) {
    return bytes < 1024 * 1024
      ? `${Math.max(1, Math.round(bytes / 1024))} KB`
      : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!message.trim() && !image && !orderCodeHint.trim()) {
      setError("Add an order message, order-code hint, or slip image.");
      return;
    }
    setLoading(true);
    setError("");
    setResult(undefined);
    try {
      const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "";
      const response = await fetch(`${apiUrl}/api/intake/analyze`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          order_code_hint: orderCodeHint.trim() || undefined,
          image_base64: image?.base64,
          mime_type: image?.mimeType,
        }),
      });
      if (!response.ok) throw new Error(await response.text());
      setResult(await response.json());
    } catch {
      setError("Could not analyze this intake. Check that the API is running.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="min-h-screen bg-slate-50">
      <nav className="border-b border-slate-200 bg-white px-6 py-4">
        <div className="mx-auto flex max-w-5xl items-center justify-between">
          <span className="font-semibold text-slate-900">COD Reconciliation Desk</span>
          <Link className="text-sm font-medium text-blue-700" href="/cases">View cases</Link>
        </div>
      </nav>
      <section
        aria-labelledby="problem-heading"
        className="mx-auto max-w-6xl px-6 pt-6"
      >
        <div className="rounded-xl border border-blue-100 bg-blue-50/60 p-5 md:p-6">
          <h1
            className="mb-4 text-lg font-semibold text-slate-900"
            id="problem-heading"
          >
            What problem does this solve? / এটি কোন সমস্যার সমাধান করে?
          </h1>
          <div className="grid gap-4 md:grid-cols-2">
            <article className="rounded-lg bg-white/80 p-4" lang="en">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-blue-700">
                English
              </p>
              <p className="text-sm leading-6 text-slate-700">
                It helps review COD exceptions when order or payment evidence
                arrives outside connected checkout, payment, or courier
                systems. It organizes chat notes and independent slips into
                cases; deterministic rules compare amounts. It complements
                integrated systems—it does not generate slips or verify payment
                claims.
              </p>
            </article>
            <article className="rounded-lg bg-white/80 p-4" lang="bn">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-blue-700">
                বাংলা
              </p>
              <p className="text-sm leading-6 text-slate-700">
                অর্ডার বা পেমেন্টের তথ্য সংযুক্ত চেকআউট, পেমেন্ট বা কুরিয়ার
                সিস্টেমের বাইরে এলে এটি COD-এর ব্যতিক্রমগুলো পর্যালোচনায়
                সাহায্য করে। চ্যাটের নোট ও আলাদা স্লিপকে কেসে সাজায়; নির্দিষ্ট
                সফটওয়্যার নিয়মে টাকার অমিল হিসাব করে। এটি ইন্টিগ্রেটেড
                সিস্টেমের বিকল্প নয়—স্লিপ তৈরি করে না বা পেমেন্টের দাবির
                সত্যতা নিশ্চিত করে না।
              </p>
            </article>
          </div>
        </div>
      </section>
      <div className="mx-auto grid max-w-6xl gap-6 px-6 py-8 md:grid-cols-12">
        <div className="space-y-6 md:col-span-7">
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-2xl font-semibold">Intake</h2>
            <p className="mt-1 text-sm text-slate-500">Provide any combination of order context, a tracking code, and independent proof.</p>
            <form className="mt-6 space-y-5" onSubmit={handleSubmit}>
            <label className="block text-sm font-medium">
              Tracking code (optional)
              <input
                className="mt-2 w-full rounded-lg border border-slate-300 p-3"
                maxLength={32}
                value={orderCodeHint}
                onChange={(event) => setOrderCodeHint(event.target.value)}
                placeholder="Example: 402"
              />
            </label>
            <label className="block text-sm font-medium">
              Order context (optional)
              <textarea
                className="mt-2 min-h-36 w-full rounded-lg border border-slate-300 p-3"
                value={message}
                onChange={(event) => {
                  setMessage(event.target.value);
                  setActiveDemoId(undefined);
                }}
                placeholder="Paste a Banglish/Bangla message or note about this COD exception."
              />
            </label>
            <div>
              <div className="mb-2 flex items-center justify-between">
                <span className="text-sm font-medium">Slip image</span>
                <span className="text-xs text-slate-500">Optional · JPG, PNG, WebP</span>
              </div>
              {image ? (
                <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <Image
                    alt="Selected slip preview"
                    className="h-16 w-16 rounded-lg border border-slate-200 bg-white object-contain"
                    height={64}
                    src={image.previewUrl}
                    unoptimized
                    width={64}
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-slate-800">{image.name}</p>
                    <p className="mt-1 text-xs text-slate-500">{formatFileSize(image.size)} · Ready to upload</p>
                  </div>
                  <button
                    aria-label="Remove selected image"
                    className="rounded-md px-2 py-1 text-sm font-medium text-slate-500 hover:bg-white hover:text-red-600"
                    onClick={removeImage}
                    type="button"
                  >
                    Remove
                  </button>
                </div>
              ) : (
                <label
                  className={`flex min-h-36 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-5 text-center transition ${
                    dragging
                      ? "border-blue-500 bg-blue-50"
                      : "border-slate-300 bg-slate-50 hover:border-blue-400 hover:bg-blue-50/50"
                  } ${processingImage ? "pointer-events-none opacity-60" : ""}`}
                  htmlFor="slip-image"
                  onDragEnter={(event) => {
                    event.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={(event) => {
                    event.preventDefault();
                    setDragging(false);
                  }}
                  onDragOver={(event) => event.preventDefault()}
                  onDrop={handleDrop}
                >
                  <input
                    ref={fileInput}
                    className="sr-only"
                    id="slip-image"
                    type="file"
                    accept="image/*"
                    onChange={handleImage}
                  />
                  <span className="mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-white text-xl text-blue-700 shadow-sm" aria-hidden="true">
                    ↑
                  </span>
                  <span className="text-sm font-medium text-slate-800">
                    {processingImage ? "Preparing image..." : "Drop your slip image here"}
                  </span>
                  <span className="mt-1 text-xs text-slate-500">
                    or <span className="font-semibold text-blue-700">browse files</span> · resized to max 1280px
                  </span>
                </label>
              )}
            </div>
            {error && <p className="text-sm text-red-600">{error}</p>}
            <button className="rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50" disabled={loading || processingImage}>
              {loading ? "Analyzing..." : "Analyze intake"}
            </button>
            </form>
          </section>
          <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-xl font-semibold">Result</h2>
            {!result ? (
              <p className="mt-4 text-sm text-slate-500">The reconciliation result will appear here.</p>
            ) : (
              <div className="mt-5 space-y-4">
                <div className="rounded-lg bg-slate-100 p-4">
                  <div className="text-xs font-semibold uppercase text-slate-500">{result.mismatch_type}</div>
                  <p className="mt-2 font-semibold">{result.follow_up_draft?.headline_bn ?? result.manager_summary}</p>
                  <p className="mt-1 text-sm text-slate-700">{result.manager_summary}</p>
                  <dl className="mt-4 grid grid-cols-3 gap-2 text-sm">
                    <Amount label="Expected COD" value={result.expected_amount} />
                    <Amount label="Collected" value={result.slip_amount} />
                    <Amount label="Gap" value={result.discrepancy_amount} />
                  </dl>
                  <p className="mt-3 text-xs text-slate-500">
                    Slip: {result.slip_type} · Case #{result.case_id}
                  </p>
                  {result.claimed_matches_gap && (
                    <p className="mt-2 text-sm font-medium text-amber-800">
                      The claimed advance equals the gap; it is still unverified.
                    </p>
                  )}
                  {result.claimed_matches_gap === false && (
                    <p className="mt-2 text-sm font-medium text-amber-800">
                      The claimed advance does not equal the gap; verify both amounts.
                    </p>
                  )}
                  {result.duplicate_of_intake_id && (
                    <p className="mt-2 text-sm font-medium text-red-700">
                      Duplicate transaction reference from intake #{result.duplicate_of_intake_id}.
                    </p>
                  )}
                  {result.follow_up_draft?.recommended_action_bn && (
                    <p className="mt-3 rounded-md bg-white p-3 text-sm text-slate-700">
                      {result.follow_up_draft.recommended_action_bn}
                    </p>
                  )}
                  <Link className="mt-3 inline-block text-sm font-semibold text-blue-700" href="/cases">
                    Open case desk
                  </Link>
                </div>
                {result.rider_message && (
                  <CopyBox label="Rider follow-up" value={result.rider_message} />
                )}
                {result.merchant_message && (
                  <CopyBox label="Merchant follow-up" value={result.merchant_message} />
                )}
              </div>
            )}
          </section>
        </div>
        <aside className="md:sticky md:top-4 md:col-span-5 md:self-start">
          <section className="rounded-xl border border-slate-200 bg-white shadow-sm md:flex md:max-h-[calc(100vh-2rem)] md:flex-col">
            <div className="border-b border-slate-100 p-5">
              <h2 className="text-lg font-semibold text-slate-900">Sample cases</h2>
              <p className="mt-1 text-sm text-slate-500">
                Select a case to load its slip and order message.
              </p>
            </div>
            <div className="space-y-3 p-4 md:min-h-0 md:flex-1 md:overflow-y-auto">
              {demoCases.map((demoCase) => (
                <article
                  className={`flex gap-3 rounded-xl border p-3 transition ${
                    activeDemoId === demoCase.id
                      ? "border-blue-500 bg-blue-50/50 ring-1 ring-blue-100"
                      : "border-slate-200 bg-white"
                  }`}
                  key={demoCase.id}
                >
                  <Image
                    alt={`Synthetic slip for order ${demoCase.orderCode}`}
                    className="h-28 w-20 shrink-0 rounded-lg bg-slate-50 object-contain"
                    height={256}
                    src={demoCase.image}
                    width={192}
                  />
                  <div className="flex min-w-0 flex-1 flex-col items-start">
                    <h3 className="font-semibold text-slate-900">{demoCase.title}</h3>
                    <span className={`mt-1 rounded-full border px-2 py-0.5 text-xs font-medium ${demoCase.accent}`}>
                      {demoCase.outcome}
                    </span>
                    <p className="mt-2 text-xs text-slate-500">
                      Order #{demoCase.orderCode} · expected ৳{demoCase.expectedAmount.toLocaleString("en-BD")}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">Slip shows {demoCase.slipAmount}</p>
                    <button
                      className="mt-auto pt-2 text-sm font-semibold text-blue-700 hover:text-blue-900 disabled:cursor-wait disabled:opacity-50"
                      disabled={loading || processingImage}
                      onClick={() => void loadDemoCase(demoCase)}
                      type="button"
                    >
                      {activeDemoId === demoCase.id ? "Selected" : "Try this case"}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        </aside>
      </div>
    </main>
  );
}

function Amount({
  label,
  value,
}: {
  label: string;
  value?: number | string;
}) {
  return (
    <div className="rounded-md bg-white p-2">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="mt-1 font-semibold text-slate-800">
        {value === undefined || value === null ? "—" : `৳${value}`}
      </dd>
    </div>
  );
}

function CopyBox({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-200 p-4">
      <div className="mb-2 flex justify-between text-sm font-semibold">
        <span>{label}</span>
        <button type="button" className="text-blue-700" onClick={() => navigator.clipboard.writeText(value)}>Copy</button>
      </div>
      <p className="text-sm text-slate-700">{value}</p>
    </div>
  );
}
