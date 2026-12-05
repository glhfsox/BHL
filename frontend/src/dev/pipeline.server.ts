// Agent A: pipeline endpoints (services, reset, inbox).
export async function handlePipeline(_request: Request, _path: string): Promise<Response> {
  return Response.json({ error: "not_found" }, { status: 404 });
}
