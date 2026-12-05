import { execFile } from "node:child_process";

import { resolveDbPath } from "@/monitor/sqlite-source";

export const PYTHON = process.platform === "win32" ? "python" : "python3";

export interface PythonResult {
  code: number | null;
  stdout: string;
  stderr: string;
}

/** Env for every Python child: the dashboard's store and UTF-8 output. */
export function pythonEnv(extra: Record<string, string> = {}): NodeJS.ProcessEnv {
  return { ...process.env, BHL_DB_PATH: resolveDbPath(), PYTHONUTF8: "1", ...extra };
}

/** Run a one-shot Python command; never rejects, a failure shows as a non-zero code. */
export function runPython(
  args: string[],
  { cwd, stdin, timeoutMs = 30_000 }: { cwd: string; stdin?: string; timeoutMs?: number },
): Promise<PythonResult> {
  return new Promise((resolveResult) => {
    const child = execFile(
      PYTHON,
      args,
      { cwd, env: pythonEnv(), timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024 },
      (error, stdout, stderr) => {
        const code = error ? (typeof error.code === "number" ? error.code : null) : 0;
        resolveResult({
          code,
          stdout: String(stdout),
          stderr: String(stderr) || (error && code === null ? error.message : ""),
        });
      },
    );
    child.stdin?.on("error", () => undefined);
    child.stdin?.end(stdin ?? "", "utf8");
  });
}
