import { api, safe } from "@/lib/api";
import { Sidebar } from "@/components/sidebar";

export const dynamic = "force-dynamic";

export default async function DashLayout({ children }: { children: React.ReactNode }) {
  const [tasks, settings] = await Promise.all([safe(api.tasks("open")), safe(api.settings())]);
  const openTasks = tasks.data?.length ?? 0;
  const paused = Boolean(settings.data?.paused);
  const reviewMode = settings.data?.review_mode !== false;
  return (
    <div className="flex min-h-screen">
      <Sidebar openTasks={openTasks} paused={paused} reviewMode={reviewMode} />
      <main className="flex-1 min-w-0 p-6 max-w-[1400px]">{children}</main>
    </div>
  );
}
