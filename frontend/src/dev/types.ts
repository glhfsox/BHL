// Shapes of the local /api/dev/* endpoints behind the /dev page (pipeline runner and KB editor).

export const SERVICE_NAMES = ["intake", "generator", "simulator"] as const;
export type ServiceName = (typeof SERVICE_NAMES)[number];

export interface ServiceStatus {
  name: ServiceName;
  running: boolean;
  pid?: number;
  startedAt?: string;
  exitCode?: number | null;
  /** Last lines of stdout and stderr, oldest first. */
  log: string[];
}

/** GET /api/dev/services */
export interface ServicesReply {
  services: ServiceStatus[];
  db: { path: string; exists: boolean };
}

/** POST /api/dev/services/{name}/start body. speed: simulator, pace and seed: generator. */
export interface StartOptions {
  speed?: number;
  pace?: number;
  seed?: number;
}

export interface StepResult {
  cmd: string;
  code: number | null;
  output: string;
}

/** POST /api/dev/reset */
export interface ResetReply {
  ok: boolean;
  steps: StepResult[];
}

/** POST /api/dev/inbox body: one typed message or a generated burst. */
export type InboxBody = { text: string } | { burst: number };

export interface InboxReply {
  ok: boolean;
  inserted: { id: number; text: string }[];
  error?: string;
}

export interface KbSection {
  /** kb/<file>#<slug> */
  id: string;
  slug: string;
  title: string;
  /** The section's text exactly as in the file, from its `## ` heading line on. */
  raw: string;
}

/** GET /api/dev/kb */
export interface KbReply {
  files: { name: string; sections: KbSection[] }[];
}

/** POST /api/dev/kb/validate and /api/dev/kb/save body. */
export interface KbEditBody {
  file: string;
  slug: string;
  raw: string;
}

export interface KbValidateReply {
  ok: boolean;
  error?: string;
}

export interface KbSaveReply {
  ok: boolean;
  error?: string;
  loaderOutput: string;
}

export interface ErrorReply {
  error: string;
}
