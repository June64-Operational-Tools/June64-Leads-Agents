"use client";

import { useState, useTransition, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { proxy } from "@/lib/client";
import { cn } from "@/lib/utils";

type Method = "POST" | "PATCH";

export function ActionButton({
  path, method = "POST", body, children, className, confirm, onDone, title,
}: {
  path: string; method?: Method; body?: unknown; children: ReactNode; className?: string; confirm?: string; onDone?: () => void; title?: string;
}) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [err, setErr] = useState<string | null>(null);
  return (
    <span className="inline-flex flex-col items-start">
      <button
        type="button"
        title={title}
        className={cn("btn btn-sm", className)}
        disabled={pending}
        onClick={() => {
          if (confirm && !window.confirm(confirm)) return;
          setErr(null);
          start(async () => {
            try {
              await proxy(method, path, { body });
              onDone?.();
              router.refresh();
            } catch (e) {
              setErr(e instanceof Error ? e.message : "Failed");
            }
          });
        }}
      >
        {pending ? "…" : children}
      </button>
      {err && <span className="text-danger text-xs mt-1">{err}</span>}
    </span>
  );
}

export function TextAction({
  path, body, label, placeholder, rows = 3, buttonClass, onDone,
}: { path: string; body: (text: string) => unknown; label: string; placeholder?: string; rows?: number; buttonClass?: string; onDone?: () => void }) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [pending, start] = useTransition();
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <div className="space-y-2">
      <textarea className="input" rows={rows} value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)} />
      <div className="flex items-center gap-3">
        <button
          type="button"
          className={cn("btn btn-sm btn-primary", buttonClass)}
          disabled={pending || text.trim().length < 2}
          onClick={() =>
            start(async () => {
              setMsg(null);
              try {
                await proxy("POST", path, { body: body(text.trim()) });
                setText("");
                setMsg("Done");
                onDone?.();
                router.refresh();
              } catch (e) {
                setMsg(e instanceof Error ? e.message : "Failed");
              }
            })
          }
        >
          {pending ? "Working…" : label}
        </button>
        {msg && <span className={cn("text-xs", msg === "Done" ? "text-success" : "text-danger")}>{msg}</span>}
      </div>
    </div>
  );
}

export function Toggle({ settingKey, value, label, hint }: { settingKey: string; value: boolean; label: string; hint?: string }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  return (
    <div className="flex items-center justify-between gap-4 py-3 border-b border-border last:border-0">
      <div>
        <div className="font-medium">{label}</div>
        {hint && <div className="text-muted text-xs mt-0.5">{hint}</div>}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={value}
        disabled={pending}
        onClick={() => start(async () => { await proxy("PATCH", "/api/settings", { body: { [settingKey]: !value } }); router.refresh(); })}
        className={cn("relative h-6 w-11 rounded-full border transition-colors", value ? "bg-accent border-accent" : "bg-surface-2 border-border-strong", pending && "opacity-60")}
      >
        <span className={cn("absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform", value ? "translate-x-5" : "translate-x-0.5")} />
      </button>
    </div>
  );
}

export function NumberSetting({ settingKey, value, label, hint, min = 0, max = 1000 }: { settingKey: string; value: number; label: string; hint?: string; min?: number; max?: number }) {
  const router = useRouter();
  const [v, setV] = useState(String(value));
  const [pending, start] = useTransition();
  return (
    <div className="flex items-center justify-between gap-4 py-3 border-b border-border last:border-0">
      <div>
        <div className="font-medium">{label}</div>
        {hint && <div className="text-muted text-xs mt-0.5">{hint}</div>}
      </div>
      <div className="flex items-center gap-2">
        <input className="input w-24 text-right" type="number" min={min} max={max} value={v} onChange={(e) => setV(e.target.value)} />
        <button type="button" className="btn btn-sm" disabled={pending || Number(v) === value}
          onClick={() => start(async () => { await proxy("PATCH", "/api/settings", { body: { [settingKey]: Number(v) } }); router.refresh(); })}>
          Save
        </button>
      </div>
    </div>
  );
}

export function LogoutButton() {
  const router = useRouter();
  return (
    <button type="button" className="btn btn-ghost btn-sm w-full justify-start text-muted" onClick={async () => { await fetch("/api/logout", { method: "POST" }); router.replace("/login"); router.refresh(); }}>
      Sign out
    </button>
  );
}
