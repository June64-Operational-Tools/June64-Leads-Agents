import { api, safe } from "@/lib/api";
import { timeAgo } from "@/lib/utils";
import { Empty, ErrorBox, LeadLink, PageHeader, Pill } from "@/components/ui";
import { ActionButton, TextAction } from "@/components/actions";
import { CLASSIFICATIONS } from "@/lib/constants";

export default async function InboxPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const view = sp.view === "all" ? "all" : "needs_human";
  const { data, error } = await safe(api.messages(view === "all" ? { direction: "in", page_size: 100 } : { needs_human: true, page_size: 100 }));
  return (
    <>
      <PageHeader title="Inbox" subtitle="Replies from prospects. The SDR answers most of them; these are the ones waiting for you."
        actions={<div className="flex gap-1"><a className={`btn btn-sm ${view === "needs_human" ? "btn-primary" : ""}`} href="/inbox">Needs you</a><a className={`btn btn-sm ${view === "all" ? "btn-primary" : ""}`} href="/inbox?view=all">All replies</a></div>} />
      {error && <ErrorBox error={error} />}
      {data && data.items.length === 0 && <Empty title={view === "all" ? "No replies yet" : "Nothing needs you"} body={view === "all" ? "Replies will appear here as soon as prospects answer." : "The SDR is handling every open conversation."} />}
      <div className="space-y-3">
        {data?.items.map((m) => (
          <div key={m.id} className="card p-4">
            <div className="flex items-center justify-between gap-3 text-xs text-muted mb-1">
              <span className="flex items-center gap-2"><LeadLink id={m.company_id} name={m.company_name} /><span>·</span><span>{m.contact_name || m.from_email}</span></span>
              <span className="flex items-center gap-2">{m.classification && <Pill value={m.classification} />}{m.needs_human && <Pill value="open" />}<span>{timeAgo(m.received_at || m.created_at)}</span></span>
            </div>
            <div className="font-medium text-sm">{m.subject}</div>
            <pre className="whitespace-pre-wrap font-sans text-sm text-muted mt-1 leading-relaxed">{m.body_text}</pre>
            {m.needs_human && (
              <div className="mt-3 border-t border-border pt-3 grid md:grid-cols-3 gap-3">
                <div className="md:col-span-2">
                  <div className="text-xs text-muted mb-1">{m.ai_draft ? "AI draft (edit if needed):" : "Your reply:"}</div>
                  <TextAction path={`/api/messages/${m.id}/reply`} body={(text) => ({ text, send: true })} label="Send reply" placeholder={m.ai_draft || "Write a reply…"} rows={4} />
                </div>
                <div>
                  <div className="text-xs text-muted mb-1">Or mark as:</div>
                  <div className="flex flex-wrap gap-1">{CLASSIFICATIONS.map((c) => <ActionButton key={c} path={`/api/messages/${m.id}/classify`} body={{ classification: c }} className="btn-ghost">{c.replace(/_/g, " ")}</ActionButton>)}</div>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
