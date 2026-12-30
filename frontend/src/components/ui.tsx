import Link from "next/link";
import type { ReactNode } from "react";
import { cn, flagEmoji, titleCase } from "@/lib/utils";
import { SERVICE_LABELS, SOURCE_LABELS } from "@/lib/constants";

const STATUS_TONE: Record<string, string> = {
  new: "bg-surface-2 text-muted",
  researched: "bg-info-soft text-info",
  qualified: "bg-purple-soft text-purple",
  contacted: "bg-accent-soft text-accent",
  replied: "bg-warning-soft text-warning",
  booked: "bg-success-soft text-success",
  proposal: "bg-success-soft text-success",
  customer: "bg-success text-accent-fg",
  rejected: "bg-danger-soft text-danger",
  lost: "bg-danger-soft text-danger",
  unsubscribed: "bg-danger-soft text-danger",
  later: "bg-surface-2 text-muted",
  pending_review: "bg-warning-soft text-warning",
  approved: "bg-info-soft text-info",
  active: "bg-accent-soft text-accent",
  completed: "bg-surface-2 text-muted",
  stopped: "bg-danger-soft text-danger",
  paused: "bg-surface-2 text-muted",
  open: "bg-warning-soft text-warning",
  done: "bg-success-soft text-success",
  ok: "bg-success-soft text-success",
  error: "bg-danger-soft text-danger",
  running: "bg-info-soft text-info",
  scheduled: "bg-info-soft text-info",
  no_show: "bg-danger-soft text-danger",
  cancelled: "bg-surface-2 text-muted",
  interested: "bg-success-soft text-success",
  question: "bg-info-soft text-info",
  objection: "bg-warning-soft text-warning",
  not_now: "bg-surface-2 text-muted",
  not_interested: "bg-danger-soft text-danger",
  unsubscribe: "bg-danger-soft text-danger",
  advance_paid: "bg-success-soft text-success",
  signed: "bg-success-soft text-success",
  proposal_sent: "bg-accent-soft text-accent",
  awaiting_approval: "bg-warning-soft text-warning",
  proposal_draft: "bg-surface-2 text-muted",
  handed_over: "bg-success text-accent-fg",
  sent: "bg-info-soft text-info",
  delivered: "bg-success-soft text-success",
  bounced: "bg-danger-soft text-danger",
  received: "bg-purple-soft text-purple",
  opened: "bg-success-soft text-success",
  failed: "bg-danger-soft text-danger",
  queued: "bg-surface-2 text-muted",
};

export function Pill({ value, className }: { value: string | null | undefined; className?: string }) {
  const v = (value ?? "").toString();
  return <span className={cn("pill border-transparent", STATUS_TONE[v] ?? "bg-surface-2 text-muted", className)}>{titleCase(v.replace(/_/g, " ")) || "—"}</span>;
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "success" | "warning" | "danger" | "accent" }) {
  const t = tone ? { success: "text-success", warning: "text-warning", danger: "text-danger", accent: "text-accent" }[tone] : "";
  return (
    <div className="card p-4">
      <div className="label">{label}</div>
      <div className={cn("text-2xl font-semibold mt-1 tabular-nums", t)}>{value}</div>
      {hint && <div className="text-faint text-xs mt-1">{hint}</div>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 mb-5">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <div className="text-muted text-sm mt-0.5">{subtitle}</div>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Empty({ title, body }: { title: string; body?: string }) {
  return (
    <div className="card p-10 text-center">
      <div className="font-medium">{title}</div>
      {body && <div className="text-muted text-sm mt-1">{body}</div>}
    </div>
  );
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="card p-4 border-danger/40 bg-danger-soft text-danger text-sm">
      <div className="font-medium">Could not load data</div>
      <div className="mt-1 opacity-90">{error}</div>
      <div className="mt-2 text-xs opacity-80">Is the backend running on port 8000 and DASHBOARD_TOKEN matching?</div>
    </div>
  );
}

export function Country({ code }: { code: string | null | undefined }) {
  if (!code) return <span className="text-faint">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5">
      <span>{flagEmoji(code)}</span>
      <span>{code}</span>
    </span>
  );
}

export function Service({ value }: { value: string | null | undefined }) {
  return <span>{value ? SERVICE_LABELS[value] ?? titleCase(value) : "—"}</span>;
}

export function Source({ value }: { value: string | null | undefined }) {
  return <span className="text-muted">{value ? SOURCE_LABELS[value] ?? titleCase(value) : "—"}</span>;
}

export function LeadLink({ id, name }: { id: string; name: string }) {
  return (
    <Link href={`/leads/${id}`} className="font-medium hover:text-accent hover:underline underline-offset-2">
      {name}
    </Link>
  );
}

export function Score({ value }: { value: number | null | undefined }) {
  if (value == null) return <span className="text-faint">—</span>;
  const tone = value >= 75 ? "text-success" : value >= 55 ? "text-accent" : value >= 35 ? "text-warning" : "text-danger";
  return <span className={cn("font-medium tabular-nums", tone)}>{value}</span>;
}

export function KV({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 py-1.5 border-b border-border last:border-0 text-sm">
      <span className="text-muted shrink-0">{k}</span>
      <span className="text-right break-words min-w-0">{v ?? <span className="text-faint">—</span>}</span>
    </div>
  );
}
