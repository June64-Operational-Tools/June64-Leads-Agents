import { api, safe } from "@/lib/api";
import { fmtDate, timeAgo, titleCase } from "@/lib/utils";
import { Empty, ErrorBox, PageHeader, Pill } from "@/components/ui";
import { ActionButton, TextAction } from "@/components/actions";

function Payload({ p }: { p: unknown }) {
  if (!p || typeof p !== "object") return null;
  const o = p as Record<string, unknown>;
  const rows = Object.entries(o).filter(([k, v]) => !["sequence_ids", "message_id", "company_id", "deal_id", "meeting_id"].includes(k) && v != null && String(v).trim() !== "");
  if (!rows.length) return null;
  return <dl className="text-sm mt-2 space-y-1">{rows.map(([k, v]) => <div key={k} className="flex gap-2"><dt className="text-muted shrink-0 w-28">{titleCase(k.replace(/_/g, " "))}</dt><dd className="whitespace-pre-wrap">{typeof v === "string" ? v : JSON.stringify(v)}</dd></div>)}</dl>;
}

export default async function TasksPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const status = sp.status === "done" ? "done" : sp.status === "all" ? "all" : "open";
  const { data, error } = await safe(api.tasks(status));
  return (
    <>
      <PageHeader title="Tasks" subtitle="Decisions the agents need from you. Approve, reject or answer here."
        actions={<div className="flex gap-1">{(["open", "done", "all"] as const).map((s) => <a key={s} className={`btn btn-sm ${status === s ? "btn-primary" : ""}`} href={`/tasks?status=${s}`}>{titleCase(s)}</a>)}</div>} />
      {error && <ErrorBox error={error} />}
      {data && data.length === 0 && <Empty title={status === "open" ? "Nothing waiting for you" : "No tasks"} body={status === "open" ? "The agents will ask here when they need a decision. You also get an email." : undefined} />}
      <div className="space-y-3">
        {data?.map((t) => (
          <div key={t.id} className="card p-4">
            <div className="flex items-start justify-between gap-3">
              <div><div className="font-medium">{t.title}</div><div className="text-faint text-xs mt-0.5">{titleCase(t.type.replace(/_/g, " "))} · {timeAgo(t.created_at)}{t.resolved_at && ` · resolved ${fmtDate(t.resolved_at)}`}</div></div>
              <Pill value={t.status} />
            </div>
            <Payload p={t.payload} />
            {t.status === "open" && (
              <div className="mt-3 flex flex-wrap gap-2">
                {t.options.map((o) => <ActionButton key={o.key} path={`/api/tasks/${t.id}/resolve`} body={{ option_key: o.key }} className={o.key.startsWith("approve") || o.key === "send_draft" || o.key === "resume" ? "btn-success" : o.key.includes("reject") || o.key.includes("lost") || o.key === "close" ? "btn-danger" : ""}>{o.label}</ActionButton>)}
              </div>
            )}
            {t.status === "open" && t.type === "escalation" && <div className="mt-3"><div className="text-xs text-muted mb-1">Or send your own reply:</div><TextAction path={`/api/tasks/${t.id}/resolve`} body={(note) => ({ option_key: "send_custom", note })} label="Send custom reply" rows={3} /></div>}
            {t.status === "open" && t.type === "meeting_outcome" && <div className="mt-3"><div className="text-xs text-muted mb-1">Or add your 2-line note (service, price, advance %, go-live):</div><TextAction path={`/api/meetings/${(t.payload as { meeting_id?: string })?.meeting_id}/note`} body={(note) => ({ note })} label="Save note & start proposal" rows={2} /></div>}
            {t.resolution != null && <div className="text-xs text-muted mt-2">Resolution: {JSON.stringify(t.resolution)}</div>}
          </div>
        ))}
      </div>
    </>
  );
}
