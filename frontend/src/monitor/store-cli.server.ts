import { execFile } from "node:child_process";
import { resolve } from "node:path";

import { repoRoot } from "./sqlite-source";

/** Runs `python -m store <subcommand>` with `payload` on stdin and parses its JSON reply. */
export function runStoreCli<T>(subcommand: string, payload: string, dbPath: string): Promise<T> {
  return new Promise((resolveReply, reject) => {
    const child = execFile(
      process.platform === "win32" ? "python" : "python3",
      ["-m", "store", subcommand],
      {
        cwd: resolve(repoRoot(), "data/store"),
        env: { ...process.env, BHL_DB_PATH: dbPath, PYTHONUTF8: "1" },
        timeout: 10_000,
      },
      (error, stdout) => {
        if (error) {
          reject(error);
          return;
        }
        try {
          resolveReply(JSON.parse(stdout) as T);
        } catch (parseError) {
          reject(parseError);
        }
      },
    );
    child.stdin?.on("error", reject);
    child.stdin?.end(payload, "utf8");
  });
}
