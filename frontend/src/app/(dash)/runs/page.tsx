import { api, safe } from "@/lib/api";
import { AGENTS } from "@/lib/constants";
import { durationMs, fmtDate, timeAgo } from "@/lib/utils";
import { Empty, ErrorBox, PageHeader, Pill } from "@/components/ui";
import { ActionButton } from "@/components/actions";

export default async function RunsPage() {
  const { data, error } = await safe(api.runs(100));
  return (
    <>
      <PageHeader title="Agent runs" subtitle="Every time an agent worked: what it did, how long, and any errors." />
      {error && <ErrorBox error={error} />}
      <div className="card p-3 mb-4 flex flex-wrap gap-2">
        {AGENTS.map((a) => <ActionButton key={a.name} path={`/api/agents/${a.name}/run`} title={a.description}>Run {a.label}</ActionButton>)}
      </div>
      {data && data.length === 0 && <Empty title="No runs yet" body="Start an agent above or wait for the schedule." />}
      {data && data.length > 0 && (
        <div className="card overflow-auto">
          <table className="tbl">
            <thead><tr><th>Agent</th><th>Started</th><th>Took</th><th>Status</th><th>Result</th></tr></thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id}>
                  <td className="font-medium">{AGENTS.find((a) => a.name === r.agent)?.label ?? r.agent}</td>
                  <td className="whitespace-nowrap" title={fmtDate(r.started_at)}>{timeAgo(r.started_at)}</td>
                  <td className="text-muted whitespace-nowrap">{r.finished_at ? durationMs(r.started_at, r.finished_at) : "running"}</td>
                  <td><Pill value={r.status} /></td>
                  <td className="mono text-xs text-muted max-w-[600px] truncate" title={r.error || JSON.stringify(r.stats)}>{r.error ? <span className="text-danger">{r.error}</span> : JSON.stringify(r.stats)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
