// Write endpoints run Python against the local store, so they answer only to a page on this machine.
export function guardLocal(request: Request, url: URL): Response | null {
  if (
    !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) ||
    request.headers.get("origin") !== url.origin
  ) {
    return Response.json({ error: "local_only" }, { status: 403 });
  }
  return null;
}

/** POST with a JSON body from a same-origin local page, or the error response to return. */
export function guardLocalJson(request: Request, url: URL): Response | null {
  if (request.method !== "POST") {
    return new Response(null, { status: 405, headers: { Allow: "POST" } });
  }
  const local = guardLocal(request, url);
  if (local) return local;
  if (request.headers.get("content-type")?.split(";", 1)[0]?.trim() !== "application/json") {
    return Response.json({ error: "expected_json" }, { status: 415 });
  }
  return null;
}
