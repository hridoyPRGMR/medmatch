import Link from "next/link";
import type { ReactNode } from "react";

export type Tone = "good" | "bad" | "warn" | "muted";

export const tones: Record<Tone, { soft: string; icon: string }> = {
  good: { soft: "border-emerald-200 bg-emerald-50", icon: "bg-[#0aac23]" },
  bad: { soft: "border-red-200 bg-red-50", icon: "bg-[#dc3c3d]" },
  warn: { soft: "border-amber-200 bg-amber-50", icon: "bg-[#fbb315]" },
  muted: { soft: "border-slate-200 bg-slate-50", icon: "bg-slate-400" },
};

const paths = {
  check: "M5 13l4 4L19 7",
  cross: "M6 6l12 12M18 6L6 18",
  alert: "M12 7v6m0 4h.01",
  dash: "M6 12h12",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  upload: "M12 16V4m0 0L7 9m5-5l5 5M4 20h16",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  copy: "M9 9h11v11H9zM5 15V4h11",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5m0-8h.01",
};

export function Icon({
  name,
  className = "h-4 w-4",
}: {
  name: keyof typeof paths;
  className?: string;
}) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2.2}
      viewBox="0 0 24 24"
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function StatusDot({ tone }: { tone: Tone }) {
  const icon = { good: "check", bad: "cross", warn: "alert", muted: "dash" } as const;
  return (
    <span
      className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-white ${tones[tone].icon}`}
    >
      <Icon className="h-3.5 w-3.5" name={icon[tone]} />
    </span>
  );
}

export const card = "rounded-2xl border border-slate-200 bg-white shadow-sm";

export function Nav({ active }: { active: "about" | "intake" | "try" | "cases" }) {
  const tab = (name: typeof active, href: string, text: string) => (
    <Link
      aria-current={active === name ? "page" : undefined}
      className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
        active === name
          ? "bg-blue-50 text-blue-700"
          : "text-slate-600 hover:bg-slate-100"
      }`}
      href={href}
    >
      {text}
    </Link>
  );
  return (
    <nav className="sticky top-0 z-10 border-b border-slate-200 bg-white/90 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-3 sm:px-6">
        <span className="flex items-center gap-2 font-semibold text-slate-900">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-lg text-white">
            +
          </span>
          MedMatch
        </span>
        <div className="flex gap-1">
          {tab("about", "/about", "What it solves")}
          {tab("intake", "/intake", "New invoice")}
          {tab("try", "/try", "Test your own")}
          {tab("cases", "/cases", "Case desk")}
        </div>
      </div>
    </nav>
  );
}

export function Page({ children }: { children: ReactNode }) {
  return <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6">{children}</div>;
}
