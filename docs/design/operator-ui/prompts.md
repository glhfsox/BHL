# Stitch prompts

v2 (current) copies the look of the team's `frontend/` dashboard (Sviatoslav): light, grayscale only, 4 px radius, request state by glyph shape, black nav rail. Stitch design system "ELEOS Monochrome (matches frontend/)" (assets/16711045446292642750). One Stitch project per screen, because the Stitch MCP does not list a project's screens:

v3 (current): the v2 Stitch map with details on the right and the priority queue under it (layout of `frontend/`), legend rebuilt from the business rules, Statistics cut to messages, Rules tab added. Example scores follow the KB formula (urgency + 10 per casualty up to 50 + 0.5 per minute up to 60).

| Screen | Stitch project | Screenshot |
|---|---|---|
| Map page with priority queue | 2919109493433405429 | screens/v3-map-queue.png |
| Statistics (messages) | 8416262639057728259 | screens/v3-statistics.png |
| Rules | 6249555128738767873 | screens/v3-rules.png |

v2 (superseded, kept for the terrain map look):

| Screen | Stitch project | Screenshot |
|---|---|---|
| Map | 15847802080169952143 | screens/v2-map.png |
| Map, request selected | 5797569281081327918 | screens/v2-map-details.png |
| Statistics | 13459523720995992287 | screens/v2-statistics.png |

v1 (dark, cyan, details on the left) was dropped: project 5826965814716400111.

## v3 shared part (prefix of every prompt)

Desktop operator console for an OFFLINE drone resupply command post. STYLE — copy exactly: light, strictly GRAYSCALE (no hue anywhere: background #F5F5F5, cards #FFFFFF, text #0E0E0E, muted text #525252, borders #D1D1D1), Inter with tabular numbers, 4 px radius, flat white cards with 1 px border and a tiny shadow. Emphasis comes from SHAPE, bold weight, filled vs outline and underline, never colour.
REQUEST GLYPHS (shape = state of a request, used identically on the map, in tables and in the legend): Open = filled black circle; In progress = filled black diamond; Needs clarification = filled black triangle; Closed = hollow grey square. Marks added to a glyph: black dot with white stroke at its top-right = a flight to this request is overdue or lost; hollow dot at its top-right = a flight came back without delivering; small uppercase bordered tag "HELD" next to it = on hold.
SHELL: left NAV RAIL 96 px, solid black, "ELEOS" at top, white line icons with labels underneath: "Map", "Statistics", "Rules". Top HEADER bar (white, bottom border): uppercase micro label "NEEDS ATTENTION" then underlined clickable counters (glyph + bold number + label): "▲ 3 need clarification", "• 2 overdue", "• 1 lost", "○ 1 returned", "HELD 1", "2 without location"; right side "Live · updated 3 s ago" with a small black dot and "16:44 UTC".

## v3 Map page with priority queue

SCREEN: the Map page (nav "Map" active) as ONE LONG SCROLLING PAGE, 1440 px wide and about 2100 px tall, shown completely. Two stacked parts:

PART 1 (top, 900 px tall): the MAP on the left and a DETAILS PANEL (440 px wide, white, close "×") on the RIGHT. The operator has selected R-12, so the map has panned left: R-12 sits in the middle of the visible map, with a 2 px black selection ring and a dashed line from the post labelled "7.5 km"; other glyphs at 60 % opacity.
 THE MAP — a drawn grayscale TERRAIN map in printed topographic style, offline, no tiles: thin grey contour lines with elevation numbers (120, 140, 160), a wide light-grey river band with darker edges running from north-west to south-east through the centre, a forest drawn as dense fine dot stipple in the north-east whose southern edge is labelled "Tree line", smaller stippled woods, a paved road as a solid double line and a dirt track as a dashed double line crossing near the post, a bridge, a small village of grey building blocks in the south-west, faint field parcels. On top a faint 1 km grid with km labels at the edges (x east, y north) and a scale bar "2 km". OUR POST "Post (0, 0)" (small white square, grey border) is the origin of the grid. Reach rings around the post: dashed "5 km spool · reach 4.2 km", dashed "10 km spool · reach 8.3 km", dotted "Battery · reach 9.6 km". Landmarks as small grey rotated squares with labels: "Tree line" (4.2, 6.1), "Water tower" (−2.0, 3.5).
 Request glyphs at their x, y, each labelled "id · #rank · waiting": "R-12 · #1 · 14m" at (4.2, 6.1) (open, selected), "R-17 · #2 · 22m" at (6.0, −3.0) (open, black lost dot), "R-16 · #4 · 20m" at (3.5, 7.0) (needs clarification), "R-19 · #5 · 32m" at (−4.5, −1.5) (in progress, black overdue dot), "R-08 · #6 · 28m" at (−6.0, 5.0) (open + HELD), "R-14 · #7 · 8m" at (−2.0, 3.5) (in progress), "R-11" at (1.8, 2.4) (closed, small, grey), a pill "2" where two closed requests share a spot.
 Flights from the post: solid thin black line with a small drone mark mid-way labelled "F-7 · D-3" (in the air); dashed line "F-9 overdue"; short line ending in "×" (lost F-5).
 Bottom-left of the map: a strip card "NOT ON MAP · 2 — ▲ R-15 Oak-7 · #3 · 'need 3 tourniquets fast, one down' · Asked: Where are you?   ▲ R-18 Ash-3 · #8 · Asked: Where are you?" (always visible; clicking opens the request).
 Bottom-right of the map: an expanded LEGEND card with three short groups:
  REQUEST — ● Open: waiting for a flight; ◆ In progress: flight approved or in the air; ▲ Needs clarification: question sent to the sender; □ Closed: nothing left to send.
  MARKS — black dot: flight overdue or lost; hollow dot: flight returned undelivered; HELD: on hold (operator or loss limit); pill "2": requests at one spot; ring: selected; label "R-12 · #1 · 14m" = request · queue rank · waiting.
  MAP — square: our post; small diamond: landmark; solid line: flight in the air; dashed: overdue; ×: lost; dashed ring: fiber reach per spool; dotted ring: battery reach. Tiny muted note "Terrain for orientation only".
 Top-right of the map: "Centre on post", zoom + / −. Under the map a thin bar "Priority queue ↓".
 DETAILS PANEL for R-12 (scrollable): title bold "R-12 · Birch-2" and "#1 in queue · score 127"; line "● Open · Life-saving · 2 wounded · waiting 14m since 16:30 UTC". Sections with 14 px semibold titles: "Agent proposal" card (black header strip "Proposal · round 3 · attempt 1"; "Drone D-2 · 10 km spool · 1.5 kg · 7.5 km"; score "127 = urgency 100 + casualties 20 + waiting 7" with tiny grey "kb/triage v3"; seven checks in two columns with ✓: weight 1.5/2.0 kg, battery 7.5/9.6 km, fiber 7.5/8.3 km, stock, need, drone ready, request open; buttons black "Approve" and outline "Reject…"; tiny note "Also decidable in the IDE chat; first decision wins"); "Place" ("near the tree line" · 4.2 E 6.1 N km · from landmark); "Needs" table Item | Asked | Delivered | In flight | Still needed (Tourniquet 4|0|0|4, Bandage 6|2|0|4, Water 5 L|0|5 L|0) and a ▲ row "Ammo — 'some mags' · Asked: How many magazines?"; "Messages" (two cards with raw radio text, extracted words underlined); "Flights" ("F-6 · D-2 · delivered 16:41", "Losses here: 0 of 2"); "Audit trail" (timeline rows: time · source · summary · short hash).

PART 2 (below the map, full page width): "PRIORITY QUEUE" — a white card with the full table of every request, ordered by score.
 Toolbar: search "Find request, sender, item…", filter chips with counts "All 11 · Needs attention 4 · Without location 2 · Needs clarification 3 · Open 4 · In progress 2 · Held 1", and a muted note "Order = score from the knowledge base: urgency + casualties + waiting (kb/triage v3); equal scores → first received".
 Columns: # | Score (number + thin black bar + tiny breakdown "U 100 · C 20 · W 7") | Request (glyph + id + HELD tag) | Sender | Urgency (Life-saving / Ammunition / Water & food / Other) | Still needed | Place (as said, or "No place" outlined tag) | Distance (km; "out of reach" when beyond 8.3 km) | Waiting | Flight / state.
 Rows (one line each, 40 px, the selected row R-12 has a black left bar and grey background):
 1 | 127 (U 100 · C 20 · W 7) | ● R-12 | Birch-2 | Life-saving | 4 tourniquets, 4 bandages | near the tree line | 7.5 | 14m | —
 2 | 121 (U 100 · C 10 · W 11) | ● R-17 + black lost dot | Cedar-6 | Life-saving | 2 bandages | grid 6.0 −3.0 | 6.7 | 22m | F-5 lost 16:20 · retry possible
 3 | 115 (U 100 · C 10 · W 5) | ▲ R-15 | Oak-7 | Life-saving | 3 tourniquets | "No place" tag | — | 10m | asked: where are you?
 4 | 110 (U 100 · C 0 · W 10) | ▲ R-16 | Elm-4 | Life-saving | tourniquets, how many? | grid 3.5 7.0 | 7.8 | 20m | asked: how many?
 5 | 76 (U 60 · C 0 · W 16) | ◆ R-19 + black overdue dot | Willow-9 | Ammunition | 2 ammo boxes | grid −4.5 −1.5 | 4.7 | 32m | F-9 overdue
 6 | 74 (U 60 · C 0 · W 14) | ● R-08 HELD | Fir-1 | Ammunition | 1 ammo box | grid −6.0 5.0 | 7.8 | 28m | held: 2 flights lost here
 7 | 64 (U 60 · C 0 · W 4) | ◆ R-14 | Pine-1 | Ammunition | 2 ammo boxes | at the water tower | 4.0 | 8m | F-7 in the air
 8 | 32 (U 30 · C 0 · W 2) | ▲ R-18 | Ash-3 | Water & food | water 10 L | "No place" tag | — | 4m | asked: where are you?
 Then a collapsed row "Closed today · 12 ▸" in grey.

## v3 Statistics

SCREEN: Statistics page (nav "Statistics" active), about MESSAGES only — what came in over the radio and what intake made of it. Keep it calm and sparse: page title bold "Statistics · Messages" and a time range control "This shift (06:00–now) ▾" on the right.
ROW 1 — four KPI cards (small muted label, big bold value, one muted sub-line): "Received 142 · this shift"; "Waiting for intake 6 · clears in ≈ 2 min (18 s per message)"; "Failed 3 · need manual entry"; "Need clarification 7 · 2 without a place".
ROW 2 — one wide chart card "Messages per 10 minutes": black bars = received, grey bars = processed, thin black line = waiting for intake; x axis 06:00 … 16:40; one annotated burst at 14:20 ("burst · 15 in 2 min, backlog 9, cleared 14:31").
ROW 3 — "Failed messages · 3" card: table Time | Message | Why intake failed | action. Rows: "16:22 | Rook-4: uh… [static] …need… [static] | no item recognised | Recover…"; "15:58 | Hawk-2: same as before but double | repeat, but no open request to merge into | Recover…"; "14:21 | Lynx-1: req… grid… | model reply invalid after 5 tries | Recover…". "Recover…" is an outline button.
ROW 4 — "All messages" card: filter chips "All 142 · Waiting 6 · Failed 3 · Needs clarification 7" and a search box; table Time | Sender | Message (raw text, one line) | Result | Request. Result column uses words and glyphs: "● new request", "merged into", "▲ no place", "▲ quantity unclear", "failed", "waiting (2nd in line)". Rows: "16:43 | Oak-7 | need 3 tourniquets fast, one down | ▲ no place | R-15"; "16:41 | Birch-2 | correction, 6 bandages, also some mags | merged into | R-12"; "16:40 | Pine-1 | 2 boxes of ammo at the water tower | ● new request | R-14"; "16:39 | Ash-3 | low on water, 10 litres | ▲ no place | R-18"; "16:39 | — | — | waiting (2nd in line) | —"; "16:22 | Rook-4 | uh… [static] …need… | failed | —". Request ids are underlined links that open the request on the Map page.
Nothing else on the page: no fleet, stock, flight or spool cards.

## v3 Rules

SCREEN: Rules page (nav "Rules" active). Here the duty officer reads and changes the knowledge base: the rules and numbers the dispatch agent uses to rank requests and plan flights. The rules live in 4 markdown files with 15 sections; each section has a short explanation in plain words and its numbers. Every save creates a new version of the section; old versions are kept and every logged score records which version it used. Changes affect only proposals made after saving.
LAYOUT, three columns under the header:
LEFT (260 px) — "Rules" list grouped by file, each group with a small uppercase title and sections as rows with a version tag on the right: TRIAGE: Urgency levels v2 · Items waiting for a quantity v1 · Casualties v3 (selected, black left bar) · Waiting time v2 · How the terms combine v1 · Tie-break v1. CATALOG: Medical v1 · Ammunition v2 · Water and food v1. FLEET: Grid and distance v1 · Drone types v1 · Spool types v1. OPERATIONS: Loss limit v1 · Partial delivery v1 · Overdue flights v1. A search box at the top. Rows with unsaved edits show a small black dot.
MIDDLE (main) — the selected section "Casualties", with id "kb/triage#casualties" and "v3 · loaded 14:02 UTC" in muted text. 
 (a) "Why" — the explanation as readable text in an editable box with a small "Edit text" toggle: "Each wounded person reported in the request adds points, up to a cap. The cap stops one large group from blocking every other request; beyond it, more wounded do not move the request further up."
 (b) "Values" — a clean form, one row per value: label, number input, unit, and a "Source" text input: "Points per casualty | input shows 25 (edited; the old value 10 struck through beside it) | points per casualty | Source: assumed"; "Cap | 50 | points | Source: assumed". Under the form a muted line "Source = where the number comes from: 'assumed' or a reference (doctrine, after-action report)".
 (c) a validation strip: "✓ Valid — the loader accepts this edit" (or an error example below it in grey: "✗ Cannot remove item 'ammo_556_box': 3 requests still use it").
 (d) bottom action bar: "1 unsaved change" · outline "Discard" · black "Save as v4 and reload".
RIGHT (380 px) — two cards:
 "Effect on the queue now" — small table Request | Score now → after | Rank now → after: "R-12 · 2 wounded | 127 → 157 | #1 → #1", "R-17 · 1 wounded | 121 → 136 | #2 → #2", "R-15 · 1 wounded | 115 → 130 | #3 → #3", "R-16 · 0 wounded | 110 → 110 | #4 → #4", plus a muted line "Approved flights keep the numbers they were approved with".
 "History" — a vertical list of versions of this section: "v3 · 14:02 UTC · cap 60 → 50", "v2 · 11:40 UTC · points 8 → 10", "v1 · 06:00 UTC · first load"; each with a "View" link; the current one marked "current".

## v2 prompts

## Shared part (prefix of every prompt)

Desktop operator console (1440x900) for an OFFLINE drone resupply command post. STYLE — copy exactly: light, strictly GRAYSCALE (no hue anywhere: background #F5F5F5, cards #FFFFFF, text #0E0E0E, muted text #525252, borders #D1D1D1, grid lines #BDBDBD), Inter with tabular numbers, 4 px radius, flat white cards with 1 px border and a tiny shadow. Emphasis comes from SHAPE, bold weight, filled vs outline and underline, never colour.
REQUEST GLYPHS (shape = state, used everywhere: map, lists, legend): Open = filled black circle; In progress = filled diamond; Needs clarification = filled triangle; Closed = hollow grey square outline; Attention (lost/overdue flight) = tiny near-black dot with white stroke at the glyph's top-right; Selected = 2 px black ring around the glyph; several requests at one spot = small grey pill with the count; HELD = small uppercase bordered tag. Post = small white square with grey border. Landmark = tiny grey rotated square with grey label.
SHELL: left NAV RAIL 96 px wide, solid black, brand "ELEOS" at top, white line icons with labels underneath: "Map", "Statistics", "Rules" (dimmed, tiny "soon" tag). Top HEADER bar (white, bottom border): uppercase micro label "NEEDS ATTENTION", then counters, each = glyph + bold number + label, underlined when clickable: "▲ 3 need clarification", "• 2 overdue", "• 1 lost", "• 1 returned", "○ 1 held", "? 2 without location"; on the right "Live · updated 3 s ago" with a small black dot, and "16:44 UTC".

## Map

SCREEN: Map tab, nothing selected.
Below the header, left to right: (1) REQUEST LIST panel 320 px, (2) the MAP filling the rest.

(1) REQUEST LIST (white panel, title "Requests 11", sort control "Most urgent first", search box). It shows EVERY request, including those the map cannot place, so the operator decides with the full picture. Two groups with sticky group headers:
 • "WITHOUT LOCATION · 2" (first, separated by a dashed border, each row has an outlined tag "No place" and the question the system asked): "R-15 · Oak-7 · ▲ · 3 tourniquets, 1 wounded · 9m · Asked: Where are you? Send grid x y in km.", "R-18 · Ash-3 · ▲ · water 10 L · 4m · Asked: Where are you?". Under each, the raw radio text in small muted italics: "Oak-7: need 3 tourniquets fast, one down".
 • "ON MAP · 9": rows with glyph, id, call sign, main items, distance from post, waiting time; e.g. "● R-12 Birch-2 · 4 tourniquets, 6 bandages · 7.5 km · 14m", "◆ R-14 Pine-1 · ammo 2 boxes · 4.0 km · 8m · F-7 in flight", "▲ R-16 Elm-4 · water ? L · 7.8 km · 19m", "● R-17 Cedar-6 · water 5 L · 6.7 km · 22m" with attention dot and "1 lost", "◆ R-19 Willow-9 · bandages 4 · 4.7 km · 31m · F-9 overdue", "▲ R-20 Rowan-2 · 8.7 km · 11m", "● R-08 Fir-1 · HELD · agent: 2 flights lost to this place", "□ R-11 Maple-5 · closed".
 Each row is one line + one small muted line; the whole row is tappable.

(2) THE MAP — a drawn TERRAIN map (offline, no tiles), grayscale topographic style like a printed military 1:50 000 sheet: thin grey contour lines with a few elevation numbers (120, 140, 160), a winding river drawn as a light-grey band with a darker edge flowing from north-west to south-east, a forest drawn as dense small tree-dot stipple in the north-east whose southern edge is the "Tree line", scattered smaller woods, a dirt road (dashed double line) and a paved road (solid double line) crossing near the centre, a bridge over the river, a small village of grey building blocks in the south-west, faint field parcels. On top, a faint km grid every 1 km with labels every 2 km at the edges (x = east −10..+10, y = north −10..+10) and a scale bar "2 km".
 OUR POST is the exact CENTRE of the map at (0, 0): post square labelled "Post (0, 0)". Thin dashed rings around the post: "5 km spool · 4.2 km", "10 km spool · 8.3 km"; dotted "Battery · 9.6 km".
 Landmarks: "Tree line" at (4.2, 6.1), "Water tower" at (−2.0, 3.5).
 Requests as glyphs at their x, y with tiny labels "R-12 · 14m": R-12 (4.2, 6.1) open; R-14 (−2.0, 3.5) in progress; R-16 (3.5, 7.0) needs clarification; R-11 (1.8, 2.4) closed; R-17 (6.0, −3.0) open + attention dot; R-19 (−4.5, −1.5) in progress + attention; R-20 (2.0, 8.5) needs clarification; R-08 (−6.0, 5.0) open with HELD tag; a count pill "2" at (−3.0, −6.0).
 Flights: thin black line from the post to the destination with a small drone mark mid-way labelled "F-7 · D-3"; overdue F-9 as a dashed black line; a lost flight as a short line ending in "×".
 Map corner cards: bottom-right a collapsible "Legend" card (glyph shapes, attention, selected, shared spot, post, landmark, flight line styles, reach rings); bottom-left a card "2 without location →" that points to the group in the list. Top-right: zoom + / − and a "Centre on post" button.

## Map, request selected

SCREEN: Map tab, the operator clicked R-12. Same terrain map, request list and header as the Map screen.
Layout left to right: request list (320 px, row R-12 highlighted with a black left bar) | MAP | DETAILS PANEL on the RIGHT (420 px, white, full height, close "×").
The MAP has PANNED LEFT so the selected R-12 sits in the middle of the map area that is still visible between the list and the details panel; R-12 has a black selection ring, a thin dashed line from the post to it labelled "7.5 km"; the post (0,0) is still visible; other glyphs at 50 % opacity. Legend collapsed to a small "Legend" button.

DETAILS PANEL (scrollable; panel title bold 17 px "R-12 · Birch-2"; sections with 14 px semibold titles, compact tables, numbers right-aligned):
1. Summary line: "● Open · Life-saving · 2 wounded · Waiting 14m (since 16:30 UTC, first message)".
2. AGENT PROPOSAL card (bordered, black header strip "Proposal · round 3 · attempt 1"): "Drone D-2 · spool 10 km · cargo 1.5 kg · 7.5 km". Score "162 = urgency 100 + casualties 40 + waiting 22", each term with a tiny grey reference "kb/triage#urgency v3". Seven checks as a compact two-column list with ✓ or ✗: weight ✓ 1.5/2.0 kg, battery ✓ 7.5/9.6 km, fiber ✓ 7.5/8.3 km, stock ✓, need ✓, drone ✓ ready, request ✓ open. Buttons: primary black "Approve" and outline "Reject…" (reject opens reasons: Skip for now, Drone unavailable, Hold, Other + text). Tiny muted note "Also decidable in the IDE chat; whichever comes first wins."
3. PLACE: "near the tree line" (as said) · 4.2 E, 6.1 N km · source "landmark" · inside 10 km spool reach.
4. NEEDS table: Item | Requested | Delivered | In flight | Still needed: Tourniquet 4|0|0|4; Bandage 6|2|0|4; Water 5 L|0|5 L|0. Row below with a triangle glyph: "Waiting for quantity: ammo — 'some mags' · Asked: How many magazines?".
5. MESSAGES: two message cards with time and raw radio text, extracted words underlined: "16:30 Birch-2: need 4 tourniquets and bandages near the tree line, 2 wounded"; "16:36 Birch-2: correction, 6 bandages, also some mags (merged into R-12)".
6. FLIGHTS: "F-6 · D-2 · 10 km spool · bandages ×2 · Delivered 16:41". "Losses to this place: 0 of 2".
7. AUDIT TRAIL: vertical timeline, each row time · source (intake / agent / operator / simulator) · summary · short hash: "16:30 intake · request created · a3f9…", "16:36 intake · repeat merged · 51b2…", "16:38 agent · proposal 162 · 7c1e…", "16:38 operator via UI · approved F-6 · 91d0…", "16:41 simulator · F-6 delivered · e44b…". Footer "Hash chain verified ✓".

## Statistics

SCREEN: Statistics tab (nav rail "Statistics" active). Page title bold "Statistics" with a segmented control "Messages | Shift" (Messages selected) and a time range control "This shift (06:00–now) ▾". Grayscale only: charts in black, dark grey and light grey with hatching for the third series; numbers tabular.

ROW 1 — six KPI cards (label small muted, value large bold, small muted sub-line):
"Received 142 · this shift", "Processed 128 · 90 %", "Waiting for intake 6 · ≈ 1m 48s at 18 s/message", "Failed 3 · need manual entry", "Intake time 17.6 s · median per message", "Without location 2 · asked 'Where are you?'".

ROW 2 — left (2/3 width): chart "Messages per 10 minutes": black bars = received, grey bars = processed, thin line = waiting for intake (backlog), x axis 06:00 … 16:40, a visible burst at 14:20 (15 messages) where the backlog line climbs to 9 and then drains. Right (1/3): "What messages became" horizontal stacked bar + legend with counts: New request 61 · Merged into an open request 19 · Needs clarification 23 · Failed 3 · Waiting 6; below it "Why clarification" small list: No place 9 · Unknown place 'old barn' 5 · Vague quantity 7 · Unknown item 2.

ROW 3 — "Failed messages (3)" table, full width: Time | Raw text | Intake error | Tries | action. Rows: "16:22 | Rook-4: uh... [static] ...need... [static] | no item recognised | 5 | Recover…" ; "15:58 | Hawk-2: same as before but double | repeat without an open request to merge into | 1 | Recover…" ; "14:21 | ... | model reply invalid after 5 tries | 5 | Recover…". "Recover…" is an outline button (opens a form to type the request by hand or attach it to an existing request).

ROW 4 — "Recent messages" table with filter chips All / Waiting / Failed / No location: Time | Sender | Raw text (truncated) | Result | Request. Rows like "16:43 | Oak-7 | need 3 tourniquets fast, one down | ▲ no place | R-15", "16:41 | Birch-2 | correction, 6 bandages, also some mags | merged | R-12", "16:40 | Pine-1 | 2 boxes of ammo at the water tower | ● new | R-14", "16:39 | — | (waiting for intake, 2nd in line) | … | —".

Right column (narrow, beside rows 3–4) compact cards for the shift: "Requests" (● open 4, ◆ in progress 3, ▲ clarification 3, □ closed 12, HELD 1); "Flights" (delivered 9, returned 1, lost 1, overdue 1, in the air 2); "Fleet" (ready 2, in flight 2, lost 1, maintenance 0); "Spools" (5 km: 6, 10 km: 3); "Stock" mini table item | on hand | used | lost (Tourniquet 18|12|2, Bandage 40|22|4, Water L 60|35|5, Ammo box 14|9|1).
