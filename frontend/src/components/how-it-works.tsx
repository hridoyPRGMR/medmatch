"use client";

import { useState } from "react";
import { Icon, StatusDot } from "@/components/ui";

const steps = [
  {
    icon: "upload",
    title: "Add an invoice",
    text: "Pick a sample (the eye button shows it first), or add an invoice.",
  },
  {
    icon: "eye",
    title: "AI reads it",
    text: "Items, quantities, rates, discount, VAT, expiry and total are read from the file.",
  },
  {
    icon: "copy",
    title: "3-way match",
    text: "It is compared with the purchase order and the goods received note.",
  },
  {
    icon: "check",
    title: "You decide",
    text: "See what differs. Save it to the case desk to follow up.",
  },
] as const;

const verdicts = [
  { tone: "good", text: "Matches" },
  { tone: "bad", text: "Difference found" },
  { tone: "warn", text: "Check by hand" },
] as const;

export function HowItWorks() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        aria-haspopup="dialog"
        className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1.5 text-sm font-semibold text-blue-700 hover:bg-blue-100"
        onClick={() => setOpen(true)}
        type="button"
      >
        <Icon name="info" /> How it works
      </button>
      {open && (
        <dialog
          aria-labelledby="how-it-works-title"
          className="m-auto max-h-[90vh] w-[min(34rem,95vw)] rounded-2xl p-0 shadow-2xl backdrop:bg-slate-900/60"
          onClick={(event) => {
            // A click on the dialog element itself is a click on the backdrop.
            if (event.target === event.currentTarget) event.currentTarget.close();
          }}
          onClose={() => setOpen(false)}
          ref={(node) => {
            if (node && !node.open) node.showModal();
          }}
        >
          <div className="p-6">
            <div className="flex items-center justify-between gap-3">
              <h2
                className="text-lg font-semibold text-slate-900"
                id="how-it-works-title"
              >
                How it works
              </h2>
              <form method="dialog">
                <button
                  aria-label="Close"
                  className="rounded-lg border border-slate-300 p-2 hover:bg-slate-50"
                >
                  <Icon name="cross" />
                </button>
              </form>
            </div>
            <ol className="mt-5">
              {steps.map((step, index) => (
                <li className="relative flex gap-4 pb-6 last:pb-0" key={step.title}>
                  {index < steps.length - 1 && (
                    <span className="absolute top-10 bottom-0 left-5 w-px bg-blue-200" />
                  )}
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-blue-100 text-blue-700">
                    <Icon className="h-5 w-5" name={step.icon} />
                  </span>
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900">
                      {index + 1}. {step.title}
                    </h3>
                    <p className="mt-0.5 text-sm text-slate-600">{step.text}</p>
                  </div>
                </li>
              ))}
            </ol>
            <ul className="mt-6 flex flex-wrap gap-x-5 gap-y-2 border-t border-slate-200 pt-4">
              {verdicts.map((verdict) => (
                <li
                  className="flex items-center gap-2 text-sm text-slate-700"
                  key={verdict.text}
                >
                  <StatusDot tone={verdict.tone} /> {verdict.text}
                </li>
              ))}
            </ul>
          </div>
        </dialog>
      )}
    </>
  );
}
