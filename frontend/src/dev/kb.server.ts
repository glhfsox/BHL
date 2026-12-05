// Agent B: KB editor endpoints (GET kb, POST kb/validate, POST kb/save).
export async function handleKb(_request: Request, _path: string): Promise<Response> {
  return Response.json({ error: "not_found" }, { status: 404 });
}
