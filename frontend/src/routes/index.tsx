import { useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import {
  createFileRoute,
  stripSearchParams,
  type ErrorComponentProps,
} from "@tanstack/react-router";

import { ProposalResources } from "@/components/monitor/ProposalCard";
import { AttentionHeader, MapCorner } from "@/components/monitor/MapOverlays";
import { FailedInbox, IntakeBacklog } from "@/components/monitor/FailedInbox";
import { StaleBanner } from "@/components/monitor/MonitorHeader";
import { NavRail } from "@/components/monitor/NavRail";
import { RecordsTabs, type RecordsTab } from "@/components/monitor/RecordsTabs";
import { RequestDetails } from "@/components/monitor/RequestDetails";
import { RequestGrid } from "@/components/monitor/RequestGrid";
import { QUEUE_FILTER_VALUES, RequestQueue } from "@/components/monitor/RequestQueue";
import { scrollToSection } from "@/lib/scroll";
import { snapshotQueryOptions, toDemoState } from "@/monitor/source";

// Everything a reviewer can change lives in the URL, so a view can be shared or reloaded.
const searchDefaults = {
  req: "R-12",
  q: "",
  status: "all",
  tab: "",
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

const TITLE = "ELEOS";
const DESCRIPTION =
  "Dashboard for an offline resupply agent: requests, deliveries, and failed inbox recovery.";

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

function Monitor() {
  const search = { ...searchDefaults, ...Route.useSearch() };
  const navigate = Route.useNavigate();
  const demoState = toDemoState(search.data);
  const queryClient = useQueryClient();
  const { data: result } = useSuspenseQuery(snapshotQueryOptions(demoState));
  const { snapshot } = result;

  const update = (
    patch:
      | Partial<typeof searchDefaults>
      | ((prev: Partial<typeof searchDefaults>) => Partial<typeof searchDefaults>),
  ) =>
    navigate({
      to: ".",
      search: (prev) => ({ ...prev, ...(typeof patch === "function" ? patch(prev) : patch) }),
      replace: true,
      resetScroll: false,
    });

  const selected =
    snapshot.requests.find((request) => request.id === search.req) ?? snapshot.requests[0];

  const statusFilter = QUEUE_FILTER_VALUES.includes(search.status) ? search.status : "all";
  const tab: RecordsTab | null =
    search.tab === "audit" || search.tab === "flights" ? search.tab : null;

  // Details sit below the queue on narrow screens, so bring them into view after a pick.
  const select = (id: string, reveal: boolean) => {
    void update(id === selected?.id ? { req: id } : { req: id, flight: "" });
    if (reveal && window.matchMedia("(max-width: 1023px)").matches) scrollToSection("details");
  };

  const openFlight = async (flightId: string) => {
    await update({ tab: "flights", flight: flightId });
    scrollToSection("records");
  };

  // Attention shortcuts on the map: pick the request and show its details.
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: snapshotQueryOptions(demoState).queryKey });

  const focusRequest = (id: string) => {
    void update(id === selected?.id ? { req: id } : { req: id, flight: "" });
    scrollToSection("details");
  };

  const showClarifications = () => {
    void update({ status: "needs_clarification", q: "" });
    scrollToSection("queue");
  };

  return (
    <div className="min-h-screen bg-background text-[13px] leading-snug text-foreground lg:flex">
      <NavRail
        result={result}
        demoState={demoState}
        onDemoState={(state) => void update({ data: state })}
      />
      <ProposalResources value={{ fleet: snapshot.fleet, spools: snapshot.spools }}>
        <main className="min-w-0 flex-1">
          {snapshot.proposals.length > 0 && (
            <section
              aria-label="Open proposals"
              className="flex flex-wrap items-center gap-2 border-b border-border bg-card px-4 py-3"
            >
              <h2 className="font-semibold">Proposals ({snapshot.proposals.length})</h2>
              {snapshot.proposals.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => focusRequest(p.requestId)}
                  className="rounded border border-border px-3 py-1 font-semibold hover:bg-accent"
                >
                  {p.requestId} · {p.droneId} · attempt {p.attempt}
                </button>
              ))}
            </section>
          )}
          <FailedInbox
            inbox={snapshot.failedInbox}
            requests={snapshot.requests}
            stale={result.freshness.state === "stale"}
            refresh={refresh}
          />
          <IntakeBacklog inbox={snapshot.inbox} />
          {!selected ? (
            <p className="p-4 text-muted-foreground">This snapshot holds no requests.</p>
          ) : (
            <>
              <section
                id="map"
                aria-label="Map"
                className="flex h-[70dvh] scroll-mt-14 flex-col overflow-hidden border-b border-border bg-background lg:h-dvh lg:scroll-mt-0"
              >
                <StaleBanner result={result} />
                <AttentionHeader
                  snapshot={snapshot}
                  onSelect={focusRequest}
                  onShowClarifications={showClarifications}
                >
                  <a
                    href="#queue"
                    onClick={(event) => {
                      event.preventDefault();
                      scrollToSection("queue");
                    }}
                    className="hidden rounded-full border border-border px-3 py-1 text-sm font-semibold hover:bg-accent lg:block"
                  >
                    Queue & details ↓
                  </a>
                </AttentionHeader>
                <div className="relative min-h-0 flex-1">
                  <RequestGrid
                    requests={snapshot.requests}
                    flights={snapshot.flights}
                    map={snapshot.map}
                    selectedId={selected.id}
                    onSelect={(id) => select(id, true)}
                  />
                  <MapCorner snapshot={snapshot} selected={selected} onSelect={focusRequest} />
                </div>
              </section>
              <div className="grid grid-cols-[minmax(0,1fr)] gap-px bg-border lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
                <RequestQueue
                  snapshot={snapshot}
                  selectedId={selected.id}
                  query={search.q}
                  statusFilter={statusFilter}
                  onQuery={(value) => void update({ q: value })}
                  onStatusFilter={(value) => void update({ status: value })}
                  onSelect={select}
                />
                <RequestDetails
                  snapshot={snapshot}
                  request={selected}
                  onOpenFlight={openFlight}
                  stale={result.freshness.state === "stale"}
                  refresh={refresh}
                />
              </div>
              <RecordsTabs
                snapshot={snapshot}
                request={selected}
                tab={tab}
                openFlightId={search.flight}
                onTab={(value) => void update({ tab: value })}
                onToggleFlight={(id) =>
                  void update((prev) => ({ flight: prev.flight === id ? "" : id }))
                }
              />
            </>
          )}
        </main>
      </ProposalResources>
    </div>
  );
}
