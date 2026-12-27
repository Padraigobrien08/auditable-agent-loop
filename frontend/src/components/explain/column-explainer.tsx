"use client";

import { columnLabel, type Claim, type Explanation, type InvestigationEvent, type OddPeriod } from "@/lib/investigation-events";
import { useLiveRun } from "@/lib/use-live-run";

const GROUPS: { status: Claim["status"]; title: string }[] = [
  { status: "held_up", title: "Held up on a later period the agent never saw" },
  { status: "could_not_check", title: "Couldn’t be checked" },
  { status: "did_not_hold", title: "Didn’t hold up" },
  { status: "no_clear_sign", title: "No clear sign it matters" },
];

const SURE: Record<OddPeriod["sure"], string> = {
  know: "The agent says it remembers this, not checked:",
  guess: "The agent’s guess, not checked:",
  no_idea: "The agent had no idea what happened.",
};

const DIRECTIONS: Record<string, string> = {
  cause: "could affect it",
  result: "a result of it, so left out",
  neither: "no known link",
  cannot_tell: "can’t tell",
};

function title(step: InvestigationEvent): string {
  if (step.tool === "leave_out") return "Is any column a result, not a cause?";
  if (step.tool === "regression") return "Started with a simple regression";
  if (step.tool === "look") return "Looked again at what it misses";
  if (step.tool === "conclude") return "Summed up";
  if (step.tool === "search") return "Tried every simple change";
  if (step.tool === "look_at") return "Took a closer look";
  if (step.tool === "stop") return "Decided to stop";
  if (step.tool === "explain_results") return "What do the results mean?";
  if (step.tool === "name_events") return "What happened in the periods it got most wrong?";
  if (step.tool === "make_column" && !step.ok) return "Tried to make a new column";
  const change = step.result.change as string | undefined;
  return change ? `Tried: ${change}` : "Tried an experiment";
}

function Lines({ heading, lines }: Readonly<{ heading: string; lines: string[] }>) {
  return lines.length ? (
    <div className="mt-2">
      {heading ? <p className="text-[var(--muted)]">{heading}</p> : null}
      <ul>
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  ) : null;
}

function Step({ step }: Readonly<{ step: InvestigationEvent }>) {
  const directions = Object.entries((step.result.directions ?? {}) as Record<string, string>);
  const reasons = (step.result.reasons ?? {}) as Record<string, string>;
  const shows = step.tool === "regression" || step.tool === "look";
  return (
    <li className="max-w-[65ch] py-4">
      <p className="font-semibold">
        {title(step)}{" "}
        <span className="text-[13px] font-normal text-[var(--muted)]">{step.by === "code" ? "Code" : "Agent"}</span>
      </p>
      {step.why ? <p className="mt-1">{step.why}</p> : null}
      {directions.map(([column, direction]) => (
        <p key={column} className="mt-1">
          {columnLabel(column)}: {DIRECTIONS[direction] ?? direction}. {reasons[column]}
        </p>
      ))}
      <p className="mt-1 tabular-nums">
        {step.ok ? "" : "Not used: "}
        {step.summary}
      </p>
      {step.tool === "look_at" && step.ok ? (
        <details className="mt-2 text-[13px]">
          <summary className="cursor-pointer underline underline-offset-4">What it saw</summary>
          <Lines heading="" lines={(step.result.rows ?? []) as string[]} />
        </details>
      ) : null}
      {shows ? (
        <details className="mt-2 text-[13px]">
          <summary className="cursor-pointer underline underline-offset-4">What it says and where it misses</summary>
          <Lines heading="It says" lines={(step.result.says ?? []) as string[]} />
          <Lines heading="Biggest misses" lines={(step.result.worst_periods ?? []) as string[]} />
        </details>
      ) : null}
    </li>
  );
}

function Answer({ answer }: Readonly<{ answer: Explanation }>) {
  return (
    <section aria-label="Answer" className="mt-10">
      <h2 className="max-w-[24ch] text-3xl font-semibold tracking-tight sm:text-4xl">{answer.headline}</h2>
      <p className="mt-3 max-w-[65ch] tabular-nums">{answer.detail}</p>
      <p className="mt-2 max-w-[65ch] text-[var(--muted)]">
        {answer.experiments === 0
          ? "No experiments were run on the simple regression."
          : `${answer.experiments} ${answer.experiments === 1 ? "experiment" : "experiments"}, ${answer.kept} kept.`}{" "}
        This shows what goes together, not what causes what.
        {answer.left_out.length ? ` Left out as results: ${answer.left_out.join(", ")}.` : ""}
      </p>
      {GROUPS.map(({ status, title: heading }) => {
        const claims = answer.claims.filter((c) => c.status === status);
        return claims.length ? (
          <div key={status} className="mt-8">
            <h3 className="text-[13px] font-medium text-[var(--muted)]">{heading}</h3>
            <ul className="mt-2">
              {claims.map((claim) => (
                <li key={claim.headline} className="border-t border-[var(--border)] py-4">
                  <p className={`max-w-[50ch] font-semibold ${status === "held_up" ? "text-xl" : ""}`}>{claim.headline}</p>
                  <p className="mt-1 max-w-[65ch] tabular-nums">{claim.detail}</p>
                  {claim.meaning ? (
                    <p className="mt-2 max-w-[65ch]">
                      <span className="text-[var(--muted)]">What the agent thinks it means:</span> {claim.meaning}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null;
      })}
      {answer.odd_periods.length ? (
        <div className="mt-8">
          <h3 className="text-[13px] font-medium text-[var(--muted)]">What it got most wrong</h3>
          <ul className="mt-2">
            {answer.odd_periods.map((period) => (
              <li key={period.when} className="border-t border-[var(--border)] py-4">
                <p className="font-semibold">{period.when}</p>
                <p className="mt-1 max-w-[65ch] tabular-nums">
                  {period.miss}. {period.seen}
                </p>
                <p className="mt-1 max-w-[65ch]">
                  <span className="text-[var(--muted)]">{SURE[period.event ? period.sure : "no_idea"]}</span> {period.event}
                </p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {answer.explanation ? (
        <p className="mt-6 max-w-[65ch]">
          <span className="text-[var(--muted)]">The agent’s explanation, not proven:</span> {answer.explanation}
        </p>
      ) : null}
      {answer.would_disprove ? (
        <p className="mt-2 max-w-[65ch]">
          <span className="text-[var(--muted)]">What would prove that wrong:</span> {answer.would_disprove}
        </p>
      ) : null}
    </section>
  );
}

export function ColumnExplainer({ dataset, target }: Readonly<{ dataset: string; target: string }>) {
  const url = `/api/insights/${encodeURIComponent(dataset)}/explain/${encodeURIComponent(target)}`;
  const { events, status, problem, start, stop } = useLiveRun(url, "explanation");
  const running = status === "running";
  const steps = events.filter((e) => e.kind === "step");
  const answer = events.find((e) => e.kind === "explanation")?.explanation ?? null;

  return (
    <div>
      <button
        type="button"
        onClick={running ? stop : start}
        className="rounded-control bg-[var(--chat-primary)] px-5 py-2.5 font-medium text-[var(--chat-primary-ink)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
      >
        {running ? "Stop" : status === "idle" ? "Find out" : "Run again"}
      </button>
      {problem ? (
        <p role="alert" className="mt-6 text-[var(--status-danger-ink)]">
          {problem}
        </p>
      ) : null}
      {status === "stopped" ? <p className="mt-6 text-[var(--muted)]">You stopped it before it finished.</p> : null}
      {answer ? <Answer answer={answer} /> : null}
      {steps.length || running ? (
        <section aria-label="Experiments" className="mt-10">
          <h2 className="text-lg font-semibold">{answer ? "How it got there" : "Working on it"}</h2>
          <ol aria-live="polite" className="mt-2 divide-y divide-[var(--border)]">
            {steps.map((step) => (
              <Step key={step.seq} step={step} />
            ))}
          </ol>
        </section>
      ) : null}
    </div>
  );
}
