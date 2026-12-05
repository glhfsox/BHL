import { rmSync } from "node:fs";
import { resolve } from "node:path";

import { dbFileExists, repoRoot, resolveDbPath } from "@/monitor/sqlite-source";

import { PYTHON, runPython } from "./python.server";
import { ServiceError, snapshot, startService, stopAll, stopService } from "./services.server";
import {
  SERVICE_NAMES,
  type InboxReply,
  type ResetReply,
  type ServiceName,
  type ServicesReply,
  type StartOptions,
  type StepResult,
} from "./types";

const MAX_TEXT = 1000;

function fail(error: string, status: number): Response {
  return Response.json({ error }, { status });
}

function isService(name: string): name is ServiceName {
  return (SERVICE_NAMES as readonly string[]).includes(name);
}

async function readJson(request: Request): Promise<Record<string, unknown> | null> {
  try {
    const body: unknown = await request.json();
    return typeof body === "object" && body !== null && !Array.isArray(body)
      ? (body as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

/** A number within bounds; undefined when absent, null when invalid. */
function numberField(
  value: unknown,
  min: number,
  max: number,
  int = false,
): number | undefined | null {
  if (value === undefined || value === null) return undefined;
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (value < min || value > max || (int && !Number.isInteger(value))) return null;
  return value;
}

function parseStartOptions(body: Record<string, unknown>): StartOptions | null {
  const speed = numberField(body["speed"], 0.01, 100_000);
  const pace = numberField(body["pace"], 0.01, 3600);
  const seed = numberField(body["seed"], 0, 2 ** 31, true);
  if (speed === null || pace === null || seed === null) return null;
  const options: StartOptions = {};
  if (speed !== undefined) options.speed = speed;
  if (pace !== undefined) options.pace = pace;
  if (seed !== undefined) options.seed = seed;
  return options;
}

function servicesReply(): ServicesReply {
  const path = resolveDbPath();
  return {
    services: SERVICE_NAMES.map((name) => snapshot(name)),
    db: { path, exists: dbFileExists(path) },
  };
}

async function step(args: string[], cwd: string): Promise<StepResult> {
  const result = await runPython(args, { cwd, timeoutMs: 60_000 });
  return {
    cmd: `${PYTHON} ${args.join(" ")}`,
    code: result.code,
    output: [result.stdout, result.stderr].filter(Boolean).join("\n").trim(),
  };
}

async function reset(): Promise<Response> {
  await stopAll(SERVICE_NAMES);
  const db = resolveDbPath();
  for (const suffix of ["", "-wal", "-shm"]) {
    try {
      rmSync(db + suffix, { force: true });
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      const reply: ResetReply = {
        ok: false,
        steps: [{ cmd: `delete ${db}${suffix}`, code: null, output: message }],
      };
      return Response.json(reply);
    }
  }
  const root = repoRoot();
  const steps: StepResult[] = [await step(["data/kb/load_kb.py"], root)];
  if (steps[0]?.code === 0) {
    steps.push(
      await step(["-m", "store", "init", "--seed", "seed/demo.json"], resolve(root, "data/store")),
    );
  }
  const reply: ResetReply = { ok: steps.length === 2 && steps.every((s) => s.code === 0), steps };
  return Response.json(reply);
}

const INSERT_SCRIPT = `
import json, sys
sys.path.insert(0, "data/generator")
import gen
text = json.load(sys.stdin)["text"]
conn = gen.connect()
print(json.dumps({"id": gen.insert(conn, {"text": text, "kind": None}), "text": text}))
`;

async function inbox(request: Request): Promise<Response> {
  const body = await readJson(request);
  if (!body) return fail("bad_body", 400);
  const hasText = "text" in body;
  if (hasText === "burst" in body) return fail("bad_body", 400);
  let text = "";
  let burst = 0;
  if (hasText) {
    const value = body["text"];
    if (typeof value !== "string" || !value.trim() || value.length > MAX_TEXT) {
      return fail("bad_body", 400);
    }
    text = value;
  } else {
    const n = numberField(body["burst"], 1, 50, true);
    if (typeof n !== "number") return fail("bad_body", 400);
    burst = n;
  }
  if (!dbFileExists()) return fail("store_missing", 409);

  const root = repoRoot();
  const failure = (error: string, inserted: InboxReply["inserted"] = []) =>
    Response.json({ ok: false, inserted, error } satisfies InboxReply);
  if (hasText) {
    const result = await runPython(["-c", INSERT_SCRIPT], {
      cwd: root,
      stdin: JSON.stringify({ text }),
    });
    if (result.code === 0) {
      try {
        const row = JSON.parse(result.stdout.trim().split("\n").pop() ?? "") as {
          id: number;
          text: string;
        };
        return Response.json({ ok: true, inserted: [row] } satisfies InboxReply);
      } catch {
        // fall through to the error reply
      }
    }
    return failure(result.stderr.trim() || result.stdout.trim() || "insert failed");
  }
  const result = await runPython(["data/generator/gen.py", "burst", String(burst)], { cwd: root });
  const inserted: { id: number; text: string }[] = [];
  for (const line of result.stdout.split(/\r?\n/)) {
    const m = /^inbox (\d+) \[[^\]]*\] (.*)$/.exec(line);
    if (m) inserted.push({ id: Number(m[1]), text: m[2] ?? "" });
  }
  if (result.code !== 0) return failure(result.stderr.trim() || "burst failed", inserted);
  return Response.json({ ok: true, inserted } satisfies InboxReply);
}

export async function handlePipeline(request: Request, path: string): Promise<Response> {
  const parts = path.split("/");
  if (path === "services") {
    return request.method === "GET" ? Response.json(servicesReply()) : fail("not_found", 404);
  }
  if (request.method === "GET") return fail("not_found", 404);
  if (path === "reset") return reset();
  if (path === "inbox") return inbox(request);
  if (
    parts.length === 3 &&
    parts[0] === "services" &&
    (parts[2] === "start" || parts[2] === "stop")
  ) {
    const name = parts[1] ?? "";
    if (!isService(name)) return fail("not_found", 404);
    if (parts[2] === "stop") return Response.json(stopService(name));
    const body = await readJson(request);
    const options = body ? parseStartOptions(body) : null;
    if (!options) return fail("bad_body", 400);
    if (name !== "intake" && !dbFileExists()) return fail("store_missing", 409);
    try {
      return Response.json(startService(name, options));
    } catch (error) {
      if (error instanceof ServiceError) return fail(error.code, error.status);
      throw error;
    }
  }
  return fail("not_found", 404);
}
