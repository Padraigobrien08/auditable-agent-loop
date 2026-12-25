"use client";

import { useEffect, useRef, useState } from "react";

import {
  columnLabel,
  fitEffects,
  groupByRound,
  modelVerdicts,
  readEvents,
  type Finding,
  type InvestigationEvent,
} from "@/lib/investigation-events";
import { describeStep, formatChange } from "@/lib/what-if";

const TITLES: Record<string, string> = {
  look: "Looked at the data",
  fit: "Tried a model",
  challenge: "Tried to prove it wrong",
  compare: "Tested on weeks it hadn’t seen",
  simulate: "Ran the what-if",
};

type Status = "idle" | "running" | "done" | "stopped" | "failed";

const pct = (percent: number) => formatChange(percent / 100, 1);

function Step({ event, verdict }: Readonly<{ event: InvestigationEvent; verdict?: "kept" | "dropped" }>) {
  const effects = event.ok ? fitEffects(event) : [];
  return (
    <div className="min-w-0">
      <p className="flex flex-wrap items-baseline gap-x-3">
        <span className="font-medium">{TITLES[event.tool ?? ""] ?? "Tried a step"}</span>
        {verdict ? (
          <span
            className={`rounded-full border px-2 text-[13px] ${
              verdict === "kept"
                ? "border-[var(--status-success-border)] text-[var(--status-success-ink)]"
                : "border-[var(--border)] text-[var(--muted)]"
            }`}
          >
            {verdict === "kept" ? "Kept" : "Dropped"}
          </span>
        ) : null}
      </p>
      {event.why ? <p className="mt-1 max-w-[65ch]">{event.why}</p> : null}
      <p className="mt-1 max-w-[65ch] text-[13px] text-[var(--muted)]">
        {event.ok ? "" : "Didn’t work: "}
        {event.summary}
      </p>
      {effects.length ? (
        <dl className="mt-2 flex flex-wrap gap-x-8 gap-y-2 text-[13px]">
          {effects.map((e) => (
            <div key={e.driver}>
              <dt className="text-[var(--muted)]">
                {describeStep(columnLabel(e.driver), e.doubled ? 1 : 0.1)}
              </dt>
              <dd className="tabular-nums">
                <span className="text-lg font-semibold">{pct(e.percent)}</span>{" "}
                <span className="text-[var(--muted)]">
                  {pct(e.likely[0])} to {pct(e.likely[1])}
                </span>
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  );
}

function Answer({ finding }: Readonly<{ finding: Finding }>) {
  const [main, ...others] = finding.outcomes;
  return (
    <section aria-label="Answer" className="mt-8">
      <h2 className="max-w-[24ch] text-3xl font-semibold leading-tight tracking-tight sm:text-4xl">
        {finding.headline}
      </h2>
      {main ? (
        <p className="mt-4 text-lg">
          Likely {formatChange(main.low)} to {formatChange(main.high)}.{" "}
          <span className="text-[var(--muted)]">Estimated from past data, not proven.</span>
        </p>
      ) : null}
      {others.map((o) => (
        <p key={o.name} className="mt-1 text-[var(--muted)]">
          {columnLabel(o.name)}: {formatChange(o.value)}, likely {formatChange(o.low)} to {formatChange(o.high)}.
        </p>
      ))}
      {finding.doubts.length || finding.would_settle_it ? (
        <div className="mt-6 grid gap-6 sm:grid-cols-2">
          {finding.doubts.length ? (
            <div>
              <h3 className="font-medium">Why it could be wrong</h3>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {finding.doubts.map((doubt) => (
                  <li key={doubt}>{doubt}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {finding.would_settle_it ? (
            <div>
              <h3 className="font-medium">What would settle it</h3>
              <p className="mt-1">{finding.would_settle_it}</p>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

export function Investigation({ dataset, question }: Readonly<{ dataset: string; question: string }>) {
  const [events, setEvents] = useState<InvestigationEvent[]>([]);
  const [status, setStatus] = useState<Status>("idle");
  const [problem, setProblem] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  async function start() {
    const current = new AbortController();
    controller.current = current;
    setEvents([]);
    setProblem(null);
    setStatus("running");
    const fail = (message: string) => {
      setProblem(message);
      setStatus("failed");
    };
    try {
      const res = await fetch(`/api/what-if/${encodeURIComponent(dataset)}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
        signal: current.signal,
      });
      if (!res.ok || !res.body) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        return fail(body?.detail ?? "The investigation could not start.");
      }
      let last: InvestigationEvent | undefined;
      for await (const event of readEvents(res.body)) {
        last = event;
        setEvents((all) => [...all, event]);
      }
      if (last?.kind === "finding") setStatus("done");
      else fail("The investigation broke off before it reached an answer.");
    } catch {
      if (current.signal.aborted) setStatus("stopped");
      else fail("The connection dropped before there was an answer.");
    }
  }

  const running = status === "running";
  const finding = events.find((e) => e.kind === "finding")?.finding ?? null;
  const rounds = groupByRound(events);
  const verdicts = modelVerdicts(events);

  return (
    <section aria-label="Investigation" className="text-[15px] leading-relaxed">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className={finding ? "text-lg text-[var(--muted)]" : "text-3xl font-semibold tracking-tight sm:text-4xl"}>
          {question}
        </h1>
        <button
          type="button"
          onClick={running ? () => controller.current?.abort() : start}
          className="rounded-control bg-[var(--chat-primary)] px-5 py-2.5 font-medium text-[var(--chat-primary-ink)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
        >
          {running ? "Stop" : status === "idle" ? "Find out" : "Run again"}
        </button>
      </div>
      {status === "idle" ? (
        <p className="mt-3 max-w-[60ch] text-[var(--muted)]">
          An agent will test different explanations of the shop’s past sales, and you can watch it work.
        </p>
      ) : null}

      {finding ? <Answer finding={finding} /> : null}
      {problem ? (
        <p role="alert" className="mt-6 text-[var(--status-danger-ink)]">
          {problem}
        </p>
      ) : null}
      {status === "stopped" ? <p className="mt-6 text-[var(--muted)]">You stopped it before it had an answer.</p> : null}

      {rounds.length || running ? (
        <div className="mt-10">
          <h2 className="text-lg font-semibold">{finding ? "How it worked this out" : "Working it out"}</h2>
          <ol aria-live="polite" className="mt-3">
            {rounds.map((steps, i) => (
              <li key={steps[0].seq} className="grid grid-cols-[1.75rem_1fr] border-t border-[var(--border)] py-5">
                <span aria-hidden className="tabular-nums text-[var(--muted)]">
                  {i + 1}
                </span>
                <div>
                  {steps.length > 1 ? (
                    <p className="mb-3 text-[13px] text-[var(--muted)]">{steps.length} experiments at the same time</p>
                  ) : null}
                  <div className={steps.length > 1 ? "grid gap-6 md:grid-cols-2" : ""}>
                    {steps.map((event) => (
                      <Step key={event.seq} event={event} verdict={event.tool === "fit" ? verdicts.get(String(event.result.model)) : undefined} />
                    ))}
                  </div>
                </div>
              </li>
            ))}
            {running ? (
              <li className="border-t border-[var(--border)] py-5 pl-7 text-[var(--muted)]">
                <span className="motion-safe:animate-pulse">Deciding what to try next</span>
              </li>
            ) : null}
          </ol>
        </div>
      ) : null}
    </section>
  );
}
