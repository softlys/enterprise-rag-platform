export async function request(path: string, method = "GET", body?: unknown, signal?: AbortSignal) {
  const upload = body instanceof FormData;
  const response = await fetch("/api" + path, {
    method,
    signal,
    cache: "no-store",
    headers: {
      "X-Folio-Request": "1",
      ...(!upload && body ? { "Content-Type": "application/json" } : {}),
    },
    body: upload ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/"))
      window.dispatchEvent(new Event("folio:expired"));
    const error = await response.json().catch(() => ({}));
    let msg = error.detail;
    if (Array.isArray(msg)) msg = msg.map((e) => [e.loc?.at(-1), e.msg].join(" · ")).join(". ");
    throw new Error(typeof msg === "string" ? msg : "Request failed (" + response.status + ").");
  }
  return response;
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const response = await request(path, method, body, signal);
  if (response.status === 204) return undefined as T;
  const data = await response.text();
  return data ? JSON.parse(data) : (undefined as T);
}
