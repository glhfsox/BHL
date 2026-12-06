// Shapes the console renders. Demo data only for now; later they come from the store (contracts/data/store.md).

export type RequestState = "open" | "in_progress" | "needs_clarification" | "closed";
export type Urgency = "life_saving" | "ammunition" | "water_food" | "other";

export interface Place {
  x: number; // km east of the post
  y: number; // km north of the post
  said: string; // as the sender said it
}

export interface Need {
  item: string; // display name
  sku?: string; // store sku (from the store; absent in demo data)
  unit?: "L";
  requested: number;
  delivered: number;
  inFlight: number;
  stillNeeded: number;
}

export interface FlightCard {
  id: string;
  status: "In flight" | "Overdue" | "Delivered" | "Lost" | "Returned";
  what: string;
  drone: string;
  spool: string;
  cargo: string;
  approved: string; // UTC, HH:MM
  due: string;
  ended?: string;
  cause?: string; // for a lost flight
  reportedBy?: "simulator" | "operator";
  history: HistoryEntry[];
}

export interface RadioMessage {
  time: string;
  note: string;
  text: string;
}

export interface Extracted {
  field: string;
  value: string;
  quote: string;
}

export interface HistoryEntry {
  time: string;
  source: "intake" | "operator" | "agent" | "simulator";
  what: string;
}

export interface Request {
  id: string;
  sender: string;
  state: RequestState;
  urgency: Urgency; // level of the most urgent item still needed, unclear items included
  casualties: number;
  waitingMin: number; // since the first message
  received: string; // UTC, HH:MM:SS
  place?: Place;
  attention?: "overdue" | "lost";
  held?: string; // reason
  status: string; // one line for the queue
  proposal?: string;
  needs: Need[];
  unclear: string[];
  flights: FlightCard[];
  messages: RadioMessage[];
  extracted: Extracted[];
  history: HistoryEntry[];
}

export interface InboxMessage {
  time: string;
  sender: string;
  text: string;
  result: string;
  requestId?: string;
  failed?: boolean;
}
