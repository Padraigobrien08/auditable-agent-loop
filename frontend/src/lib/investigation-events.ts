/** The analyst's event stream (`analyst/events.py`) and what the screen derives from it. */

export type OutcomeRange = {
  name: string;
  value: number;
  low: number;
  high: number;
  clear: boolean;
  basis: "estimated" | "exact";
};

export type Finding = {
  status: "answered" | "declined";
  headline: string;
  outcomes: OutcomeRange[];
  changes: Record<string, number>;
  doubts: string[];
  would_settle_it: string | null;
  models_tried: number;
  models_kept: number;
};

export type InvestigationEvent = {
  investigator: string;
  seq: number;
  round: number;
  kind: "started" | "step" | "finding" | "failed";
  tool: string | null;
  why: string | null;
  arguments: Record<string, unknown>;
  summary: string | null;
  result: Record<string, unknown>;
  ok: boolean;
  finding: Finding | null;
  cost_usd: number;
};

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

/** What became of each model once they were checked on unseen weeks. */
export function modelVerdicts(events: InvestigationEvent[]): Map<string, "kept" | "dropped"> {
  const compared = events.find((e) => e.tool === "compare" && e.ok);
  const verdicts = new Map<string, "kept" | "dropped">();
  for (const name of (compared?.result.kept as string[] | undefined) ?? []) verdicts.set(name, "kept");
  for (const name of (compared?.result.dropped as string[] | undefined) ?? []) verdicts.set(name, "dropped");
  return verdicts;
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

/** "ad_spend" -> "Ad spend" */
export function columnLabel(name: string): string {
  const words = name.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
