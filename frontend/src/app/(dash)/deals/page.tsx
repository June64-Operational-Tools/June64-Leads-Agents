import { api, safe } from "@/lib/api";
import { DEAL_STAGES, DEAL_STAGE_LABELS } from "@/lib/constants";
import { fmtMoney, timeAgo } from "@/lib/utils";
import { Empty, ErrorBox, LeadLink, PageHeader, Pill, Service, Stat } from "@/components/ui";
import { ActionButton } from "@/components/actions";

export default async function DealsPage() {
  const { data, error } = await safe(api.deals());
  const deals = data ?? [];
  const won = deals.filter((d) => ["advance_paid", "handed_over"].includes(d.stage));
  const open = deals.filter((d) => !["advance_paid", "handed_over", "lost"].includes(d.stage));
  const sum = (xs: typeof deals, f: (d: (typeof deals)[number]) => number) => xs.reduce((a, d) => a + f(d), 0);
  return (
    <>
      <PageHeader title="Deals" subtitle="Proposals, contracts and advance payments handled by the Closer." />
      {error && <ErrorBox error={error} />}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-5">
        <Stat label="Open proposals" value={open.length} hint={fmtMoney(sum(open, (d) => d.value))} />
        <Stat label="Won" value={won.length} tone="success" />
        <Stat label="Advance collected" value={fmtMoney(sum(won, (d) => d.advance_amount || 0))} tone="success" />
        <Stat label="Monthly recurring won" value={fmtMoney(sum(won, (d) => d.monthly || 0))} />
      </div>
      {deals.length === 0 && !error && <Empty title="No deals yet" body="Deals are created from your post-call note." />}
      {DEAL_STAGES.map((stage) => {
        const rows = deals.filter((d) => d.stage === stage);
        if (!rows.length) return null;
        return (
          <div key={stage} className="mb-5">
            <div className="label mb-2">{DEAL_STAGE_LABELS[stage]} ({rows.length})</div>
            <div className="card overflow-auto">
              <table className="tbl">
                <thead><tr><th>Company</th><th>Deal</th><th>Value</th><th>Advance</th><th>Age</th><th>Actions</th></tr></thead>
                <tbody>
                  {rows.map((d) => (
                    <tr key={d.id}>
                      <td>{d.company_name ? <LeadLink id={d.company_id} name={d.company_name} /> : "—"}<div className="text-faint text-xs">{d.contact_name}</div></td>
                      <td><div className="font-medium">{d.title}</div><div className="text-faint text-xs"><Service value={d.service} /></div></td>
                      <td className="whitespace-nowrap">{fmtMoney(d.value, d.currency)}<div className="text-faint text-xs">+ {fmtMoney(d.monthly, d.currency)}/mo</div></td>
                      <td className="whitespace-nowrap">{fmtMoney(d.advance_amount, d.currency)} <span className="text-faint text-xs">({d.advance_pct}%)</span>{d.paid_at && <div className="text-success text-xs">paid {timeAgo(d.paid_at)}</div>}</td>
                      <td className="text-faint text-xs">{timeAgo(d.created_at)}</td>
                      <td>
                        <div className="flex flex-wrap gap-1">
                          {stage === "awaiting_approval" && <ActionButton path={`/api/deals/${d.id}/action`} body={{ action: "approve" }} className="btn-success">Approve & send</ActionButton>}
                          {["proposal_sent", "contract_sent"].includes(stage) && <><ActionButton path={`/api/deals/${d.id}/action`} body={{ action: "resend" }}>Resend</ActionButton><ActionButton path={`/api/deals/${d.id}/action`} body={{ action: "mark_signed" }}>Mark signed</ActionButton></>}
                          {["proposal_sent", "contract_sent", "signed"].includes(stage) && <ActionButton path={`/api/deals/${d.id}/action`} body={{ action: "mark_paid" }} className="btn-success" confirm="Mark the advance as received?">Mark paid</ActionButton>}
                          {stage !== "lost" && !["advance_paid", "handed_over"].includes(stage) && <ActionButton path={`/api/deals/${d.id}/action`} body={{ action: "mark_lost" }} className="btn-danger" confirm="Mark this deal as lost?">Lost</ActionButton>}
                          {d.stripe_payment_link && <a className="btn btn-sm btn-ghost" href={d.stripe_payment_link} target="_blank" rel="noreferrer">Pay link</a>}
                          {d.proposal_pdf_path && <a className="btn btn-sm btn-ghost" href={d.proposal_pdf_path} target="_blank" rel="noreferrer">Proposal</a>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
      {deals.some((d) => d.stage === "lost") && <div className="text-faint text-xs">Lost deals are listed above under “Lost”.</div>}
      {deals.length > 0 && (() => { const l = deals.filter((d) => d.stage === "lost"); return l.length ? <div><div className="label mb-2">Lost ({l.length})</div><div className="card p-3 text-sm text-muted">{l.map((d) => <div key={d.id}>{d.company_name} · {d.title}</div>)}</div></div> : null; })()}
    </>
  );
}
