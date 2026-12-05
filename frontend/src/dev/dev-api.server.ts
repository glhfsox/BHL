import { guardLocal, guardLocalJson } from "@/monitor/local-guard.server";

// /api/dev/*: local developer tools behind the /dev page. Every route answers only to
// a same-origin page on this machine; POSTs must carry JSON.
export async function handleDev(request: Request, url: URL): Promise<Response> {
  const rejected =
    request.method === "GET" ? guardLocal(request, url) : guardLocalJson(request, url);
  if (rejected) return rejected;
  const path = url.pathname.slice("/api/dev/".length);
  try {
    if (path === "kb" || path.startsWith("kb/")) {
      const { handleKb } = await import("./kb.server");
      return await handleKb(request, path);
    }
    const { handlePipeline } = await import("./pipeline.server");
    return await handlePipeline(request, path);
  } catch (error) {
    console.error("dev api failed", error);
    return Response.json({ error: "internal" }, { status: 500 });
  }
}
