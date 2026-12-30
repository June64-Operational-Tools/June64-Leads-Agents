// Server-side API client. Never import this from a client component.
import "server-only";
import { MockHttpError, mockRequest } from "./mock";
import type {
  AgentName,
  AgentRun,
  Company,
  Deal,
  DealAction,
  Health,
  InboxMessage,
  LeadAction,
  LeadDetail,
  LeadsQuery,
  Meeting,
  MetricsDay,
  Overview,
  Paginated,
  SearchPlan,
  SearchPlanInput,
  Settings,
  Task,
} from "./types";

export class ApiError extends Error {
  status: number;
  body?: unknown;
  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

type Query = Record<string, string | number | boolean | undefined | null>;

export function isMockMode(): boolean {
  return process.env.MOCK_API === "1" || !process.env.API_BASE_URL;
}

function cleanQuery(q?: Query): Record<string, string> {
  const out: Record<string, string> = {};
  if (!q) return out;
  for (const [k, v] of Object.entries(q)) {
    if (v === undefined || v === null || v === "") continue;
    out[k] = String(v);
  }
  return out;
}

/**
 * Low-level request. `path` is the backend path (e.g. "/api/leads").
 * Routes to the in-memory mock when API_BASE_URL is unset or MOCK_API=1.
 */
export async function apiRequest<T>(
  method: "GET" | "POST" | "PATCH" | "DELETE",
  path: string,
  opts: { query?: Query; body?: unknown } = {},
): Promise<T> {
  const query = cleanQuery(opts.query);

  if (isMockMode()) {
    try {
      return (await mockRequest(method, path, query, opts.body)) as T;
    } catch (e) {
      if (e instanceof MockHttpError) throw new ApiError(e.status, e.message);
      throw e;
    }
  }

  const base = process.env.API_BASE_URL!.replace(/\/+$/, "");
  const url = new URL(base + (path.startsWith("/") ? path : `/${path}`));
  for (const [k, v] of Object.entries(query)) url.searchParams.set(k, v);

  const headers: Record<string, string> = {
    Accept: "application/json",
    Authorization: `Bearer ${process.env.DASHBOARD_TOKEN ?? ""}`,
  };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(25_000),
    });
  } catch (e) {
    throw new ApiError(503, `Backend unreachable: ${(e as Error).message}`);
  }

  const text = await res.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : typeof data === "string" && data
          ? data.slice(0, 300)
          : res.statusText;
    throw new ApiError(res.status, `API ${res.status}: ${detail}`, data);
  }
  return data as T;
}

// ---------- typed endpoints ----------
export const api = {
  health: () => apiRequest<Health>("GET", "/api/health"),
  overview: () => apiRequest<Overview>("GET", "/api/overview"),
  metricsDaily: (days = 30) => apiRequest<MetricsDay[]>("GET", "/api/metrics/daily", { query: { days } }),

  leads: (q: LeadsQuery = {}) => apiRequest<Paginated<Company>>("GET", "/api/leads", { query: { ...q } }),
  lead: (id: string) => apiRequest<LeadDetail>("GET", `/api/leads/${encodeURIComponent(id)}`),
  leadAction: (id: string, action: LeadAction, reason?: string) =>
    apiRequest<{ ok: boolean }>("POST", `/api/leads/${encodeURIComponent(id)}/action`, { body: { action, reason } }),

  messages: (q: { needs_human?: boolean; direction?: "in" | "out"; page?: number; page_size?: number } = {}) =>
    apiRequest<Paginated<InboxMessage>>("GET", "/api/messages", { query: { ...q } }),
  reply: (id: string, text: string, send: boolean) =>
    apiRequest<{ ok: boolean; message_id: string }>("POST", `/api/messages/${encodeURIComponent(id)}/reply`, { body: { text, send } }),
  classify: (id: string, classification: string) =>
    apiRequest<{ ok: boolean }>("POST", `/api/messages/${encodeURIComponent(id)}/classify`, { body: { classification } }),

  meetings: (status?: string) => apiRequest<Meeting[]>("GET", "/api/meetings", { query: { status } }),
  meetingNote: (id: string, note: string) =>
    apiRequest<{ ok: boolean; deal_id?: string }>("POST", `/api/meetings/${encodeURIComponent(id)}/note`, { body: { note } }),

  deals: (stage?: string) => apiRequest<Deal[]>("GET", "/api/deals", { query: { stage } }),
  dealAction: (id: string, action: DealAction, reason?: string) =>
    apiRequest<{ ok: boolean }>("POST", `/api/deals/${encodeURIComponent(id)}/action`, { body: { action, reason } }),

  tasks: (status: "open" | "done" | "all" = "open") => apiRequest<Task[]>("GET", "/api/tasks", { query: { status } }),
  resolveTask: (id: string, option_key: string, note?: string) =>
    apiRequest<{ ok: boolean }>("POST", `/api/tasks/${encodeURIComponent(id)}/resolve`, { body: { option_key, note } }),

  settings: () => apiRequest<Settings>("GET", "/api/settings"),
  patchSettings: (patch: Partial<Settings>) => apiRequest<{ ok: boolean }>("PATCH", "/api/settings", { body: patch }),

  searchPlans: () => apiRequest<SearchPlan[]>("GET", "/api/search-plans"),
  createSearchPlan: (plan: SearchPlanInput) => apiRequest<SearchPlan>("POST", "/api/search-plans", { body: plan }),
  patchSearchPlan: (id: string, patch: Partial<SearchPlan>) =>
    apiRequest<SearchPlan>("PATCH", `/api/search-plans/${encodeURIComponent(id)}`, { body: patch }),

  runs: (limit = 50) => apiRequest<AgentRun[]>("GET", "/api/runs", { query: { limit } }),
  runAgent: (name: AgentName) => apiRequest<{ ok: boolean; run_id: string }>("POST", `/api/agents/${name}/run`),
};

/** Wraps a server-side fetch so pages can render an error state instead of crashing. */
export async function safe<T>(p: Promise<T>): Promise<{ data: T; error: null } | { data: null; error: string }> {
  try {
    return { data: await p, error: null };
  } catch (e) {
    const msg = e instanceof Error ? e.message : "Unknown error";
    return { data: null, error: msg };
  }
}
