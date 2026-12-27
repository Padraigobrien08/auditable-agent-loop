"use client";

import { useEffect, useRef, useState } from "react";

import { readEvents, type Insight, type InvestigationEvent, type Report } from "@/lib/investigation-events";

type Status = "idle" | "running" | "done" | "stopped" | "failed";

const GROUPS: { status: Insight["status"]; title: string }[] = [
  { status: "held_up", title: "Held up on data the agent never saw" },
  { status: "could_not_check", title: "Couldn’t be checked" },
  { status: "did_not_hold", title: "Didn’t hold up" },
];

const OUTCOMES: Record<string, string> = {
  yes: "Worth a final test",
  no: "No clear sign",
  cannot_tell: "Can’t tell",
};

function Results({ report }: Readonly<{ report: Report }>) {
  const held = report.insights.filter((i) => i.status === "held_up").length;
  return (
    <section aria-label="Insights" aria-live="polite" className="mt-10">
      <h2 className="text-3xl font-semibold tracking-tight sm:text-4xl">
        {held === 0 ? "Nothing held up" : `${held} ${held === 1 ? "pattern" : "patterns"} held up`}
      </h2>
      <p className="mt-3 max-w-[65ch] text-[var(--muted)]">
        The agent tested {report.ideas_tried} {report.ideas_tried === 1 ? "idea" : "ideas"} on {report.explored} and
        put {report.insights.length} forward. Code then tested those once on {report.held_back}.
      </p>
      {GROUPS.map(({ status, title }) => {
        const insights = report.insights.filter((i) => i.status === status);
        return insights.length ? (
          <div key={status} className="mt-8">
            <h3 className="text-[13px] font-medium text-[var(--muted)]">{title}</h3>
            <ul className="mt-2">
              {insights.map((insight) => (
                <li key={insight.idea} className="border-t border-[var(--border)] py-5">
                  <p className={`max-w-[50ch] font-semibold ${status === "held_up" ? "text-xl" : "text-base"}`}>
                    {insight.headline}
                  </p>
                  <p className="mt-1 max-w-[65ch] tabular-nums">{insight.detail}</p>
                  {insight.meaning ? (
                    <p className="mt-2 max-w-[65ch] text-[var(--muted)]">
                      The agent’s explanation, not checked: {insight.meaning}
                    </p>
                  ) : null}
                </li>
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
  const steps = events.filter((e) => e.kind === "step");
  const report = events.find((e) => e.kind === "report")?.report ?? null;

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

      {report ? <Results report={report} /> : null}

      {steps.length || running ? (
        <section aria-label="Ideas tested" className="mt-12">
          <h2 className="text-lg font-semibold">{report ? "Every idea it tested" : "Testing ideas"}</h2>
          <ol aria-live="polite" className="mt-3">
            {steps.map((step) => (
              <li key={step.seq} className="grid gap-x-6 border-t border-[var(--border)] py-4 sm:grid-cols-[10rem_1fr]">
                <span className="text-[13px] font-medium leading-6">
                  {step.ok ? (OUTCOMES[String(step.result.outcome)] ?? "Tested") : "Not a valid test"}
                </span>
                <div className="max-w-[65ch]">
                  {step.why ? <p>{step.why}</p> : null}
                  <p className={step.why ? "mt-1 text-[var(--muted)]" : ""}>{step.summary}</p>
                </div>
              </li>
            ))}
            {running ? (
              <li className="border-t border-[var(--border)] py-4 text-[var(--muted)]">
                <span className="motion-safe:animate-pulse">Thinking of what to test next</span>
              </li>
            ) : null}
          </ol>
        </section>
      ) : null}
    </div>
  );
}
