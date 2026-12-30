import { NextRequest, NextResponse } from "next/server";
import { createSessionToken, sessionCookieOptions } from "@/lib/session";

export const dynamic = "force-dynamic";

function constantTimeEqual(a: string, b: string): boolean {
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  if (ab.length !== bb.length) return false;
  let out = 0;
  for (let i = 0; i < ab.length; i++) out |= ab[i] ^ bb[i];
  return out === 0;
}

export async function POST(req: NextRequest) {
  const expected = process.env.DASHBOARD_PASSWORD;
  if (!expected) {
    return NextResponse.json({ error: "DASHBOARD_PASSWORD is not configured on the server." }, { status: 500 });
  }
  let password = "";
  try {
    const body = (await req.json()) as { password?: string };
    password = String(body.password ?? "");
  } catch {
    return NextResponse.json({ error: "Invalid request" }, { status: 400 });
  }
  if (!password || !constantTimeEqual(password, expected)) {
    await new Promise((r) => setTimeout(r, 400)); // slow down brute force a little
    return NextResponse.json({ error: "Wrong password" }, { status: 401 });
  }
  const token = await createSessionToken();
  const res = NextResponse.json({ ok: true });
  res.cookies.set({ ...sessionCookieOptions, value: token });
  return res;
}

/** Dev-only convenience: GET /api/login?p=<password>&next=/ sets the session cookie and redirects (for local screenshots). Disabled in production. */
export async function GET(req: NextRequest) {
  if (process.env.NODE_ENV === "production") return NextResponse.json({ error: "Not found" }, { status: 404 });
  const expected = process.env.DASHBOARD_PASSWORD;
  const p = req.nextUrl.searchParams.get("p") ?? "";
  if (!expected || !p || !constantTimeEqual(p, expected)) return NextResponse.json({ error: "Wrong password" }, { status: 401 });
  const token = await createSessionToken();
  const res = NextResponse.redirect(new URL(req.nextUrl.searchParams.get("next") || "/", req.url));
  res.cookies.set({ ...sessionCookieOptions, value: token });
  return res;
}
