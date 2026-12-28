// Never forward user-supplied hosts, redirects or arbitrary cookies to the API.
export function allowedPath(path: string[]) {
  return path.length > 0 && path.every((segment) => /^[a-zA-Z0-9_-]+$/.test(segment));
}
export function trustedRequest(method: string, headers: Headers) {
  if (method === "GET") return true;
  // HTML forms cannot send this header. CORS is disabled on this same-origin proxy.
  return (
    headers.get("x-folio-request") === "1" &&
    (!headers.has("sec-fetch-site") || headers.get("sec-fetch-site") === "same-origin")
  );
}
