import { existsSync } from "node:fs";
import { dirname, isAbsolute, resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** frontend/operator/server -> repo root. */
export const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../../..");

/** `BHL_DB_PATH`, else `data/var/bhl.db`; a relative path is taken from the repo root. */
export function resolveDbPath(): string {
  const path = process.env["BHL_DB_PATH"] || "data/var/bhl.db";
  return isAbsolute(path) ? path : resolve(REPO_ROOT, path);
}

export const dbFileExists = (path = resolveDbPath()): boolean => existsSync(path);
