import { Link, createFileRoute, stripSearchParams } from "@tanstack/react-router";

import { KbEditor } from "@/components/dev/KbEditor";
import { PipelinePanel } from "@/components/dev/PipelinePanel";
import { cn } from "@/lib/utils";

// Local developer page: run the pipeline end to end and edit the knowledge base.
// View state lives in the URL, like the dashboard.
const searchDefaults = { tab: "pipeline", file: "", section: "" };
type DevSearch = Partial<Record<keyof typeof searchDefaults, string>>;

function validateSearch(raw: Record<string, unknown>): DevSearch {
  const search: DevSearch = {};
  for (const key of Object.keys(searchDefaults) as (keyof typeof searchDefaults)[]) {
    const value = raw[key];
    if (typeof value === "string") search[key] = value;
  }
  return search;
}

const TABS = [
  { value: "pipeline", label: "Pipeline" },
  { value: "kb", label: "Knowledge base" },
] as const;

export const Route = createFileRoute("/dev")({
  validateSearch,
  search: { middlewares: [stripSearchParams(searchDefaults)] },
  head: () => ({ meta: [{ title: "ELEOS · Dev tools" }] }),
  component: DevPage,
});

function DevPage() {
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const tab = search.tab === "kb" ? "kb" : "pipeline";
  return (
    <div className="min-h-dvh bg-background text-foreground">
      <header className="flex items-center gap-4 border-b px-4 py-3">
        <Link to="/" className="font-display text-lg font-bold tracking-tight">
          ELEOS
        </Link>
        <span className="text-sm text-muted-foreground">Dev tools (local only)</span>
        <nav aria-label="Dev tools" className="ml-auto flex gap-1" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.value}
              type="button"
              role="tab"
              aria-selected={tab === t.value}
              onClick={() => void navigate({ search: (s) => ({ ...s, tab: t.value }) })}
              className={cn(
                "h-9 rounded-sm px-3 text-sm",
                tab === t.value
                  ? "bg-primary font-semibold text-primary-foreground"
                  : "hover:bg-muted",
              )}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>
      <main className="p-4">
        {tab === "kb" ? (
          <KbEditor
            file={search.file ?? ""}
            section={search.section ?? ""}
            onSelect={(file, section) =>
              void navigate({ search: (s) => ({ ...s, file, section }) })
            }
          />
        ) : (
          <PipelinePanel />
        )}
      </main>
    </div>
  );
}
