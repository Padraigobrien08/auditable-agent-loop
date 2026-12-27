"use client";

import { useEffect, useRef, useState } from "react";

import { Assumptions } from "@/components/what-if/assumptions";
import {
  columnLabel,
  dependence,
  fitEffects,
  groupByRound,
  readEvents,
  type Finding,
  type Verdict,
  type InvestigationEvent,
} from "@/lib/investigation-events";
import { describeStep, formatChange } from "@/lib/what-if";

const TITLES: Record<string, string> = {
  scope: "Read the question",
  look: "Looked at the data",
  fit: "Tried a model",
  challenge: "Tried to prove it wrong",
  depends_on: "Checked what the answer rests on",
  linked: "Looked for columns the change might cause",
  judge: "Judged what causes what",
  leave_out: "Acted on that judgement",
  test_unseen: "Tested on weeks it hadn’t seen",
  simulate: "Ran the what-if",
};

const VERDICTS: Record<Verdict, string> = {
  caused_by_change: "caused by the change",
  separate_cause: "a separate cause",
  cannot_tell: "can’t tell",
};

type Status = "idle" | "running" | "done" | "stopped" | "failed";

const pct = (percent: number) => formatChange(percent / 100, 1);

function Step({ event }: Readonly<{ event: InvestigationEvent }>) {
  const effects = event.ok ? fitEffects(event) : [];
  const rests = dependence(event);
  const verdicts = event.ok && event.tool === "judge" ? Object.entries(event.result.verdicts ?? {}) : [];
  const reasons = (event.result.reasons ?? {}) as Record<string, string>;
  return (
    <div className="min-w-0">
      <p className="flex flex-wrap items-baseline gap-x-3">
        <span className="font-medium">{TITLES[event.tool ?? ""] ?? "Tried a step"}</span>
        <span
          className={`rounded-full border px-2 text-[13px] ${
            event.by === "code"
              ? "border-[var(--border)] text-[var(--muted)]"
              : "border-[var(--accent)] text-[var(--accent)]"
          }`}
        >
          {event.by === "code" ? "Standard check" : "Agent"}
        </span>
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
      {verdicts.length ? (
        <ul className="mt-2 max-w-[65ch] space-y-1 text-[13px]">
          {verdicts.map(([column, verdict]) => (
            <li key={column}>
              <span className="font-medium">
                {columnLabel(column)}: {VERDICTS[verdict as Verdict]}.
              </span>{" "}
              {reasons[column]}
            </li>
          ))}
        </ul>
      ) : null}
      {rests.length ? (
        <dl className="mt-2 grid max-w-sm grid-cols-[1fr_auto] gap-x-6 gap-y-1 text-[13px]">
          {rests.map((r) => (
            <div key={r.label} className="contents">
              <dt className="text-[var(--muted)]">{r.label}</dt>
              <dd className="text-right font-medium tabular-nums">{pct(r.percent)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  );
}

function Answer({ dataset, original }: Readonly<{ dataset: string; original: Finding }>) {
  const [finding, setFinding] = useState(original);
  const [corrected, setCorrected] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function correct(column: string, verdict: Verdict) {
    const before = finding.assumptions ?? [];
    const verdicts = Object.fromEntries(before.map((a) => [a.column, a.verdict]));
    setBusy(true);
    setProblem(null);
    try {
      const res = await fetch(`/api/what-if/${encodeURIComponent(dataset)}/revise`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          outcome: finding.outcome,
          changes: finding.changes,
          verdicts: { ...verdicts, [column]: verdict },
        }),
      });
      if (!res.ok) throw new Error();
      const revised = (await res.json()) as Finding;
      const reasons = new Map(before.map((a) => [a.column, a.reason]));
      setFinding({
        ...revised,
        // The agent’s doubts were about its own answer, but still apply to the data.
        doubts: original.doubts,
        would_settle_it: original.would_settle_it,
        assumptions: revised.assumptions?.map((a) => ({ ...a, reason: reasons.get(a.column) ?? null })),
      });
      setCorrected((all) => new Set(all).add(column));
    } catch {
      setProblem("The answer could not be updated. Nothing has changed.");
    } finally {
      setBusy(false);
    }
  }

  const [main, ...others] = finding.outcomes;
  return (
    <section aria-label="Answer" aria-live="polite" className="mt-8">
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
      <Assumptions
        assumptions={finding.assumptions ?? []}
        cause={Object.keys(finding.changes).map(columnLabel).join(" and ")}
        corrected={corrected}
        busy={busy}
        onCorrect={correct}
      />
      {problem ? (
        <p role="alert" className="mt-3 text-[13px] text-[var(--status-danger-ink)]">
          {problem}
        </p>
      ) : null}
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

export function Investigation({ dataset, examples }: Readonly<{ dataset: string; examples: string[] }>) {
  const [question, setQuestion] = useState(examples[0] ?? "");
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
        body: JSON.stringify({ question: question.trim() }),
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

  return (
    <section aria-label="Investigation" className="text-[15px] leading-relaxed">
      <h1 className={finding ? "text-lg text-[var(--muted)]" : "text-3xl font-semibold tracking-tight sm:text-4xl"}>
        Ask a what-if question
      </h1>
      <form
        className="mt-4 flex flex-wrap gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (running) controller.current?.abort();
          else void start();
        }}
      >
        <input
          aria-label="Your question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          readOnly={running}
          required
          minLength={5}
          maxLength={300}
          className="min-w-0 flex-1 basis-72 rounded-control border border-[var(--border)] bg-transparent px-4 py-2.5 text-base focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
        />
        <button
          type="submit"
          className="rounded-control bg-[var(--chat-primary)] px-5 py-2.5 font-medium text-[var(--chat-primary-ink)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
        >
          {running ? "Stop" : "Find out"}
        </button>
      </form>
      {status === "idle" ? (
        <>
          <ul aria-label="Example questions" className="mt-3 flex flex-wrap gap-x-5 gap-y-1">
            {examples.map((example) => (
              <li key={example}>
                <button type="button" onClick={() => setQuestion(example)} className="py-1 text-left underline underline-offset-4">
                  {example}
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-6 max-w-[60ch] text-[var(--muted)]">
            The data is three years of weekly sales from a made-up shop: price, ad spend, web visits, emails
            sent and a rival’s price. Code runs the standard checks, and an agent judges what causes what. You can
            watch both work.
          </p>
        </>
      ) : null}

      {finding ? <Answer dataset={dataset} original={finding} /> : null}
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
                      <Step key={event.seq} event={event} />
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
