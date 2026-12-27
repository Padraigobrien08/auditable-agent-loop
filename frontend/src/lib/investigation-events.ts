/** The analyst's event stream (`analyst/events.py`) and what the screen derives from it. */

export type OutcomeRange = {
  name: string;
  value: number;
  low: number;
  high: number;
  clear: boolean;
  basis: "estimated" | "exact";
};

export type Verdict = "caused_by_change" | "separate_cause" | "cannot_tell";

export type Assumption = {
  column: string;
  verdict: Verdict;
  reason: string | null;
  /** The headline if this one judgement were the other way round. */
  if_switched: string;
};

export type Finding = {
  status: "answered" | "declined";
  headline: string;
  outcomes: OutcomeRange[];
  changes: Record<string, number>;
  doubts: string[];
  would_settle_it: string | null;
  /** The two below are missing in older recordings. */
  assumptions?: Assumption[];
  outcome?: string | null;
  models_tried: number;
  models_kept: number;
};

export type Insight = {
  /** Whose investigation it came from, matching `InvestigationEvent.investigator`. */
  investigator: string;
  /** `could_not_check`: the held-back months could not have shown it either way. */
  status: "held_up" | "did_not_hold" | "could_not_check" | "explained_away";
  headline: string;
  detail: string;
  interest: "obvious" | "worth_knowing" | null;
  explanation: string | null;
  would_disprove: string | null;
};

export type Report = { insights: Insight[]; ideas_tried: number; explored: string; held_back: string };

export type Claim = {
  /** `no_clear_sign`: it did not clearly help even on the earlier months, so it was not tested again. */
  status: "held_up" | "did_not_hold" | "could_not_check" | "no_clear_sign";
  about: "column" | "change";
  headline: string;
  detail: string;
  /** The agent's words, which code cannot check. */
  meaning: string | null;
};

export type OddPeriod = {
  when: string;
  miss: string;
  seen: string;
  event: string | null;
  /** What an outside source recorded that day. Missing in older recordings. */
  record?: string | null;
  source?: string | null;
  /** The agent's own word for how sure it is. Code checks only `recorded`, against the record. */
  sure: "recorded" | "know" | "guess" | "no_idea";
};

export type Explanation = {
  target: string;
  headline: string;
  detail: string;
  claims: Claim[];
  odd_periods: OddPeriod[];
  /** What is missing because an investigator failed or ran out of time. */
  gaps: string[];
  left_out: string[];
  experiments: number;
  kept: number;
  explored: string;
  held_back: string;
  explanation: string | null;
  would_disprove: string | null;
};

export type InvestigationEvent = {
  investigator: string;
  seq: number;
  round: number;
  /** Code runs the standard checks; the agent picks the rest. Missing in older recordings. */
  by?: "agent" | "code";
  kind: "started" | "step" | "finding" | "report" | "explanation" | "failed";
  tool: string | null;
  why: string | null;
  arguments: Record<string, unknown>;
  summary: string | null;
  result: Record<string, unknown>;
  ok: boolean;
  finding: Finding | null;
  report?: Report | null;
  explanation?: Explanation | null;
  cost_usd: number;
};

export type SavedRunSummary = {
  id: string;
  dataset: string;
  target: string;
  mode: string;
  /** `interrupted`: it went quiet without ending, as when the server restarts. */
  status: "running" | "finished" | "stopped" | "failed" | "interrupted";
  headline: string | null;
  cost_usd: number;
  created_at: string;
};

export type SavedRun = SavedRunSummary & { events: InvestigationEvent[] };

/** `live`: whether a new run can be started on this server. */
export type SavedRuns = { live: boolean; runs: SavedRunSummary[] };

/** Reads newline-delimited JSON, holding back a line until all of it has arrived. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<InvestigationEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      rest += decoder.decode(value, { stream: !done });
      const lines = rest.split("\n");
      rest = done ? "" : lines.pop()!;
      for (const line of lines) if (line.trim()) yield JSON.parse(line) as InvestigationEvent;
      if (done) return;
    }
  } finally {
    reader.releaseLock();
  }
}

export type Lane = { question: string; steps: InvestigationEvent[] };

/**
 * A team's steps in the order to show them: the lead's one by one, and each round of investigators as lanes
 * side by side. Lanes come from the lead's list of questions, so they do not move as steps arrive.
 */
export function groupByTeam(events: InvestigationEvent[]): (InvestigationEvent | Lane[])[] {
  const items: (InvestigationEvent | Lane[])[] = [];
  let lanes: Lane[] = [];
  for (const event of events) {
    if (event.kind !== "step") continue;
    const lane = lanes.find((l) => l.question === event.arguments.job);
    if (lane) {
      lane.steps.push(event);
      continue;
    }
    items.push(event);
    if (event.tool === "assign" && event.ok) {
      lanes = ((event.result.jobs ?? []) as string[]).map((question) => ({ question, steps: [] }));
      items.push(lanes);
    }
  }
  return items;
}

/** Steps the agent asked for at the same time share a round, so they are shown together. */
export function groupByRound(events: InvestigationEvent[]): InvestigationEvent[][] {
  const groups: InvestigationEvent[][] = [];
  for (const event of events) {
    if (event.kind !== "step") continue;
    const last = groups.at(-1);
    if (last?.[0].round === event.round) last.push(event);
    else groups.push([event]);
  }
  return groups;
}

type FitEffect = {
  if_up_10_percent: number;
  if_up_10_likely: [number, number];
  if_doubled_percent?: number;
  if_doubled_likely?: [number, number];
};

export type EffectLine = { driver: string; doubled: boolean; percent: number; likely: [number, number] };

export function fitEffects(event: InvestigationEvent): EffectLine[] {
  const effects = (event.result.effects ?? {}) as Record<string, FitEffect>;
  return Object.entries(effects).map(([driver, e]) =>
    e.if_doubled_percent !== undefined && e.if_doubled_likely
      ? { driver, doubled: true, percent: e.if_doubled_percent, likely: e.if_doubled_likely }
      : { driver, doubled: false, percent: e.if_up_10_percent, likely: e.if_up_10_likely },
  );
}

export type Dependence = { label: string; percent: number };

/** The answer with everything allowed for, then with each thing left out, biggest move first. */
export function dependence(event: InvestigationEvent): Dependence[] {
  if (event.tool !== "depends_on" || !event.ok) return [];
  const all = event.result.with_everything as { percent: number };
  const without = event.result.if_left_out as Record<string, { percent: number }>;
  const rows = Object.entries(without).map(([name, e]) => ({
    label: `Without ${columnLabel(name).toLowerCase()}`,
    percent: e.percent,
  }));
  rows.sort((a, b) => Math.abs(b.percent - all.percent) - Math.abs(a.percent - all.percent));
  return [{ label: "Everything allowed for", percent: all.percent }, ...rows];
}

/** "ad_spend" -> "Ad spend" */
export function columnLabel(name: string): string {
  const words = name.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
