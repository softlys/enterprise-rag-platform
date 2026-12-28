import { NextRequest, NextResponse } from "next/server";
import { allowedPath, trustedRequest } from "../../../lib/policy";

const cookie = "folio_session";
const origin = process.env.API_ORIGIN || "http://127.0.0.1:8200";
const auth = ["auth/login", "auth/setup"];
const failure = (status: number, detail: string) => NextResponse.json({ detail }, { status });

async function proxy(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (!allowedPath(path) || !trustedRequest(req.method, req.headers))
    return failure(403, "Request rejected.");
  const endpoint = path.join("/");
  const headers = new Headers();
  const token = req.cookies.get(cookie)?.value;
  if (token) headers.set("authorization", "Bearer " + token);
  const type = req.headers.get("content-type");
  if (type) headers.set("content-type", type);
  const init: RequestInit & { duplex: "half" } = {
    method: req.method,
    headers,
    cache: "no-store",
    redirect: "error",
    signal: req.signal,
    body: req.body,
    duplex: "half",
  };
  try {
    const response = await fetch(origin + "/api/v1/" + endpoint + req.nextUrl.search, init);
    if (
      endpoint === "auth/logout" &&
      req.method === "POST" &&
      (response.ok || response.status === 401)
    ) {
      const res = NextResponse.json({ ok: true }, { headers: { "cache-control": "no-store" } });
      res.cookies.set(cookie, "", {
        httpOnly: true,
        secure: process.env.COOKIE_SECURE === "true",
        sameSite: "strict",
        path: "/",
        maxAge: 0,
      });
      return res;
    }
    if (response.ok && auth.includes(endpoint)) {
      const { access_token, user } = await response.json();
      if (!access_token) return failure(502, "Invalid login response.");
      const res = NextResponse.json(user, { headers: { "cache-control": "no-store" } });
      res.cookies.set(cookie, access_token, {
        httpOnly: true,
        secure: process.env.COOKIE_SECURE === "true",
        sameSite: "strict",
        path: "/",
      });
      return res;
    }
    const outgoing = new Headers({ "cache-control": "no-store", "x-accel-buffering": "no" });
    for (const key of ["content-type", "x-request-id", "retry-after"]) {
      const value = response.headers.get(key);
      if (value) outgoing.set(key, value);
    }
    return new Response(response.body, { status: response.status, headers: outgoing });
  } catch {
    return failure(502, "Unable to reach the knowledge service. Check the API connection.");
  }
}
export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
