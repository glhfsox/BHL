# ELEOS demo script

**Runtime** 1 minute 25 seconds · **Format** 16:9 · **Audience** BHL hackathon jury

ELEOS is a local decision-support prototype for relief supply requests. This cut follows two records from the same fictional exercise. Willow-6 shows what happens when information is missing. Birch-2 shows how an operator’s approval and a partial delivery appear in the record. Use the main ELEOS dashboard in `frontend/` and keep **Simulation · demo data** visible throughout the browser footage.

## Voice-over and shot list

| Time | Voice-over | Capture and edit |
| --- | --- | --- |
| 0:00–0:08 | “When relief requests come in together, an operator needs to see what’s urgent, what’s missing, and what still needs to be delivered.” | **S01 · Opening.** Start on a close-up of boxed drinking water and folded blankets. Cut to the ELEOS wordmark and a queue crop. Let the title read **ELEOS · Offline relief coordination**. |
| 0:08–0:24 | “Willow-6 asks for five blankets, one stretcher, and ‘some water.’ ELEOS keeps the original message alongside the extracted fields, so the operator can check where those quantities came from.” | **S02 · Evidence.** In R-13, open **Radio messages (1)** and **Extracted fields**. Hold on the message, then punch in on the blanket and stretcher quotes. |
| 0:24–0:36 | “The message gives no location or water quantity. ELEOS flags both gaps and drafts a question for the operator to review.” | **S03 · Clarification.** Pan or cut upward to **Awaiting clarification** and **Items without a quantity**. Keep the **Unsent** label readable. |
| 0:36–0:51 | “Birch-2 is a separate request. The audit trail records the operator’s approval and identifies the simulator as the source of the delivery report.” | **S04 · Decision.** Cut to R-12 **Audit**. Hold on the approval entry, then the delivery report entry. Keep the event sources visible. |
| 0:51–1:05 | “The report confirms four tourniquets and two litres of water. Two tourniquets and two litres are still needed, so the request stays open.” | **S05 · Outcome.** Open F-07’s **View report**, then cut to R-12 **Supplies**. Give the **Delivered** and **Still needed** columns time to read. |
| 1:05–1:18 | “The agents and dashboard share a local SQLite database. In this simulated refresh failure, the dashboard keeps the last snapshot visible and marks it as stale.” | **S06 · Resilience.** Show the same request before and after toggling **Stale**. Crop to the warning and a stable part of the interface. Add **Simulated refresh failure** in the margin. |
| 1:18–1:25 | “Named for the Greek spirit of mercy, ELEOS helps turn requests into relief.” | **S07 · Close.** Show **ELEOS** above the motto **Mercy starts with hearing the need.** Hold the card through the music tail. |

## Playwright capture sheet

> This sheet was written for the first dashboard, removed in #92: the console in `frontend/` has no `BHL_DASHBOARD_SOURCE`, no `?req=` / `?tab=` / `?data=` query strings and no **Stale** button. The capture that works on the current code is the staged exercise in [capture/README.md](capture/README.md).

In a dedicated PowerShell window, start the main frontend with a pinned data source. Use `http://127.0.0.1:5189` as the base URL for each take.

```powershell
Set-Location frontend
$env:BHL_DASHBOARD_SOURCE = 'fixture'
npm.cmd run dev -- --host 127.0.0.1 --port 5189 --strictPort
```

Set a 1920×1080 viewport at 100% zoom. Reload the indicated view before each take. Use a fresh accessibility snapshot for CLI/MCP element references, or use the names below for Playwright locators. The query strings select content. Use `Details` or `Records` in the `Sections` nav to scroll to the relevant panel.

| Take | Starting view | Action and acceptance frame |
| --- | --- | --- |
| `S01-queue` | `/` | Use `Queue & details ↓` or the `Queue` nav link. Frame the **Requests** grid and its status column close enough to read. |
| `S02-evidence` | `/?req=R-13` | Scroll to the `Request details` region. Open the **Radio messages (1)** and **Extracted fields** disclosure controls. Verify the text includes “five blankets” and “one stretcher” and the extracted table displays both quotes. |
| `S03-clarification` | `/?req=R-13` | In `Request details`, frame **Awaiting clarification** and **Items without a quantity**. Verify **Location**, **Unsent**, and the “some water” quote appear. |
| `S04-decision` | `/?req=R-12&tab=audit` | Scroll to `Flights and audit`. Confirm `Audit history for R-12` shows the operator approval of F-07 and the simulator delivery report. Keep each event visible long enough to read its source and summary. |
| `S05a-report` | `/?req=R-12` | In `Request details`, click the button whose name matches `/F-07.*View report/`. Verify the F-07 report and its delivered quantities. |
| `S05b-remaining` | `/?req=R-12` | Scroll to the `Supplies breakdown` table. Verify two tourniquets and two litres of water remain. Keep the request’s **Open** state in frame if it fits at a readable scale. |
| `S06-stale` | `/?req=R-12` | Select `Map` in the nav and record the fresh state. Click the **Stale** button in the **Demo state** group. Wait for **Stale snapshot** in the `status` region. If the warning needs a separate take, start at `/?req=R-12&data=stale`. |

Record one clip per take and keep two to three seconds of still footage on both ends. Save one PNG of each acceptance frame as a backup. With Playwright CLI, use `video-start <take>.webm` and `video-stop` in the same browser session. With MCP, inspect and drive the same views, then capture with the recording capability of the connected session or use CLI for the video takes. [Playwright CLI video recording reference](https://github.com/microsoft/playwright-cli/blob/main/skills/playwright-cli/references/video-recording.md)

The operator approval in S04 is historical fixture data. If a separate end-to-end recording is requested, capture it in an isolated simulated exercise and keep its request, decision, report, and audit footage together. Confirm any offline claim shown as an actual test by rehearsing the local workflow with networking disabled. The stale toggle demonstrates the warning and retained snapshot.

## ElevenLabs montage handoff

- Start a 16:9 Video project in ElevenCreative Studio. Studio supports importing MP4 or MOV clips, trimming and joining them on a timeline, and aligning narration, music, text overlays, and captions before video export. Run a two-clip export in the production account first to confirm export settings and UI legibility. [ElevenLabs Studio video editing](https://elevenlabs.io/studio) · [Studio documentation](https://elevenlabs.io/docs/eleven-creative/products/studio)
- Convert the Playwright WebM takes to H.264 MP4 for import. Arrange them in shot order and trim to the timecodes. Use simple cuts and short punch-ins on the message evidence, report quantities, and stale warning. Frame out incidental map coordinates and unused controls.
- For an optional S01 opening plate, use ElevenLabs Image & Video if available on the production plan. Prompt with “Close-up of folded emergency blankets and boxed drinking water on a clean packing table, soft daylight, slow camera push, neutral palette, widescreen, no text, no logos.” Keep the browser footage as the source for every product screen. [ElevenLabs Image & Video](https://elevenlabs.io/docs/eleven-creative/playground/image-video)
- Add one voiceover paragraph per shot and align it to the picture. Preview the pronunciation of **ELEOS**, keep the music below the narration, and review the English captions. Add the simulation label and end-card motto as text layers. Export the cut and deliver a 1920×1080 MP4.
- Review at playback size. S02 must show the source quotes, S03 the unsent draft, S04 the two event sources, S05 the remaining quantities, and S06 the simulated stale warning. Keep the simulation label legible during every browser take.

## Source material

- [Project overview](../OVERVIEW.md#1-what-we-build) for the request lifecycle and local architecture.
- [Page layout](../frontend/src/App.tsx) and [demo data](../frontend/src/lib/demo.ts) for the request, audit, and report details.
- [Request details](../frontend/src/components/Details.tsx), [proposal card](../frontend/src/components/ProposalCard.tsx), and [store snapshot](../frontend/server/snapshot.ts) for screen labels and the stale demo.
- [Pausanias, *Description of Greece* 1.17.1](https://www-current.chs.harvard.edu/description-of-greece-a-pausanias-reader/) for Eleos as the Greek personification of mercy.
