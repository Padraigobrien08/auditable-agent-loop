"use client";

import { useEffect, useRef, useState } from "react";

import { columnLabel, readEvents, type Insight, type InvestigationEvent, type Report } from "@/lib/investigation-events";

type Status = "idle" | "running" | "done" | "stopped" | "failed";

const GROUPS: { status: Insight["status"]; title: string }[] = [
  { status: "held_up", title: "Held up on years the agents never saw" },
  { status: "could_not_check", title: "Couldn’t be checked" },
  { status: "did_not_hold", title: "Didn’t hold up" },
  { status: "explained_away", title: "Explained by something else" },
];

const STEPS: Record<string, string> = {
  suspects: "Is something else behind it?",
  allow_for: "Allowed for that",
  test_link: "Tested its explanation",
  test_season: "Tested its explanation",
  test_trend: "Tested its explanation",
  no_test: "Looked for a way to test its explanation",
  conclude: "Made up its mind",
};

const SUSPICIONS: Record<string, string> = {
  common_cause: "could be behind both",
  step_in_between: "a step in between",
  result: "a result, not a cause",
  neither: "not behind it",
  cannot_tell: "can’t tell",
};

function Steps({ steps }: Readonly<{ steps: InvestigationEvent[] }>) {
  return (
    <ol className="mt-3 space-y-3 border-l border-[var(--border)] pl-4 text-[13px]">
      {steps.map((step) => {
        const verdicts = Object.entries((step.result.verdicts ?? {}) as Record<string, string>);
        const reasons = (step.result.reasons ?? {}) as Record<string, string>;
        return (
          <li key={step.seq} className="max-w-[65ch]">
            <p className="font-medium">
              {STEPS[step.tool ?? ""] ?? "Took a step"}{" "}
              <span className="font-normal text-[var(--muted)]">{step.by === "code" ? "Code" : "Agent"}</span>
            </p>
            {step.why ? <p>{step.why}</p> : null}
            {verdicts.map(([column, verdict]) => (
              <p key={column}>
                {columnLabel(column)}: {SUSPICIONS[verdict] ?? verdict}. {reasons[column]}
              </p>
            ))}
            <p className="text-[var(--muted)]">
              {step.ok ? "" : "Not used: "}
              {step.summary}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

function Pattern({ insight, steps }: Readonly<{ insight: Insight; steps: InvestigationEvent[] }>) {
  const main = insight.status === "held_up" && insight.interest !== "obvious";
  return (
    <li className="border-t border-[var(--border)] py-5">
      <p className={`max-w-[50ch] font-semibold ${main ? "text-xl" : "text-base"}`}>{insight.headline}</p>
      <p className="mt-1 max-w-[65ch] tabular-nums">{insight.detail}</p>
      {insight.explanation ? (
        <p className="mt-2 max-w-[65ch]">
          <span className="text-[var(--muted)]">The agent’s explanation, not proven:</span> {insight.explanation}
        </p>
      ) : null}
      {insight.would_disprove ? (
        <p className="mt-1 max-w-[65ch]">
          <span className="text-[var(--muted)]">What would prove that wrong:</span> {insight.would_disprove}
        </p>
      ) : null}
      {steps.length ? (
        <details className="mt-3">
          <summary className="cursor-pointer text-[13px] underline underline-offset-4">How it was investigated</summary>
          <Steps steps={steps} />
        </details>
      ) : null}
    </li>
  );
}

function Results({ report, stepsOf }: Readonly<{ report: Report; stepsOf: (who: string) => InvestigationEvent[] }>) {
  const held = report.insights.filter((i) => i.status === "held_up");
  const obvious = held.filter((i) => i.interest === "obvious").length;
  return (
    <section aria-label="Insights" aria-live="polite" className="mt-10">
      <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">
        {held.length === 0 ? "Nothing held up" : `${held.length} ${held.length === 1 ? "pattern" : "patterns"} held up`}
      </h2>
      <p className="mt-3 max-w-[65ch] text-[var(--muted)]">
        From {report.ideas_tried} tests on {report.explored}, then one final test each on {report.held_back}.
        {obvious ? ` The agents called ${obvious} of them obvious.` : ""}
      </p>
      {GROUPS.map(({ status, title }) => {
        const insights = report.insights.filter((i) => i.status === status);
        return insights.length ? (
          <div key={status} className="mt-8">
            <h3 className="text-[13px] font-medium text-[var(--muted)]">{title}</h3>
            <ul className="mt-2">
              {insights.map((insight) => (
                <Pattern key={insight.headline} insight={insight} steps={stepsOf(insight.investigator)} />
              ))}
            </ul>
          </div>
        ) : null;
      })}
    </section>
  );
}

export function InsightSearch({ dataset }: Readonly<{ dataset: string }>) {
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
      const res = await fetch(`/api/insights/${encodeURIComponent(dataset)}`, { method: "POST", signal: current.signal });
      if (!res.ok || !res.body) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        return fail(body?.detail ?? "The search could not start.");
      }
      let last: InvestigationEvent | undefined;
      for await (const event of readEvents(res.body)) {
        last = event;
        setEvents((all) => [...all, event]);
      }
      if (last?.kind === "report") setStatus("done");
      else fail("The search broke off before it finished.");
    } catch {
      if (current.signal.aborted) setStatus("stopped");
      else fail("The connection dropped before the search finished.");
    }
  }

  const running = status === "running";
  const scan = events.find((e) => e.tool === "scan");
  const patterns = Object.entries((scan?.result.patterns ?? {}) as Record<string, string>);
  const report = events.find((e) => e.kind === "report")?.report ?? null;
  const stepsOf = (who: string) => events.filter((e) => e.kind === "step" && e.investigator === who);

  return (
    <div>
      <button
        type="button"
        onClick={running ? () => controller.current?.abort() : start}
        className="rounded-control bg-[var(--chat-primary)] px-5 py-2.5 font-medium text-[var(--chat-primary-ink)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
      >
        {running ? "Stop" : status === "idle" ? "Look for patterns" : "Look again"}
      </button>
      {problem ? (
        <p role="alert" className="mt-6 text-[var(--status-danger-ink)]">
          {problem}
        </p>
      ) : null}
      {status === "stopped" ? <p className="mt-6 text-[var(--muted)]">You stopped it before it finished.</p> : null}

      {report ? <Results report={report} stepsOf={stepsOf} /> : null}

      {!report && (scan || running) ? (
        <section aria-label="Investigations" className="mt-10">
          <h2 className="text-lg font-semibold">
            {patterns.length
              ? `${patterns.length} ${patterns.length === 1 ? "agent" : "agents"}, one for each pattern`
              : "Testing every simple pattern"}
          </h2>
          {scan ? <p className="mt-1 text-[var(--muted)]">{scan.summary}</p> : null}
          <ul aria-live="polite" className="mt-4 grid gap-x-10 md:grid-cols-2">
            {patterns.map(([who, headline]) => (
              <li key={who} className="border-t border-[var(--border)] py-5">
                <p className="max-w-[50ch] font-semibold">{headline}</p>
                <Steps steps={stepsOf(who)} />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
