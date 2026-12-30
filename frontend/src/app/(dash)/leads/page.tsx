import Link from "next/link";
import { api, safe } from "@/lib/api";
import { COMPANY_STATUSES, COUNTRIES, COUNTRY_NAMES, SERVICES, SERVICE_LABELS, SOURCES, SOURCE_LABELS } from "@/lib/constants";
import { timeAgo, titleCase, truncate } from "@/lib/utils";
import { Country, Empty, ErrorBox, LeadLink, PageHeader, Pill, Score, Service, Source } from "@/components/ui";

type SP = Record<string, string | string[] | undefined>;
const str = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

export default async function LeadsPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const q = { status: str(sp.status), country: str(sp.country), source: str(sp.source), service: str(sp.service), q: str(sp.q), page: Number(str(sp.page) || 1), page_size: 50 };
  const { data, error } = await safe(api.leads(q));
  const pages = data ? Math.max(1, Math.ceil(data.total / q.page_size)) : 1;
  const link = (p: number) => { const u = new URLSearchParams(); Object.entries({ ...q, page: p }).forEach(([k, v]) => { if (v) u.set(k, String(v)); }); return `/leads?${u}`; };

  return (
    <>
      <PageHeader title="Leads" subtitle={data ? `${data.total} companies` : undefined} />
      <form className="card p-3 mb-4 grid grid-cols-2 md:grid-cols-6 gap-2" method="get">
        <input className="input md:col-span-2" name="q" defaultValue={q.q} placeholder="Search name, domain, city" />
        <select className="input" name="status" defaultValue={q.status}><option value="">Any status</option>{COMPANY_STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}</select>
        <select className="input" name="country" defaultValue={q.country}><option value="">Any country</option>{COUNTRIES.map((c) => <option key={c} value={c}>{COUNTRY_NAMES[c]}</option>)}</select>
        <select className="input" name="service" defaultValue={q.service}><option value="">Any offer</option>{SERVICES.map((s) => <option key={s} value={s}>{SERVICE_LABELS[s]}</option>)}</select>
        <div className="flex gap-2">
          <select className="input" name="source" defaultValue={q.source}><option value="">Any source</option>{SOURCES.map((s) => <option key={s} value={s}>{SOURCE_LABELS[s]}</option>)}</select>
          <button className="btn btn-primary">Filter</button>
        </div>
      </form>
      {error && <ErrorBox error={error} />}
      {data && data.items.length === 0 && <Empty title="No leads match" body="Try removing a filter, or run the Scout." />}
      {data && data.items.length > 0 && (
        <div className="card overflow-auto">
          <table className="tbl">
            <thead><tr><th>Company</th><th>Where</th><th>Category</th><th>Status</th><th>Score</th><th>Offer</th><th>Signal</th><th>Source</th><th>Updated</th></tr></thead>
            <tbody>
              {data.items.map((c) => (
                <tr key={c.id}>
                  <td><LeadLink id={c.id} name={c.name} /><div className="text-faint text-xs">{c.domain || "no website"} · {c.contact_count} contact{c.contact_count === 1 ? "" : "s"}</div></td>
                  <td><Country code={c.country} /><div className="text-faint text-xs">{c.city}</div></td>
                  <td className="text-muted">{titleCase(c.category)}</td>
                  <td><Pill value={c.status} /></td>
                  <td><Score value={c.judge_score} /></td>
                  <td><Service value={c.suggested_offer} /></td>
                  <td className="text-muted max-w-[260px]" title={c.signal}>{truncate(c.signal, 70)}</td>
                  <td><Source value={c.source} /></td>
                  <td className="text-faint text-xs whitespace-nowrap">{timeAgo(c.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && pages > 1 && (
        <div className="flex items-center justify-between mt-3 text-sm text-muted">
          <span>Page {q.page} of {pages}</span>
          <span className="flex gap-2">{q.page > 1 && <Link className="btn btn-sm" href={link(q.page - 1)}>Previous</Link>}{q.page < pages && <Link className="btn btn-sm" href={link(q.page + 1)}>Next</Link>}</span>
        </div>
      )}
    </>
  );
}
