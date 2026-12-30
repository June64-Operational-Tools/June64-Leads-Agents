import { api, safe } from "@/lib/api";
import { ErrorBox, PageHeader } from "@/components/ui";
import { NumberSetting, Toggle } from "@/components/actions";

export default async function SettingsPage() {
  const [{ data: s, error }, health] = await Promise.all([safe(api.settings()), safe(api.health())]);
  if (error || !s) return (<><PageHeader title="Settings" /><ErrorBox error={error ?? "No data"} /></>);
  return (
    <>
      <PageHeader title="Settings" subtitle="Safety switches for the whole agent team. Changes apply within a minute." />
      <div className="grid lg:grid-cols-2 gap-4">
        <div className="card p-4">
          <div className="label mb-1">Sending</div>
          <Toggle settingKey="paused" value={Boolean(s.paused)} label="Pause everything" hint="Stops all agents from sending or writing. Research continues." />
          <Toggle settingKey="review_mode" value={s.review_mode !== false} label="Review mode" hint="Every batch of new emails waits for your approval in Tasks before sending. Recommended for the first two weeks." />
          <NumberSetting settingKey="daily_send_limit" value={Number(s.daily_send_limit ?? 30)} label="Daily send limit" hint="Total new emails per day across all domains. Start at 30, raise by 10 a week." max={500} />
          <NumberSetting settingKey="max_send_per_domain_per_day" value={Number(s.max_send_per_domain_per_day ?? 25)} label="Per sending domain per day" hint="Protects domain reputation." max={200} />
          <NumberSetting settingKey="bounce_pause_threshold_pct" value={Number(s.bounce_pause_threshold_pct ?? 2)} label="Auto-pause at bounce %" hint="If today's bounce rate passes this, sending pauses and you get an alert." max={20} />
        </div>
        <div className="card p-4">
          <div className="label mb-1">Sales rules</div>
          <NumberSetting settingKey="proposal_approval_threshold_gbp" value={Number(s.proposal_approval_threshold_gbp ?? 10000)} label="Ask before sending proposals above (GBP)" hint="Below this the Closer sends proposals on its own." max={1000000} />
          <NumberSetting settingKey="recontact_after_days" value={Number(s.recontact_after_days ?? 60)} label="Re-contact 'later' leads after (days)" max={365} />
          <div className="mt-4 pt-4 border-t border-border text-sm">
            <div className="label mb-2">Backend</div>
            <div className="flex items-center gap-2"><span className={`h-2 w-2 rounded-full ${health.data?.ok ? "bg-success" : "bg-danger"}`} /><span>{health.data ? `${health.data.db} · v${health.data.version}` : health.error}</span></div>
          </div>
        </div>
      </div>
    </>
  );
}
