import { NextRequest, NextResponse } from "next/server";
import { ApiError, apiRequest } from "@/lib/api";
import { SESSION_COOKIE } from "@/lib/constants";
import { verifySessionToken } from "@/lib/session";

export const dynamic = "force-dynamic";

async function handle(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const ok = await verifySessionToken(req.cookies.get(SESSION_COOKIE)?.value);
  if (!ok) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

  const { path } = await ctx.params;
  const backendPath = "/api/" + path.map(encodeURIComponent).join("/");
  const method = req.method as "GET" | "POST" | "PATCH";
  const query: Record<string, string> = {};
  req.nextUrl.searchParams.forEach((v, k) => (query[k] = v));

  let body: unknown = undefined;
  if (method !== "GET") {
    const text = await req.text();
    if (text) {
      try {
        body = JSON.parse(text);
      } catch {
        return NextResponse.json({ error: "Invalid JSON body" }, { status: 400 });
      }
    }
  }

  try {
    const data = await apiRequest<unknown>(method, backendPath, { query, body });
    return NextResponse.json(data ?? null);
  } catch (e) {
    if (e instanceof ApiError) {
      return NextResponse.json({ error: e.message }, { status: e.status >= 400 && e.status < 600 ? e.status : 502 });
    }
    return NextResponse.json({ error: e instanceof Error ? e.message : "Proxy error" }, { status: 500 });
  }
}

export const GET = handle;
export const POST = handle;
export const PATCH = handle;
