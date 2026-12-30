import { api, safe } from "@/lib/api";
import { fmtDate } from "@/lib/utils";
import { Empty, ErrorBox, LeadLink, PageHeader, Pill } from "@/components/ui";
import { TextAction } from "@/components/actions";

export default async function MeetingsPage() {
  const { data, error } = await safe(api.meetings());
  const upcoming = (data ?? []).filter((m) => ["scheduled", "rescheduled"].includes(m.status));
  const past = (data ?? []).filter((m) => !["scheduled", "rescheduled"].includes(m.status));
  return (
    <>
      <PageHeader title="Meetings" subtitle="Discovery calls booked by the SDR. After each call, add your 2-line note and the Closer sends the proposal." />
      {error && <ErrorBox error={error} />}
      {data && data.length === 0 && <Empty title="No calls booked yet" body="When a prospect books a call, it appears here with a pre-call brief." />}
      {upcoming.length > 0 && <div className="label mb-2">Upcoming ({upcoming.length})</div>}
      <div className="space-y-3 mb-6">
        {upcoming.map((m) => (
          <div key={m.id} className="card p-4">
            <div className="flex items-center justify-between gap-3">
              <div><div className="font-medium">{m.company_name ? <LeadLink id={m.company_id} name={m.company_name} /> : m.attendee_name}</div><div className="text-muted text-sm">{fmtDate(m.start_at)} · {m.timezone} · {m.attendee_name} ({m.attendee_email})</div></div>
              <div className="flex items-center gap-2"><Pill value={m.status} />{m.join_url && <a className="btn btn-sm btn-primary" href={m.join_url} target="_blank" rel="noreferrer">Join</a>}</div>
            </div>
            {m.brief && <pre className="whitespace-pre-wrap font-sans text-sm text-muted mt-3 p-3 bg-surface-2 rounded-md leading-relaxed">{m.brief}</pre>}
            <div className="mt-3"><div className="text-xs text-muted mb-1">After the call, your 2-line note:</div><TextAction path={`/api/meetings/${m.id}/note`} body={(note) => ({ note })} label="Save note & start proposal" placeholder="e.g. Voice Agent Pro, GBP 2,500 + 450/mo, 50% advance, go-live 10 Feb" rows={2} /></div>
          </div>
        ))}
      </div>
      {past.length > 0 && <div className="label mb-2">Past ({past.length})</div>}
      <div className="card overflow-auto">
        {past.length > 0 && (
          <table className="tbl"><thead><tr><th>When</th><th>Company</th><th>Attendee</th><th>Status</th><th>Note</th></tr></thead>
            <tbody>{past.map((m) => <tr key={m.id}><td className="whitespace-nowrap">{fmtDate(m.start_at)}</td><td>{m.company_name ? <LeadLink id={m.company_id} name={m.company_name} /> : "—"}</td><td className="text-muted">{m.attendee_name}</td><td><Pill value={m.status} /></td><td className="text-muted">{m.outcome_note || "—"}</td></tr>)}</tbody></table>
        )}
      </div>
    </>
  );
}
