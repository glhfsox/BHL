// POST /api/agent: the dispatch agent's operator commands (python -m agent.cli, as ai/run-cli.sh does) and /hold
// (through the store).
import { execFile, spawn, type ChildProcess } from "node:child_process";
import { existsSync } from "node:fs";
import { delimiter, resolve } from "node:path";

import type { AgentCommand, AgentReply, AgentStatus } from "../src/lib/api";
import { REPO_ROOT, resolveDbPath } from "./paths.ts";

const RING = 40;
const CLI_TIMEOUT_MS = 30_000;
const ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/;
const REQUEST_ID = /^R-\d+(\.\d+)?$/;
const FLIGHT_ID = /^F-\d+$/;
const FREE_TEXT_MAX = 300;

const aiDir = () => resolve(REPO_ROOT, "ai");
/** The Python of ai/.venv, called directly: no bash, so the commands also work on Windows. */
export const venvPython = () => resolve(aiDir(), process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const agentAvailable = () => existsSync(venvPython());
const cliEnv = (dbPath: string) => ({
  ...process.env,
  BHL_DB_PATH: dbPath,
  PYTHONUTF8: "1",
  PYTHONPATH: [resolve(REPO_ROOT, "data/store"), process.env["PYTHONPATH"]].filter(Boolean).join(delimiter), // the store package
});

// State of the one round this server may run (module level: one server, one operator).
let round: ChildProcess | null = null;
let lastOutput: string[] = [];

export function agentStatus(): AgentStatus {
  return { roundRunning: round !== null, lastOutput: [...lastOutput] };
}

function collect(stream: NodeJS.ReadableStream | null) {
  if (!stream) return;
  let rest = "";
  stream.setEncoding("utf8");
  stream.on("data", (chunk: string) => {
    const lines = (rest + chunk).split(/\r?\n/);
    rest = lines.pop() ?? "";
    for (const line of lines) {
      if (line.trim() === "") continue;
      lastOutput.push(line);
      if (lastOutput.length > RING) lastOutput.shift();
    }
  });
  stream.on("end", () => {
    if (rest.trim()) lastOutput = [...lastOutput, rest].slice(-RING);
  });
}

function startRound(dbPath: string): { status: number; reply: AgentReply } {
  if (round) return { status: 409, reply: { ok: false, error: "round_running", message: "A round is already running." } };
  lastOutput = [];
  const child = spawn(venvPython(), ["-m", "agent.cli", "next"], {
    cwd: aiDir(),
    env: { ...cliEnv(dbPath), PYTHONUNBUFFERED: "1" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  round = child;
  collect(child.stdout);
  collect(child.stderr);
  const done = (note?: string) => {
    if (round !== child) return;
    round = null;
    if (note) lastOutput = [...lastOutput, note].slice(-RING);
  };
  child.on("error", (error) => done(`Could not start the round: ${error.message}`));
  child.on("close", (code) => done(code === 0 ? undefined : `The round ended with exit code ${code}.`));
  return { status: 200, reply: { ok: true, text: "started" } };
}

function runCli(args: string[], dbPath: string): Promise<{ code: number; text: string }> {
  return new Promise((resolveRun) => {
    execFile(
      venvPython(),
      ["-m", "agent.cli", ...args],
      { cwd: aiDir(), env: cliEnv(dbPath), timeout: CLI_TIMEOUT_MS },
      (error, stdout, stderr) => {
        const code = error ? (typeof error.code === "number" ? error.code : 1) : 0;
        const text = (stdout.trim() || (error ? (stderr.trim() || error.message) : "")).trim();
        resolveRun({ code, text });
      },
    );
  });
}

const HOLD_SCRIPT = `import json, sys, store
body = json.load(sys.stdin)
try:
    store.hold_request(store.connect(), body["request_id"], body["reason"])
    print(json.dumps({"ok": True}))
except store.Refused as exc:
    print(json.dumps({"error": exc.reason, "message": str(exc.detail)}))
`;

function runHold(requestId: string, reason: string, dbPath: string): Promise<{ error?: string; message?: string } | null> {
  return new Promise((resolveRun) => {
    const child = execFile(
      process.platform === "win32" ? "python" : "python3",
      ["-c", HOLD_SCRIPT],
      { cwd: resolve(REPO_ROOT, "data/store"), env: { ...process.env, BHL_DB_PATH: dbPath, PYTHONUTF8: "1" }, timeout: 10_000 },
      (error, stdout) => {
        if (error) return resolveRun(null);
        try {
          resolveRun(JSON.parse(stdout));
        } catch {
          resolveRun(null);
        }
      },
    );
    child.stdin?.on("error", () => resolveRun(null));
    child.stdin?.end(JSON.stringify({ request_id: requestId, reason }), "utf8");
  });
}

const bad = (message: string) => ({ status: 422, reply: { ok: false, error: "bad_command", message } as AgentReply });
const word = (v: unknown, re: RegExp) => typeof v === "string" && re.test(v);
const freeText = (v: unknown) =>
  typeof v === "string" && v.length <= FREE_TEXT_MAX && !/[\r\n\0]/.test(v);

/** Runs one agent command. Validates every argument strictly (no shell: execFile with an argument list). */
export async function runAgentCommand(raw: unknown, dbPath: string = resolveDbPath()): Promise<{ status: number; reply: AgentReply }> {
  const cmd = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const name = cmd["command"];
  if (name === "hold") {
    if (!word(cmd["request_id"], REQUEST_ID)) return bad("request_id looks like R-12");
    if (typeof cmd["reason_text"] !== "string" || !freeText(cmd["reason_text"])) return bad("reason_text must be one short line");
  } else if (name === "next") {
    // no arguments
  } else if (name === "release") {
    if (!word(cmd["request_id"], REQUEST_ID)) return bad("request_id looks like R-12");
  } else if (name === "outcome") {
    if (!word(cmd["flight_id"], FLIGHT_ID)) return bad("flight_id looks like F-7");
    if (!["delivered", "lost", "returned"].includes(String(cmd["outcome"]))) return bad("outcome: delivered, lost or returned");
    if (cmd["cause"] !== undefined && (!word(cmd["cause"], /^[A-Za-z0-9_-]{1,40}$/))) return bad("cause is one word like fiber_break");
  } else if (name === "drone") {
    if (!word(cmd["drone_id"], ID)) return bad("drone_id looks like D-3");
    if (!["ready", "maintenance"].includes(String(cmd["status"]))) return bad("status: ready or maintenance");
    if (cmd["reason"] !== undefined && !freeText(cmd["reason"])) return bad("reason must be one short line");
  } else {
    return bad("unknown command");
  }

  if (name === "hold") {
    const reason = String(cmd["reason_text"]).trim();
    const out = await runHold(String(cmd["request_id"]), reason ? `operator: ${reason}` : "operator: hold", dbPath);
    if (!out) return { status: 503, reply: { ok: false, error: "store_unavailable" } };
    if (out.error) {
      const unknown = out.error === "unknown_request" || out.error === "unknown_requests";
      return { status: unknown ? 404 : 409, reply: { ok: false, error: unknown ? "unknown_request" : "refused", message: `${out.error}${out.message ? `: ${out.message}` : ""}` } };
    }
    return { status: 200, reply: { ok: true, text: `${String(cmd["request_id"])} is on hold: release it to put it back in the queue.` } };
  }

  if (!agentAvailable()) {
    return { status: 503, reply: { ok: false, error: "agent_unavailable", message: "ai/.venv is missing: run `uv sync` in ai/." } };
  }
  if (name === "next") return startRound(dbPath);

  const args =
    name === "outcome"
      ? ["outcome", String(cmd["flight_id"]), String(cmd["outcome"]), ...(cmd["cause"] ? [String(cmd["cause"])] : [])]
      : name === "release"
        ? ["release", String(cmd["request_id"])]
        : ["drone", String(cmd["drone_id"]), String(cmd["status"]), ...(typeof cmd["reason"] === "string" && cmd["reason"].trim() ? [cmd["reason"].trim()] : [])];
  const { code, text } = await runCli(args, dbPath);
  if (code === 0) return { status: 200, reply: { ok: true, text } };
  if (code === 1 && text.startsWith("Refused by the store")) return { status: 409, reply: { ok: false, error: "refused", message: text } };
  return { status: 503, reply: { ok: false, error: "agent_unavailable", message: text } };
}

export type { AgentCommand };
