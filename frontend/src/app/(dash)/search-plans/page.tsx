import { api, safe } from "@/lib/api";
import { timeAgo } from "@/lib/utils";
import { Country, Empty, ErrorBox, PageHeader, Service, Source } from "@/components/ui";
import { ActionButton } from "@/components/actions";

export default async function SearchPlansPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const sp = await searchParams;
  const { data, error } = await safe(api.searchPlans());
  const plans = data ?? [];
  const filter = sp.source || "";
  const shown = (filter ? plans.filter((p) => p.source === filter) : plans).slice(0, 300);
  const sources = Array.from(new Set(plans.map((p) => p.source)));
  const totals = { plans: plans.length, enabled: plans.filter((p) => p.enabled).length, results: plans.reduce((a, p) => a + p.results_total, 0), qualified: plans.reduce((a, p) => a + p.qualified_total, 0), booked: plans.reduce((a, p) => a + p.booked_total, 0) };
  return (
    <>
      <PageHeader title="Search plans" subtitle={`${totals.enabled} of ${totals.plans} plans enabled · ${totals.results} found · ${totals.qualified} qualified · ${totals.booked} booked`}
        actions={<><ActionButton path="/api/agents/strategist/run">Regenerate plans</ActionButton><ActionButton path="/api/agents/scout/run" className="btn-primary">Run Scout now</ActionButton></>} />
      {error && <ErrorBox error={error} />}
      <div className="flex flex-wrap gap-1 mb-3"><a className={`btn btn-sm ${!filter ? "btn-primary" : ""}`} href="/search-plans">All</a>{sources.map((s) => <a key={s} className={`btn btn-sm ${filter === s ? "btn-primary" : ""}`} href={`/search-plans?source=${s}`}><Source value={s} /></a>)}</div>
      {plans.length === 0 && !error && <Empty title="No search plans" body="Run the Strategist to generate plans from the ICP config." />}
      {shown.length > 0 && (
        <div className="card overflow-auto max-h-[70vh]">
          <table className="tbl">
            <thead><tr><th>Plan</th><th>Where</th><th>Source</th><th>Offer</th><th>Pri</th><th>Found</th><th>Qualified</th><th>Booked</th><th>Last run</th><th>Enabled</th></tr></thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id} className={p.enabled ? "" : "opacity-50"}>
                  <td className="font-medium">{p.name}</td>
                  <td><Country code={p.country} /> <span className="text-muted">{p.city}</span></td>
                  <td><Source value={p.source} /></td>
                  <td><Service value={p.service} /></td>
                  <td className="tabular-nums">{p.priority}</td>
                  <td className="tabular-nums">{p.results_total}</td>
                  <td className="tabular-nums">{p.qualified_total}</td>
                  <td className="tabular-nums">{p.booked_total}</td>
                  <td className="text-faint text-xs whitespace-nowrap">{p.last_run_at ? timeAgo(p.last_run_at) : "never"}</td>
                  <td><ActionButton path={`/api/search-plans/${p.id}`} method="PATCH" body={{ enabled: !p.enabled }} className="btn-ghost">{p.enabled ? "Disable" : "Enable"}</ActionButton></td>
                </tr>
              ))}
            </tbody>
          </table>
          {plans.length > 300 && <div className="text-faint text-xs p-3">Showing first 300 of {plans.length}. Use the source filter to narrow.</div>}
        </div>
      )}
    </>
  );
}
