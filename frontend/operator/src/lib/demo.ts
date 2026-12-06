import type { InboxMessage, Request } from "./types";

// One fictional moment of a shift (16:44 UTC). Replaced by the store later.
export const NOW = "16:44 UTC";

export const REQUESTS: Request[] = [
  {
    id: "R-12", sender: "Birch-2", state: "open", urgency: "life_saving", casualties: 2, waitingMin: 14, received: "16:30:12",
    place: { x: 4.2, y: 6.1, said: "near the tree line" },
    status: "Waiting for a flight",
    proposal: "D-2 with 4 tourniquets, 4 pressure bandages · 10 km spool · 7.4 km",
    needs: [
      { item: "Tourniquets", requested: 4, delivered: 0, inFlight: 0, stillNeeded: 4 },
      { item: "Pressure bandages", requested: 6, delivered: 2, inFlight: 0, stillNeeded: 4 },
      { item: "Water", unit: "L", requested: 5, delivered: 0, inFlight: 5, stillNeeded: 0 },
    ],
    unclear: ["Ammunition: “some mags”. Asked: How many magazines?"],
    flights: [
      { id: "F-6", status: "Delivered", what: "2 pressure bandages", drone: "D-2", spool: "10 km", cargo: "2 pressure bandages · 0.2 kg", approved: "16:38", due: "16:46", ended: "16:41", reportedBy: "simulator", history: [{ time: "16:38", source: "operator", what: "approved (via IDE)" }, { time: "16:38", source: "simulator", what: "took off" }, { time: "16:41", source: "simulator", what: "delivered" }] },
      { id: "F-8", status: "In flight", what: "carrying 5 L water", drone: "D-4", spool: "10 km", cargo: "5 L water · 5.0 kg", approved: "16:42", due: "16:50", history: [{ time: "16:42", source: "operator", what: "approved" }, { time: "16:42", source: "simulator", what: "took off" }] },
    ],
    messages: [
      { time: "16:30:12", note: "new request", text: "need 4 tourniquets and bandages near the tree line, 2 wounded" },
      { time: "16:36:40", note: "merged into R-12", text: "correction, 6 bandages, also some mags" },
    ],
    extracted: [
      { field: "Place", value: "tree line · 4.2 E, 6.1 N", quote: "near the tree line" },
      { field: "Casualties", value: "2", quote: "2 wounded" },
      { field: "Tourniquets", value: "4", quote: "4 tourniquets" },
      { field: "Bandages", value: "6", quote: "6 bandages" },
    ],
    history: [
      { time: "16:30", source: "intake", what: "request created" },
      { time: "16:36", source: "intake", what: "repeat merged" },
      { time: "16:38", source: "operator", what: "approved F-6" },
      { time: "16:41", source: "simulator", what: "F-6 delivered" },
      { time: "16:42", source: "operator", what: "approved F-8" },
    ],
  },
  {
    id: "R-17", sender: "Cedar-6", state: "open", urgency: "life_saving", casualties: 1, waitingMin: 22, received: "16:22:05",
    place: { x: 6, y: -3, said: "grid 6.0 −3.0" }, attention: "lost",
    status: "F-5 lost · retry possible",
    needs: [{ item: "Pressure bandages", requested: 2, delivered: 0, inFlight: 0, stillNeeded: 2 }],
    unclear: [],
    flights: [{ id: "F-5", status: "Lost", what: "fiber break · 1 of 2 losses here", drone: "D-1", spool: "10 km", cargo: "2 pressure bandages · 0.2 kg", approved: "16:23", due: "16:31", ended: "16:40", cause: "fiber break", reportedBy: "operator", history: [{ time: "16:23", source: "operator", what: "approved" }, { time: "16:24", source: "simulator", what: "took off" }, { time: "16:31", source: "simulator", what: "overdue" }, { time: "16:40", source: "operator", what: "lost · fiber break" }] }],
    messages: [{ time: "16:22:05", note: "new request", text: "2 bandages at grid 6 minus 3, one wounded" }],
    extracted: [
      { field: "Place", value: "6.0 E, −3.0 N", quote: "grid 6 minus 3" },
      { field: "Casualties", value: "1", quote: "one wounded" },
      { field: "Bandages", value: "2", quote: "2 bandages" },
    ],
    history: [
      { time: "16:22", source: "intake", what: "request created" },
      { time: "16:23", source: "operator", what: "approved F-5" },
      { time: "16:40", source: "operator", what: "F-5 lost · fiber break" },
    ],
  },
  {
    id: "R-15", sender: "Oak-7", state: "needs_clarification", urgency: "life_saving", casualties: 1, waitingMin: 10, received: "16:34:51",
    status: "Asked: where are you?",
    needs: [{ item: "Tourniquets", requested: 3, delivered: 0, inFlight: 0, stillNeeded: 3 }],
    unclear: ["Place unknown. Asked: Where are you? Send grid x y in km."],
    flights: [],
    messages: [{ time: "16:34:51", note: "new request · no place", text: "need 3 tourniquets fast, one down" }],
    extracted: [
      { field: "Place", value: "—", quote: "not said" },
      { field: "Casualties", value: "1", quote: "one down" },
      { field: "Tourniquets", value: "3", quote: "3 tourniquets" },
    ],
    history: [{ time: "16:34", source: "intake", what: "request created · asked for the place" }],
  },
  {
    id: "R-16", sender: "Elm-4", state: "needs_clarification", urgency: "life_saving", casualties: 0, waitingMin: 20, received: "16:24:33",
    place: { x: 3.5, y: 7, said: "grid 3.5 7.0" },
    status: "Asked: how many?",
    needs: [],
    unclear: ["Tourniquets: “some tq”. Asked: How many tourniquets?"],
    flights: [],
    messages: [{ time: "16:24:33", note: "new request · quantity unclear", text: "send some tq to grid 3.5 7" }],
    extracted: [
      { field: "Place", value: "3.5 E, 7.0 N", quote: "grid 3.5 7" },
      { field: "Tourniquets", value: "?", quote: "some tq" },
    ],
    history: [{ time: "16:24", source: "intake", what: "request created · asked for the quantity" }],
  },
  {
    id: "R-19", sender: "Willow-9", state: "in_progress", urgency: "ammunition", casualties: 0, waitingMin: 32, received: "16:12:09",
    place: { x: -4.5, y: -1.5, said: "grid −4.5 −1.5" }, attention: "overdue",
    status: "F-9 overdue",
    needs: [{ item: "Ammo boxes", requested: 2, delivered: 0, inFlight: 2, stillNeeded: 0 }],
    unclear: [],
    flights: [{ id: "F-9", status: "Overdue", what: "carrying 2 ammo boxes · confirm the outcome", drone: "D-3", spool: "5 km", cargo: "2 ammo boxes · 1.0 kg", approved: "16:15", due: "16:21", history: [{ time: "16:15", source: "operator", what: "approved" }, { time: "16:16", source: "simulator", what: "took off" }, { time: "16:31", source: "simulator", what: "overdue" }] }],
    messages: [{ time: "16:12:09", note: "new request", text: "two boxes of ammo, grid minus 4.5 minus 1.5" }],
    extracted: [
      { field: "Place", value: "−4.5 E, −1.5 N", quote: "grid minus 4.5 minus 1.5" },
      { field: "Ammo boxes", value: "2", quote: "two boxes of ammo" },
    ],
    history: [
      { time: "16:12", source: "intake", what: "request created" },
      { time: "16:15", source: "operator", what: "approved F-9" },
      { time: "16:31", source: "simulator", what: "F-9 overdue" },
    ],
  },
  {
    id: "R-08", sender: "Fir-1", state: "open", urgency: "ammunition", casualties: 0, waitingMin: 28, received: "16:16:44",
    place: { x: -6, y: 5, said: "grid −6.0 5.0" }, held: "agent: 2 flights lost to this place",
    status: "Held · 2 flights lost here",
    needs: [{ item: "Ammo boxes", requested: 1, delivered: 0, inFlight: 0, stillNeeded: 1 }],
    unclear: [],
    flights: [
      { id: "F-2", status: "Lost", what: "15:52 · earlier request to this place", drone: "D-1", spool: "10 km", cargo: "1 ammo box · 0.5 kg", approved: "15:41", due: "15:49", ended: "15:52", cause: "shot down", reportedBy: "operator", history: [{ time: "15:41", source: "operator", what: "approved" }, { time: "15:52", source: "operator", what: "lost · shot down" }] },
      { id: "F-4", status: "Lost", what: "16:28 · loss limit reached", drone: "D-2", spool: "10 km", cargo: "1 ammo box · 0.5 kg", approved: "16:18", due: "16:26", ended: "16:28", cause: "fiber break", reportedBy: "operator", history: [{ time: "16:18", source: "operator", what: "approved" }, { time: "16:19", source: "simulator", what: "took off" }, { time: "16:28", source: "operator", what: "lost · fiber break" }, { time: "16:28", source: "agent", what: "loss limit reached: request held" }] },
    ],
    messages: [{ time: "16:16:44", note: "new request", text: "box of ammo to grid minus 6, 5" }],
    extracted: [
      { field: "Place", value: "−6.0 E, 5.0 N", quote: "grid minus 6, 5" },
      { field: "Ammo boxes", value: "1", quote: "box of ammo" },
    ],
    history: [
      { time: "16:16", source: "intake", what: "request created" },
      { time: "16:18", source: "operator", what: "approved F-4" },
      { time: "16:28", source: "operator", what: "F-4 lost" },
      { time: "16:28", source: "agent", what: "held: 2 flights lost to this place" },
    ],
  },
  {
    id: "R-14", sender: "Pine-1", state: "in_progress", urgency: "ammunition", casualties: 0, waitingMin: 8, received: "16:36:02",
    place: { x: -2, y: 3.5, said: "at the water tower" },
    status: "F-7 in flight",
    needs: [{ item: "Ammo boxes", requested: 2, delivered: 0, inFlight: 2, stillNeeded: 0 }],
    unclear: [],
    flights: [{ id: "F-7", status: "In flight", what: "carrying 2 ammo boxes", drone: "D-3", spool: "5 km", cargo: "2 ammo boxes · 1.0 kg", approved: "16:40", due: "16:52", history: [{ time: "16:40", source: "operator", what: "approved" }, { time: "16:41", source: "simulator", what: "took off" }] }],
    messages: [{ time: "16:36:02", note: "new request", text: "2 boxes of ammo at the water tower" }],
    extracted: [
      { field: "Place", value: "water tower · −2.0 E, 3.5 N", quote: "at the water tower" },
      { field: "Ammo boxes", value: "2", quote: "2 boxes of ammo" },
    ],
    history: [
      { time: "16:36", source: "intake", what: "request created" },
      { time: "16:40", source: "operator", what: "approved F-7" },
    ],
  },
  {
    id: "R-18", sender: "Ash-3", state: "needs_clarification", urgency: "water_food", casualties: 0, waitingMin: 4, received: "16:40:18",
    status: "Asked: where are you?",
    needs: [{ item: "Water", unit: "L", requested: 10, delivered: 0, inFlight: 0, stillNeeded: 10 }],
    unclear: ["Place unknown. Asked: Where are you?"],
    flights: [],
    messages: [{ time: "16:40:18", note: "new request · no place", text: "low on water, 10 litres" }],
    extracted: [
      { field: "Place", value: "—", quote: "not said" },
      { field: "Water", value: "10 L", quote: "10 litres" },
    ],
    history: [{ time: "16:40", source: "intake", what: "request created · asked for the place" }],
  },
  {
    id: "R-11", sender: "Maple-5", state: "closed", urgency: "water_food", casualties: 0, waitingMin: 0, received: "15:10:27",
    place: { x: 1.8, y: 2.4, said: "grid 1.8 2.4" },
    status: "Delivered",
    needs: [{ item: "Water", unit: "L", requested: 5, delivered: 5, inFlight: 0, stillNeeded: 0 }],
    unclear: [],
    flights: [{ id: "F-1", status: "Delivered", what: "5 L water", drone: "D-2", spool: "5 km", cargo: "5 L water · 5.0 kg", approved: "15:20", due: "15:28", ended: "15:31", reportedBy: "simulator", history: [{ time: "15:20", source: "operator", what: "approved" }, { time: "15:31", source: "simulator", what: "delivered" }] }],
    messages: [{ time: "15:10:27", note: "new request", text: "5 litres of water, grid 1.8 2.4" }],
    extracted: [
      { field: "Place", value: "1.8 E, 2.4 N", quote: "grid 1.8 2.4" },
      { field: "Water", value: "5 L", quote: "5 litres" },
    ],
    history: [
      { time: "15:10", source: "intake", what: "request created" },
      { time: "15:31", source: "simulator", what: "F-1 delivered" },
    ],
  },
];

export const LANDMARKS = [
  { name: "Tree line", x: 4.2, y: 6.1 },
  { name: "Water tower", x: -2, y: 3.5 },
];

export const INBOX_SUMMARY = { received: 142, waiting: 6, waitingEta: "≈ 2 min", failed: 3, question: 7 };

export const INBOX: InboxMessage[] = [
  { time: "16:43", sender: "Oak-7", text: "need 3 tourniquets fast, one down", result: "▲ no place, asked", requestId: "R-15" },
  { time: "16:41", sender: "Birch-2", text: "correction, 6 bandages, also some mags", result: "merged", requestId: "R-12" },
  { time: "16:40", sender: "Ash-3", text: "low on water, 10 litres", result: "▲ no place, asked", requestId: "R-18" },
  { time: "16:40", sender: "—", text: "not read yet (2nd in line)", result: "waiting for intake" },
  { time: "16:36", sender: "Pine-1", text: "2 boxes of ammo at the water tower", result: "new request", requestId: "R-14" },
  { time: "16:22", sender: "Rook-4", text: "uh… [static] …need… [static]", result: "failed: no item recognised", failed: true },
  { time: "15:58", sender: "Hawk-2", text: "same as before but double", result: "failed: nothing to merge into", failed: true },
];
