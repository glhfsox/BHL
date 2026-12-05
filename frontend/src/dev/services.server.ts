import { spawn, type ChildProcess } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, resolve } from "node:path";

import { repoRoot } from "@/monitor/sqlite-source";

import { PYTHON, pythonEnv } from "./python.server";
import type { ServiceName, ServiceStatus, StartOptions } from "./types";

const LOG_LINES = 300;

interface Entry {
  child?: ChildProcess;
  status: ServiceStatus;
  partial: { out: string; err: string };
  stopping?: boolean;
}

export class ServiceError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(code);
  }
}

// Kept on globalThis so a hot reload of this module does not lose the running children.
const globalKey = Symbol.for("bhl.dev.services");
type Registry = { entries: Map<ServiceName, Entry>; exitHooked: boolean };
const g = globalThis as unknown as Record<symbol, Registry | undefined>;
const registry: Registry = (g[globalKey] ??= { entries: new Map(), exitHooked: false });

function entry(name: ServiceName): Entry {
  let e = registry.entries.get(name);
  if (!e) {
    e = { status: { name, running: false, log: [] }, partial: { out: "", err: "" } };
    registry.entries.set(name, e);
  }
  return e;
}

function killTree(child: ChildProcess): void {
  if (child.pid === undefined) return;
  if (process.platform === "win32") {
    spawn("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" }).on(
      "error",
      () => undefined,
    );
  } else {
    child.kill("SIGTERM");
  }
}

if (!registry.exitHooked) {
  registry.exitHooked = true;
  process.on("exit", () => {
    for (const e of registry.entries.values()) if (e.child && e.status.running) killTree(e.child);
  });
}

function push(e: Entry, stream: "out" | "err", chunk: string): void {
  const lines = (e.partial[stream] + chunk).split(/\r?\n/);
  e.partial[stream] = lines.pop() ?? "";
  for (const line of lines) e.status.log.push(line);
  if (e.status.log.length > LOG_LINES) e.status.log.splice(0, e.status.log.length - LOG_LINES);
}

function flush(e: Entry): void {
  for (const stream of ["out", "err"] as const) {
    if (e.partial[stream]) push(e, stream, "\n");
  }
}

interface Command {
  exe: string;
  args: string[];
  cwd: string;
  env: NodeJS.ProcessEnv;
}

function command(name: ServiceName, options: StartOptions): Command {
  const root = repoRoot();
  const env = { PYTHONUNBUFFERED: "1" };
  switch (name) {
    case "intake": {
      const exe = resolve(
        root,
        "ai",
        process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python",
      );
      if (!existsSync(exe)) throw new ServiceError('run "uv sync" in ai/ first', 409);
      const store = resolve(root, "data/store");
      const existing = process.env["PYTHONPATH"];
      return {
        exe,
        args: ["-m", "intake"],
        cwd: resolve(root, "ai"),
        env: pythonEnv({
          ...env,
          PYTHONPATH: existing ? `${store}${delimiter}${existing}` : store,
        }),
      };
    }
    case "generator": {
      // --seed is a top-level flag of gen.py, --pace belongs to the `live` subcommand.
      const args = ["data/generator/gen.py"];
      if (options.seed !== undefined) args.push("--seed", String(options.seed));
      args.push("live", "--pace", String(options.pace ?? 8));
      return { exe: PYTHON, args, cwd: root, env: pythonEnv(env) };
    }
    case "simulator":
      return {
        exe: PYTHON,
        args: ["-m", "sim", "sqlite", "--speed", String(options.speed ?? 60), "--echo"],
        cwd: resolve(root, "data/simulator"),
        env: pythonEnv(env),
      };
  }
}

export function startService(name: ServiceName, options: StartOptions): ServiceStatus {
  const e = entry(name);
  if (e.status.running) throw new ServiceError("already_running", 409);
  const cmd = command(name, options);
  e.status = { name, running: false, log: [] };
  e.partial = { out: "", err: "" };
  e.stopping = false;
  const child = spawn(cmd.exe, cmd.args, {
    cwd: cmd.cwd,
    env: cmd.env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  e.child = child;
  e.status.running = true;
  e.status.startedAt = new Date().toISOString();
  e.status.pid = child.pid;
  child.stdout?.setEncoding("utf8").on("data", (c: string) => push(e, "out", c));
  child.stderr?.setEncoding("utf8").on("data", (c: string) => push(e, "err", c));
  child.on("error", (error) => {
    push(e, "err", `${error.message}\n`);
    if (e.child === child) {
      e.status.running = false;
      e.status.exitCode = null;
    }
  });
  child.on("close", (code) => {
    if (e.child !== child) return;
    flush(e);
    e.status.running = false;
    // A stop kills the tree (taskkill /F exits 1 on Windows): report it as stopped, not failed.
    e.status.exitCode = e.stopping ? null : code;
  });
  return snapshot(name);
}

export function stopService(name: ServiceName): ServiceStatus {
  const e = entry(name);
  if (e.child && e.status.running) {
    e.stopping = true;
    killTree(e.child);
  }
  return snapshot(name);
}

/** Stop the services and wait until the children are gone (up to a few seconds). */
export async function stopAll(names: readonly ServiceName[]): Promise<void> {
  for (const name of names) stopService(name);
  for (let i = 0; i < 50; i++) {
    if (names.every((n) => !entry(n).status.running)) return;
    await new Promise((r) => setTimeout(r, 100));
  }
}

export function snapshot(name: ServiceName): ServiceStatus {
  const s = entry(name).status;
  return { ...s, log: [...s.log] };
}
