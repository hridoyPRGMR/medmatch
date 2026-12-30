import type { Metadata } from "next";
import Link from "next/link";
import { card, Nav, Page, StatusDot } from "@/components/ui";

export const metadata: Metadata = { title: "What it solves · MedMatch" };

const documents = [
  ["Purchase order", "What we ordered", "bg-[#257de0]"],
  ["Goods received note", "What arrived", "bg-[#00b894]"],
  ["Supplier invoice", "What we are billed", "bg-[#f47230]"],
];

// Figures come from the seeded sample invoices.
const problems = [
  ["Price is higher than agreed", "৳145 → ৳152", "per vial", "+৳1,610.00 billed"],
  ["Billed for goods not received", "16 of 20", "kits arrived", "+৳7,770.00 billed"],
  ["Free bonus strips missing", "12 of 20", "bonus strips", "8 strips owed"],
  ["Agreed discount left out", "5% → 0%", "discount", "+৳1,069.50 billed"],
  ["Stock expires too soon", "< 9 months", "shelf life left", "Flagged by batch"],
  ["Same invoice sent twice", "2×", "one reference", "Second copy flagged"],
];

const steps = [
  ["1", "Upload", "PDF or photo of the invoice"],
  ["2", "Read", "AI transcribes it"],
  ["3", "Check", "Fixed rules do the math"],
  ["4", "Decide", "A person resolves the case"],
];

export default function AboutPage() {
  return (
    <main className="min-h-screen bg-slate-50">
      <Nav active="about" />
      <Page>
        <h1 className="max-w-2xl text-3xl font-semibold text-slate-900">
          Catch billing errors before the supplier is paid
        </h1>
        <p className="mt-2 max-w-2xl text-slate-600">
          For hospital pharmacy and lab reagent purchasing. MedMatch compares
          three documents that are usually checked by hand.
        </p>

        <div className="mt-6 grid gap-3 sm:grid-cols-3">
          {documents.map(([name, question, color]) => (
            <div className={`${card} overflow-hidden`} key={name}>
              <div className={`h-1.5 ${color}`} />
              <div className="p-4">
                <p className="font-semibold text-slate-900">{name}</p>
                <p className="text-sm text-slate-500">{question}</p>
              </div>
            </div>
          ))}
        </div>

        <h2 className="mt-10 text-lg font-semibold text-slate-900">
          Problems it catches
        </h2>
        <p className="text-sm text-slate-500">Examples from the sample data.</p>
        <ul className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {problems.map(([problem, figure, unit, effect]) => (
            <li className={`${card} p-5`} key={problem}>
              <div className="flex items-center gap-2.5">
                <StatusDot tone="bad" />
                <h3 className="text-sm font-semibold text-slate-900">
                  {problem}
                </h3>
              </div>
              <p className="mt-4 text-3xl font-semibold text-slate-900">
                {figure}
              </p>
              <p className="text-xs text-slate-500">{unit}</p>
              <p className="mt-3 border-t border-slate-100 pt-3 text-sm font-medium text-slate-700">
                {effect}
              </p>
            </li>
          ))}
        </ul>

        <h2 className="mt-10 text-lg font-semibold text-slate-900">
          How it works
        </h2>
        <ol className="mt-4 grid gap-3 sm:grid-cols-4">
          {steps.map(([number, name, detail]) => (
            <li className={`${card} p-4`} key={number}>
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-600 text-sm font-semibold text-white">
                {number}
              </span>
              <p className="mt-3 font-semibold text-slate-900">{name}</p>
              <p className="text-sm text-slate-500">{detail}</p>
            </li>
          ))}
        </ol>

        <div className="mt-10 flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-blue-600 p-6 text-white">
          <div>
            <p className="text-lg font-semibold">Try it with a sample invoice</p>
            <p className="text-sm text-blue-100">
              MedMatch flags issues. It does not approve or make payments.
            </p>
          </div>
          <Link
            className="rounded-lg bg-white px-4 py-2 text-sm font-semibold text-blue-700"
            href="/intake"
          >
            Start matching →
          </Link>
        </div>
      </Page>
    </main>
  );
}
