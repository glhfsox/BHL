import { useSuspenseQuery } from "@tanstack/react-query";
import {
  createFileRoute,
  stripSearchParams,
  type ErrorComponentProps,
} from "@tanstack/react-router";

import { MonitorHeader } from "@/components/monitor/MonitorHeader";
import { RecordsTabs, type RecordsTab } from "@/components/monitor/RecordsTabs";
import { RequestDetails } from "@/components/monitor/RequestDetails";
import { RequestGrid } from "@/components/monitor/RequestGrid";
import { RequestQueue } from "@/components/monitor/RequestQueue";
import { REQUEST_STATUSES } from "@/monitor/derive";
import { snapshotQueryOptions, toDemoState } from "@/monitor/source";

// Everything a reviewer can change lives in the URL, so a view can be shared or reloaded.
const searchDefaults = {
  req: "R-12",
  q: "",
  status: "all",
  tab: "flights",
  flight: "",
  data: "fresh",
};

type SearchKey = keyof typeof searchDefaults;
type MonitorSearch = Partial<Record<SearchKey, string>>;
const SEARCH_KEYS = Object.keys(searchDefaults) as SearchKey[];

// Unknown or malformed values are dropped, so the defaults above apply.
function validateSearch(raw: Record<string, unknown>): MonitorSearch {
  const search: MonitorSearch = {};
  for (const key of SEARCH_KEYS) {
    const value = raw[key];
    if (typeof value === "string") search[key] = value;
  }
  return search;
}

const TITLE = "BHL Resupply Monitor";
const DESCRIPTION =
  "Read-only dashboard for an offline resupply agent: what still needs supplies, which deliveries need attention, and the evidence behind it.";

export const Route = createFileRoute("/")({
  validateSearch,
  search: { middlewares: [stripSearchParams(searchDefaults)] },
  loaderDeps: ({ search }) => ({ data: search.data ?? searchDefaults.data }),
  loader: ({ context, deps }) =>
    context.queryClient.ensureQueryData(snapshotQueryOptions(toDemoState(deps.data))),
  head: () => ({
    meta: [
      { title: TITLE },
      { name: "description", content: DESCRIPTION },
      { property: "og:title", content: TITLE },
      { property: "og:description", content: DESCRIPTION },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: Monitor,
  errorComponent: MonitorError,
  notFoundComponent: () => <p className="p-4 text-muted-foreground">Nothing to show here.</p>,
});

function MonitorError({ error }: ErrorComponentProps) {
  return (
    <div className="p-4">
      <h1 className="font-semibold">The snapshot could not be read</h1>
      <p className="mt-1 text-muted-foreground">
        {error instanceof Error ? error.message : "Unknown error"}
      </p>
    </div>
  );
}

const SECTIONS = [
  { id: "grid", label: "Grid" },
  { id: "queue", label: "Queue" },
  { id: "details", label: "Details" },
  { id: "records", label: "Flights & audit" },
];

function scrollToSection(id: string) {
  const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ? "instant"
    : "smooth";
  requestAnimationFrame(() =>
    document.getElementById(id)?.scrollIntoView({ block: "start", behavior }),
  );
}

function Monitor() {
  const search = { ...searchDefaults, ...Route.useSearch() };
  const navigate = Route.useNavigate();
  const demoState = toDemoState(search.data);
  const { data: result } = useSuspenseQuery(snapshotQueryOptions(demoState));
  const { snapshot } = result;

  const update = (patch: Partial<typeof searchDefaults>) =>
    navigate({
      to: ".",
      search: (prev) => ({ ...prev, ...patch }),
      replace: true,
      resetScroll: false,
    });

  const selected =
    snapshot.requests.find((request) => request.id === search.req) ?? snapshot.requests[0];
  if (!selected)
    return <p className="p-4 text-muted-foreground">This snapshot holds no requests.</p>;

  const statusFilter = REQUEST_STATUSES.some((status) => status === search.status)
    ? search.status
    : "all";
  const tab: RecordsTab = search.tab === "audit" ? "audit" : "flights";

  // Details sit below the queue on narrow screens, so bring them into view after a pick.
  const select = (id: string, reveal: boolean) => {
    void update(id === selected.id ? { req: id } : { req: id, flight: "" });
    if (reveal && window.matchMedia("(max-width: 1023px)").matches) scrollToSection("details");
  };

  const openFlight = (flightId: string) => {
    void update({ tab: "flights", flight: flightId });
    scrollToSection("records");
  };

  return (
    <div className="min-h-screen bg-background text-[13px] leading-snug text-foreground">
      <MonitorHeader
        result={result}
        demoState={demoState}
        onDemoState={(state) => void update({ data: state })}
      />
      <nav
        aria-label="Sections"
        className="sticky top-0 z-20 flex border-b border-border bg-card lg:hidden"
      >
        {SECTIONS.map((section) => (
          <a
            key={section.id}
            href={`#${section.id}`}
            className="flex h-11 flex-1 items-center justify-center border-r border-border text-[12px] font-medium text-muted-foreground last:border-r-0 hover:text-foreground focus-visible:-outline-offset-2"
          >
            {section.label}
          </a>
        ))}
      </nav>
      <main>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-px bg-border lg:grid-cols-[400px_minmax(0,1fr)] lg:grid-rows-[470px_auto] xl:h-[580px] xl:grid-cols-[360px_minmax(0,1fr)_390px] xl:grid-rows-1">
          <RequestGrid
            requests={snapshot.requests}
            flights={snapshot.flights}
            selectedId={selected.id}
            onSelect={(id) => select(id, true)}
          />
          <RequestQueue
            snapshot={snapshot}
            selectedId={selected.id}
            query={search.q}
            statusFilter={statusFilter}
            onQuery={(value) => void update({ q: value })}
            onStatusFilter={(value) => void update({ status: value })}
            onSelect={select}
          />
          <RequestDetails snapshot={snapshot} request={selected} onOpenFlight={openFlight} />
        </div>
        <RecordsTabs
          snapshot={snapshot}
          request={selected}
          tab={tab}
          openFlightId={search.flight}
          onTab={(value) => void update({ tab: value })}
          onToggleFlight={(id) => void update({ flight: search.flight === id ? "" : id })}
        />
      </main>
    </div>
  );
}
