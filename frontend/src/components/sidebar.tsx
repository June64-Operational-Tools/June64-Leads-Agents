"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAV } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { LogoutButton } from "./actions";

const ICONS: Record<string, string> = {
  grid: "▦", users: "◉", inbox: "✉", calendar: "▭", deals: "◆", check: "✓", search: "⌕", activity: "∿", settings: "⚙",
};

export function Sidebar({ openTasks, paused, reviewMode }: { openTasks: number; paused: boolean; reviewMode: boolean }) {
  const path = usePathname();
  return (
    <aside className="w-56 shrink-0 border-r border-border bg-surface flex flex-col h-screen sticky top-0">
      <div className="px-4 py-4 border-b border-border">
        <div className="font-semibold">June64 Sales Agents</div>
        <div className="text-faint text-xs mt-0.5">Team June64 control panel</div>
      </div>
      <nav className="p-2 space-y-0.5 flex-1 overflow-y-auto">
        {NAV.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <Link key={n.href} href={n.href}
              className={cn("flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] transition-colors", active ? "bg-accent-soft text-accent font-medium" : "text-muted hover:bg-surface-2 hover:text-fg")}>
              <span className="w-4 text-center opacity-80">{ICONS[n.icon]}</span>
              <span className="flex-1">{n.label}</span>
              {n.href === "/tasks" && openTasks > 0 && <span className="pill bg-warning-soft text-warning border-transparent h-5 px-1.5">{openTasks}</span>}
            </Link>
          );
        })}
      </nav>
      <div className="p-3 border-t border-border space-y-2 text-xs">
        <div className="flex items-center gap-2">
          <span className={cn("h-2 w-2 rounded-full", paused ? "bg-danger" : "bg-success")} />
          <span className="text-muted">{paused ? "Agents paused" : "Agents running"}</span>
        </div>
        <div className="flex items-center gap-2">
          <span className={cn("h-2 w-2 rounded-full", reviewMode ? "bg-warning" : "bg-success")} />
          <span className="text-muted">{reviewMode ? "Review mode: batches need approval" : "Auto-send on"}</span>
        </div>
        <LogoutButton />
      </div>
    </aside>
  );
}
