import recorded from "./explain-example.json";
import type { InvestigationEvent, SavedRun } from "./investigation-events";

const events = recorded as unknown as InvestigationEvent[];
const last = events[events.length - 1];

/**
 * One real run that ships with the page, so there is always something to replay: on a new server, with live
 * runs off, or with no server at all. Copied unchanged by `scripts/export_explain_example.py`.
 */
export const EXAMPLE_RUN: SavedRun = {
  id: "example",
  dataset: "bikes",
  target: "rides",
  mode: "team",
  status: "finished",
  headline: last.explanation?.headline ?? null,
  cost_usd: last.cost_usd,
  created_at: "2026-12-27T00:00:00Z",
  events,
};

export const EXAMPLE_NOTE =
  "A real practice run from 27 December 2026, unedited. It used only the first 16 months of the data, and some of what you see has been improved since.";
