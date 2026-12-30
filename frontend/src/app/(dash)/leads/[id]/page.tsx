import Link from "next/link";
import { notFound } from "next/navigation";
import { api, safe } from "@/lib/api";
import { fmtDate, fmtMoney, timeAgo, titleCase } from "@/lib/utils";
import { Country, ErrorBox, KV, PageHeader, Pill, Score, Service, Source } from "@/components/ui";
import { ActionButton, TextAction } from "@/components/actions";

export default async function LeadPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { data, error } = await safe(api.lead(id));
  if (error?.includes("404")) notFound();
  if (error || !data) return <ErrorBox error={error ?? "No data"} />;
  const { company: c, contacts, sequences, messages, meetings, deals, events } = data;
  const pendingSeq = sequences.find((s) => s.status === "pending_review");

  return (
    <>
      <div className="text-xs text-muted mb-2"><Link href="/leads" className="hover:text-accent">Leads</Link> / {c.name}</div>
      <PageHeader title={c.name} subtitle={<span className="flex items-center gap-2 flex-wrap"><Pill value={c.status} /><Country code={c.country} /><span>{c.city}</span><span>·</span><span>{titleCase(c.category)}</span>{c.website && <a className="text-accent hover:underline" href={c.website} target="_blank" rel="noreferrer">{c.domain || c.website}</a>}</span>}
        actions={<>
          {pendingSeq && <ActionButton path={`/api/leads/${c.id}/action`} body={{ action: "approve" }} className="btn-success">Approve emails</ActionButton>}
          {["contacted", "qualified"].includes(c.status) && <ActionButton path={`/api/leads/${c.id}/action`} body={{ action: "stop_sequence" }}>Stop sequence</ActionButton>}
          {["later", "rejected"].includes(c.status) && <ActionButton path={`/api/leads/${c.id}/action`} body={{ action: "requalify" }}>Re-judge</ActionButton>}
          <ActionButton path={`/api/leads/${c.id}/action`} body={{ action: "later" }}>Later</ActionButton>
          <ActionButton path={`/api/leads/${c.id}/action`} body={{ action: "reject", reason: "Rejected by human" }} className="btn-danger" confirm="Reject this lead and stop all emails?">Reject</ActionButton>
        </>} />

      <div className="grid lg:grid-cols-3 gap-4">
        <div className="space-y-4">
          <div className="card p-4">
            <div className="label mb-2">Judge</div>
            <div className="flex items-center gap-3 mb-2"><Score value={c.judge_score} /><Pill value={c.judge_fit ?? undefined} /><Service value={c.suggested_offer} /></div>
            <p className="text-sm text-muted leading-relaxed">{c.judge_reason || "Not judged yet."}</p>
            {c.pain_points?.length > 0 && <ul className="mt-3 space-y-1 text-sm list-disc pl-4">{c.pain_points.map((p, i) => <li key={i}>{p}</li>)}</ul>}
          </div>
          <div className="card p-4">
            <div className="label mb-2">Company</div>
            <KV k="Source" v={<Source value={c.source} />} />
            <KV k="Signal" v={c.signal} />
            <KV k="Rating" v={c.rating != null ? `${c.rating} (${c.review_count ?? 0} reviews)` : null} />
            <KV k="Staff" v={c.employee_count} />
            <KV k="Industry" v={c.industry} />
            <KV k="Language" v={c.language} />
            <KV k="Found" v={fmtDate(c.created_at)} />
          </div>
          <div className="card p-4">
            <div className="label mb-2">Contacts ({contacts.length})</div>
            {contacts.length === 0 && <div className="text-faint text-sm">No contacts found.</div>}
            {contacts.map((k) => (
              <div key={k.id} className="py-2 border-b border-border last:border-0 text-sm">
                <div className="font-medium">{k.full_name || "(name unknown)"} {k.is_decision_maker && <span className="pill bg-purple-soft text-purple border-transparent ml-1">decision maker</span>}</div>
                <div className="text-muted">{k.title}</div>
                <div className="mono text-xs flex items-center gap-2 mt-1"><span>{k.email}</span><Pill value={k.email_status} /><span className="text-faint">{k.email_source}</span></div>
              </div>
            ))}
          </div>
        </div>

        <div className="lg:col-span-2 space-y-4">
          {sequences.map((s) => (
            <div key={s.id} className="card p-4">
              <div className="flex items-center justify-between mb-3">
                <div className="label">Email sequence · <Service value={s.offer} /> · {s.language.toUpperCase()} {s.language_mode}</div>
                <div className="flex items-center gap-2"><Pill value={s.status} />{s.next_send_at && <span className="text-faint text-xs">next: {fmtDate(s.next_send_at)}</span>}</div>
              </div>
              <div className="space-y-3">
                {s.steps.map((st) => (
                  <details key={st.step} open={st.step === 1} className="border border-border rounded-md">
                    <summary className="cursor-pointer px-3 py-2 text-sm flex items-center justify-between"><span><span className="text-muted mr-2">Step {st.step} · day +{st.send_after_days}</span><span className="font-medium">{st.subject}</span></span>{s.current_step >= st.step && <Pill value="sent" />}</summary>
                    <pre className="px-3 pb-3 pt-1 text-sm whitespace-pre-wrap font-sans text-muted leading-relaxed">{st.body_text}</pre>
                  </details>
                ))}
              </div>
              {s.hook_asset?.summary && <div className="mt-3 text-xs text-muted"><span className="label">Free audit:</span> {s.hook_asset.summary}</div>}
            </div>
          ))}

          <div className="card p-4">
            <div className="label mb-3">Conversation ({messages.length})</div>
            {messages.length === 0 && <div className="text-faint text-sm">Nothing sent or received yet.</div>}
            <div className="space-y-3">
              {messages.map((m) => (
                <div key={m.id} className={`rounded-md border p-3 text-sm ${m.direction === "in" ? "border-accent/40 bg-accent-soft/40" : "border-border"}`}>
                  <div className="flex items-center justify-between gap-2 text-xs text-muted mb-1">
                    <span>{m.direction === "in" ? `From ${m.from_email}` : `To ${m.to_email}`}{m.step ? ` · step ${m.step}` : ""}</span>
                    <span className="flex items-center gap-2"><Pill value={m.status} />{m.classification && <Pill value={m.classification} />}<span>{timeAgo(m.sent_at || m.received_at || m.created_at)}</span></span>
                  </div>
                  <div className="font-medium">{m.subject}</div>
                  <pre className="whitespace-pre-wrap font-sans text-muted mt-1 leading-relaxed">{m.body_text}</pre>
                  {m.direction === "in" && m.needs_human && (
                    <div className="mt-3 border-t border-border pt-3">
                      <div className="text-xs text-warning mb-2">Needs a human reply{m.ai_draft ? " · AI draft below, edit and send" : ""}</div>
                      <TextAction path={`/api/messages/${m.id}/reply`} body={(text) => ({ text, send: true })} label="Send reply" placeholder={m.ai_draft || "Write a reply…"} rows={4} />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {(meetings.length > 0 || deals.length > 0) && (
            <div className="grid md:grid-cols-2 gap-4">
              <div className="card p-4">
                <div className="label mb-2">Calls</div>
                {meetings.map((m) => (
                  <div key={m.id} className="py-2 border-b border-border last:border-0 text-sm">
                    <div className="flex items-center justify-between"><span>{fmtDate(m.start_at)}</span><Pill value={m.status} /></div>
                    {m.outcome_note && <div className="text-muted text-xs mt-1">Note: {m.outcome_note}</div>}
                    {!m.outcome_note && m.status !== "cancelled" && <div className="mt-2"><TextAction path={`/api/meetings/${m.id}/note`} body={(note) => ({ note })} label="Save note & start proposal" placeholder="e.g. Voice Agent Pro, GBP 2,500 + 450/mo, 50% advance, go-live 10 Feb" rows={2} /></div>}
                  </div>
                ))}
              </div>
              <div className="card p-4">
                <div className="label mb-2">Deals</div>
                {deals.map((d) => (
                  <div key={d.id} className="py-2 border-b border-border last:border-0 text-sm">
                    <div className="flex items-center justify-between"><span className="font-medium">{d.title}</span><Pill value={d.stage} /></div>
                    <div className="text-muted text-xs">{fmtMoney(d.value, d.currency)} + {fmtMoney(d.monthly, d.currency)}/mo · advance {fmtMoney(d.advance_amount, d.currency)}</div>
                    {d.stripe_payment_link && <a className="text-accent text-xs hover:underline" href={d.stripe_payment_link} target="_blank" rel="noreferrer">Payment link</a>}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="card p-4">
            <div className="label mb-2">History</div>
            <ul className="space-y-1 text-xs text-muted">{events.map((e) => <li key={e.id} className="flex justify-between gap-3"><span>{titleCase(e.type.replace(/_/g, " "))}</span><span className="text-faint">{fmtDate(e.created_at)}</span></li>)}</ul>
          </div>
        </div>
      </div>
    </>
  );
}
