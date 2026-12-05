import { copyFile, mkdtemp, readFile, readdir, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { repoRoot } from "@/monitor/sqlite-source";

import { KB_SKIP_FILES, isKbFileName, replaceSection, splitSections } from "./kb-sections";
import { runPython } from "./python.server";
import type { KbEditBody, KbReply, KbSaveReply, KbValidateReply } from "./types";

const MAX_RAW = 100_000;
const kbDir = () => join(repoRoot(), "data", "kb");

async function kbFileNames(): Promise<string[]> {
  const names = await readdir(kbDir());
  return names.filter((n) => n.endsWith(".md") && !KB_SKIP_FILES.has(n)).sort();
}

const bad = (error: string, status = 400) => Response.json({ error }, { status });

function parseBody(value: unknown): KbEditBody | null {
  if (!value || typeof value !== "object") return null;
  const { file, slug, raw } = value as Record<string, unknown>;
  if (typeof file !== "string" || typeof slug !== "string" || typeof raw !== "string") return null;
  return { file, slug, raw };
}

// Saves write the real files and the real store, so they run one at a time.
let lock: Promise<unknown> = Promise.resolve();
function serialized<T>(job: () => Promise<T>): Promise<T> {
  const run = lock.then(job, job);
  lock = run.catch(() => undefined);
  return run;
}

type Prepared = { body: KbEditBody; original: string; updated: string };

async function prepare(request: Request): Promise<Prepared | Response> {
  const body = parseBody(await request.json().catch(() => null));
  if (!body) return bad("bad_body");
  if (!isKbFileName(body.file)) return bad("bad_file");
  if (body.raw.length > MAX_RAW || !body.raw.startsWith("## ")) return bad("bad_raw");
  let original: string;
  try {
    original = await readFile(join(kbDir(), body.file), "utf8");
  } catch {
    return bad("bad_file");
  }
  let updated: string;
  try {
    updated = replaceSection(original, body.slug, body.raw);
  } catch {
    return bad("bad_slug");
  }
  return { body, original, updated };
}

/** The loader's last stderr line, without the "load_kb: nothing changed: " prefix. */
function lastError(stderr: string): string {
  const found = stderr.split(/\r?\n/).filter((l) => l.trim());
  const line = found.length ? found[found.length - 1]! : "validation failed";
  return line.replace(/^(load_kb: nothing changed: |.*LoadError: )/, "");
}

async function validate(file: string, updated: string): Promise<KbValidateReply> {
  const dir = await mkdtemp(join(tmpdir(), "bhl-kb-"));
  try {
    for (const name of await kbFileNames()) await copyFile(join(kbDir(), name), join(dir, name));
    await writeFile(join(dir, file), updated, "utf8");
    // With -c, sys.argv is ["-c", kb module dir, temp dir].
    const result = await runPython(
      [
        "-c",
        "import sys; sys.path.insert(0, sys.argv[1]); import load_kb; from pathlib import Path; load_kb.parse(Path(sys.argv[2]))",
        kbDir(),
        dir,
      ],
      { cwd: repoRoot() },
    );
    if (result.code === 0) return { ok: true };
    return { ok: false, error: lastError(result.stderr) };
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

export async function handleKb(request: Request, path: string): Promise<Response> {
  if (path === "kb") {
    if (request.method !== "GET") return bad("method_not_allowed", 405);
    const files: KbReply["files"] = [];
    for (const name of await kbFileNames()) {
      const text = await readFile(join(kbDir(), name), "utf8");
      let sections: KbReply["files"][number]["sections"] = [];
      try {
        sections = splitSections(name, text).sections.map(({ chunk: _chunk, ...s }) => s);
      } catch {
        // A file with a broken heading still lists, without sections.
      }
      files.push({ name, sections });
    }
    return Response.json({ files } satisfies KbReply);
  }
  if (path !== "kb/validate" && path !== "kb/save") return bad("not_found", 404);
  if (request.method !== "POST") return bad("method_not_allowed", 405);

  const prepared = await prepare(request);
  if (prepared instanceof Response) return prepared;
  if (path === "kb/validate") {
    return Response.json(await validate(prepared.body.file, prepared.updated));
  }

  return serialized(async () => {
    const { body, original, updated } = prepared;
    const checked = await validate(body.file, updated);
    if (!checked.ok) {
      return Response.json(
        { ok: false, error: checked.error, loaderOutput: "" } satisfies KbSaveReply,
        { status: 422 },
      );
    }
    const target = join(kbDir(), body.file);
    await writeFile(target, updated, "utf8");
    const loaded = await runPython([join(kbDir(), "load_kb.py")], { cwd: repoRoot() });
    if (loaded.code !== 0) {
      await writeFile(target, original, "utf8");
      return Response.json({
        ok: false,
        error: loaded.stderr.trim() || "loader failed",
        loaderOutput: loaded.stdout,
      } satisfies KbSaveReply);
    }
    return Response.json({ ok: true, loaderOutput: loaded.stdout } satisfies KbSaveReply);
  });
}
