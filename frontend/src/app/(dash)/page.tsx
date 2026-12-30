import Link from "next/link";
import { api, safe } from "@/lib/api";
import { FUNNEL_STATUSES, AGENTS } from "@/lib/constants";
import { fmtMoney, timeAgo, titleCase } from "@/lib/utils";
import { Empty, ErrorBox, PageHeader, Pill, Stat } from "@/components/ui";
import { ActionButton } from "@/components/actions";
import { WeekChart } from "@/components/charts";

export default async function OverviewPage() {
  const { data, error } = await safe(api.overview());
  if (error || !data) return (<><PageHeader title="Overview" /><ErrorBox error={error ?? "No data"} /></>);
  const { pipeline, today, week, open_tasks, recent_events, runs, settings, sent_today } = data;
  const max = Math.max(1, ...FUNNEL_STATUSES.map((s) => pipeline[s] ?? 0));

  return (
    <>
      <PageHeader title="Overview" subtitle={`Today ${today.day} · ${settings.paused ? "PAUSED" : "running"} · ${settings.review_mode ? "review mode" : "auto-send"}`}
        actions={<>
          <ActionButton path="/api/agents/scout/run">Run Scout now</ActionButton>
          <ActionButton path="/api/agents/manager/run">Send daily summary</ActionButton>
        </>} />

      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3 mb-5">
        <Stat label="Found today" value={today.found} />
        <Stat label="Qualified today" value={today.qualified} tone="accent" />
        <Stat label="Sent today" value={`${sent_today} / ${settings.daily_send_limit}`} hint="daily limit" />
        <Stat label="Replies today" value={today.replies} hint={`${today.positive} positive`} tone={today.positive ? "success" : undefined} />
        <Stat label="Calls booked" value={today.meetings} tone={today.meetings ? "success" : undefined} />
        <Stat label="Revenue today" value={fmtMoney(today.revenue)} hint={`${today.deals_won} deals won`} tone={today.deals_won ? "success" : undefined} />
      </div>

      <div className="grid lg:grid-cols-3 gap-4 mb-5">
        <div className="card p-4 lg:col-span-1">
          <div className="label mb-3">Pipeline</div>
          <div className="space-y-2">
            {FUNNEL_STATUSES.map((s) => (
              <Link key={s} href={`/leads?status=${s}`} className="block group">
                <div className="flex justify-between text-sm"><span className="group-hover:text-accent">{titleCase(s)}</span><span className="tabular-nums text-muted">{pipeline[s] ?? 0}</span></div>
                <div className="h-1.5 bg-surface-2 rounded mt-1 overflow-hidden"><div className="h-full bg-accent rounded" style={{ width: `${Math.round(((pipeline[s] ?? 0) / max) * 100)}%` }} /></div>
              </Link>
            ))}
            <div className="flex justify-between text-xs text-muted pt-2 border-t border-border"><span>Rejected / later</span><span>{pipeline.rejected} / {pipeline.later}</span></div>
          </div>
        </div>
        <div className="card p-4 lg:col-span-2">
          <div className="label mb-3">Last 7 days</div>
          <WeekChart days={week} />
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <div className="card p-4">
          <div className="flex items-center justify-between mb-3"><div className="label">Needs you ({open_tasks.length})</div><Link href="/tasks" className="text-xs text-accent hover:underline">All tasks</Link></div>
          {open_tasks.length === 0 ? <div className="text-faint text-sm">Nothing waiting. The agents are handling it.</div> : (
            <ul className="space-y-2">
              {open_tasks.slice(0, 6).map((t) => (
                <li key={t.id} className="text-sm">
                  <Link href="/tasks" className="hover:text-accent">{t.title}</Link>
                  <div className="text-faint text-xs">{titleCase(t.type.replace(/_/g, " "))} · {timeAgo(t.created_at)}</div>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="card p-4">
          <div className="label mb-3">Recent activity</div>
          {recent_events.length === 0 ? <div className="text-faint text-sm">No events yet.</div> : (
            <ul className="space-y-2">
              {recent_events.slice(0, 10).map((e) => (
                <li key={e.id} className="text-sm flex justify-between gap-3">
                  <span className="truncate">{e.company_id && e.company_name ? <Link href={`/leads/${e.company_id}`} className="hover:text-accent">{e.company_name}</Link> : e.summary} <span className="text-muted">· {titleCase(e.type.replace(/_/g, " "))}</span></span>
                  <span className="text-faint text-xs shrink-0">{timeAgo(e.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="card p-4">
          <div className="flex items-center justify-between mb-3"><div className="label">Agents</div><Link href="/runs" className="text-xs text-accent hover:underline">Run log</Link></div>
          <ul className="space-y-1.5">
            {AGENTS.map((a) => {
              const last = runs.find((r) => r.agent === a.name);
              return (
                <li key={a.name} className="flex items-center justify-between text-sm">
                  <span>{a.label} <span className="text-faint text-xs">{last ? timeAgo(last.started_at) : "never"}</span></span>
                  <span className="flex items-center gap-2">{last && <Pill value={last.status} />}<ActionButton path={`/api/agents/${a.name}/run`} className="btn-ghost">Run</ActionButton></span>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
      {pipeline.new + pipeline.researched + pipeline.qualified === 0 && <div className="mt-4"><Empty title="Pipeline is empty" body="Run the Scout to start finding businesses." /></div>}
    </>
  );
}
