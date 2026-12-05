<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.

## What Lovable manages

Rules outside this block are the project's own. Change the pieces below in
Lovable, not by hand. With the [Lovable MCP](https://mcp.lovable.dev)
connected, `send_message` asks Lovable to do it; otherwise ask the user to
use the editor.

- **Database.** Do not add or edit `supabase/migrations/` or `drizzle/`.
  Ask Lovable to change the schema.
- **Generated files.** Do not edit a file whose header says it is automatically
  generated.
- **AI gateway.** Keep model calls on Lovable's gateway, and keep
  `LOVABLE_API_KEY` out of browser code.
- **Connectors.** Lovable provides native connectors. `list_connectors` shows
  which are enabled; `add_connector` only returns the dashboard link. When a
  connector is enabled, calls go through the connector gateway and need
  `LOVABLE_API_KEY`. When Lovable does not provide one, users can bring their
  own key and store it in Secrets.
- **Secrets.** Lovable manages them. Do not put secret values in the repo.
<!-- LOVABLE:END -->

## Project rules

- Data reaches the UI only through `SnapshotSource` in `src/monitor/source.ts`; add new read-only adapters (e.g. the agent's SQLite store) there. Why: keeps the data source replaceable without touching components.
- `src/monitor/fixture.ts` is the only bundled demo data file. Why: one coherent fictional shift, one place to edit.
- Quantities (delivered, in flight, still needed) and status labels are computed in `src/monitor/derive.ts`, covered by `src/test/resupply.test.ts`; components never recompute them. Why: grid, queue, details and flights must agree.
- Format times from the ISO string as UTC (helpers in `derive.ts`), and measure ages against the snapshot time, never `Date.now()` or locale formatting. Why: server and browser must render identical text.
- Selection, search, filter, tab, open report and demo state live in URL search params on `/`. Why: views are shareable and survive reload.
- No network-loaded assets (fonts, images, tiles, CDN scripts). Why: the build must run offline.
