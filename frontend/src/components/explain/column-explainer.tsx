"use client";

import {
  columnLabel,
  groupByTeam,
  type Claim,
  type Explanation,
  type InvestigationEvent,
  type Lane,
  type OddPeriod,
  type SavedRun,
} from "@/lib/investigation-events";
import { savedOn } from "@/lib/saved-on";
import { useLiveRun } from "@/lib/use-live-run";
import { useReplay } from "@/lib/use-replay";

const GROUPS: { status: Claim["status"]; title: string }[] = [
  { status: "held_up", title: "Held up on a later period the agent never saw" },
  { status: "could_not_check", title: "Couldn’t be checked" },
  { status: "did_not_hold", title: "Didn’t hold up" },
  { status: "no_clear_sign", title: "No clear sign it matters" },
];

const SURE: Record<OddPeriod["sure"], string> = {
  recorded: "What the agent makes of the record. It may not be the reason:",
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
  if (step.tool === "look_up") return "Looked up the records for a day";
  if (step.tool === "stop") return "Decided to stop";
  if (step.tool === "assign") return "Split up the work";
  if (step.tool === "worst_misses") return "Looked for the worst misses";
  if (step.tool === "report") return step.result.gone ? "Ended early" : "Reported back";
  if (step.tool === "combine") return "Tested the findings again, together";
  if (step.tool === "enough") return "Decided that was enough";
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

/** Who did a step. In a team the agent outside the lanes is the lead. */
function doer(step: InvestigationEvent): string {
  if (step.by === "code") return "Code";
  return step.investigator === "lead" ? "Lead" : "Agent";
}

function laneStatus(steps: InvestigationEvent[], running: boolean): string {
  const report = steps.findLast((s) => s.tool === "report" && (s.ok || s.result.gone === true));
  if (report) return report.ok ? "Finished" : "Didn’t finish";
  return running ? "Working" : "Stopped";
}

function Lanes({ lanes, running }: Readonly<{ lanes: Lane[]; running: boolean }>) {
  return (
    <li className="py-4">
      <div className={`grid gap-x-8 gap-y-8 ${lanes.length > 1 ? "md:grid-cols-2" : ""} ${lanes.length > 2 ? "lg:grid-cols-3" : ""}`}>
        {lanes.map((lane) => {
          // What the regression says after each change is the same detail in every lane, so it is left out.
          const shown = lane.steps.filter((s) => s.tool !== "look");
          return (
            <section key={lane.question} aria-label={lane.question} className="min-w-0 border-t-2 border-[var(--foreground)] pt-3">
              <h3 className="font-semibold">{lane.question}</h3>
              <p className="text-[13px] text-[var(--muted)]">{laneStatus(lane.steps, running)}</p>
              <ol className="mt-1 divide-y divide-[var(--border)] text-[14px]">
                {shown.map((step) => (
                  <Step key={step.seq} step={step} inLane />
                ))}
              </ol>
            </section>
          );
        })}
      </div>
    </li>
  );
}

function Step({ step, inLane = false }: Readonly<{ step: InvestigationEvent; inLane?: boolean }>) {
  const directions = Object.entries((step.result.directions ?? {}) as Record<string, string>);
  const reasons = (step.result.reasons ?? {}) as Record<string, string>;
  const rows = (step.result.rows ?? []) as string[];
  const shows = step.tool === "regression" || step.tool === "look";
  return (
    <li className={inLane ? "py-3 [overflow-wrap:anywhere]" : "max-w-[65ch] py-4"}>
      <p className="font-semibold">
        {title(step)}{" "}
        {inLane ? null : <span className="text-[13px] font-normal text-[var(--muted)]">{doer(step)}</span>}
      </p>
      {step.why ? <p className="mt-1">{step.why}</p> : null}
      {directions.map(([column, direction]) => (
        <p key={column} className="mt-1">
          {columnLabel(column)}: {DIRECTIONS[direction] ?? direction}. {reasons[column]}
        </p>
      ))}
      <p className="mt-1 tabular-nums">
        {step.ok || step.result.gone ? "" : "Not used: "}
        {step.tool === "report" && step.ok ? ((step.result.answer as string | undefined) ?? step.summary) : step.summary}
      </p>
      {step.tool === "report" && step.result.unexplained ? (
        <p className="mt-1">
          <span className="text-[var(--muted)]">Still unexplained:</span> {step.result.unexplained as string}
        </p>
      ) : null}
      {step.tool === "combine" ? (
        <>
          <Lines heading="Kept" lines={(step.result.changes ?? []) as string[]} />
          <Lines heading="Dropped" lines={(step.result.dropped ?? []) as string[]} />
        </>
      ) : null}
      {rows.length && step.ok ? (
        <details className="mt-2 text-[13px]">
          <summary className="cursor-pointer underline underline-offset-4">{step.tool === "look_up" ? `What ${step.result.source as string} recorded` : "What it saw"}</summary>
          <Lines heading="" lines={rows} />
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
      {answer.gaps.length ? (
        <div className="mt-4 max-w-[65ch] rounded-control border border-[var(--border)] px-4 py-3">
          <p className="font-medium">Some of the work is missing</p>
          <ul className="mt-1">
            {answer.gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </div>
      ) : null}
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
                {period.record ? (
                  <p className="mt-1 max-w-[65ch] tabular-nums">
                    <span className="text-[var(--muted)]">{period.source} recorded:</span> {period.record}
                  </p>
                ) : null}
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

const BUTTON =
  "rounded-control bg-[var(--chat-primary)] px-5 py-2.5 font-medium text-[var(--chat-primary-ink)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]";

/** The answer, once there is one, and every step that led to it. */
function Run({ events, running }: Readonly<{ events: InvestigationEvent[]; running: boolean }>) {
  const items = groupByTeam(events);
  // Once the team starts, what came before it is folded away.
  const teamAt = Math.max(0, items.findIndex(Array.isArray) - 1);
  const groundwork = items.slice(0, teamAt) as InvestigationEvent[];
  const answer = events.find((e) => e.kind === "explanation")?.explanation ?? null;
  return (
    <>
      {answer ? <Answer answer={answer} /> : null}
      {items.length || running ? (
        <section aria-label="Experiments" className="mt-10">
          <h2 className="text-lg font-semibold">{answer || !running ? "How it got there" : "Working on it"}</h2>
          <ol aria-live="polite" className="mt-2 divide-y divide-[var(--border)]">
            {groundwork.length ? (
              <li className="py-4">
                <details>
                  <summary className="cursor-pointer font-semibold">Before the team started ({groundwork.length} {groundwork.length === 1 ? "step" : "steps"})</summary>
                  <ol className="mt-2 divide-y divide-[var(--border)]">
                    {groundwork.map((step) => (
                      <Step key={step.seq} step={step} />
                    ))}
                  </ol>
                </details>
              </li>
            ) : null}
            {items.slice(teamAt).map((item, index) =>
              Array.isArray(item) ? (
                <Lanes key={`lanes-${index}`} lanes={item} running={running} />
              ) : (
                <Step key={item.seq} step={item} />
              ),
            )}
          </ol>
        </section>
      ) : null}
    </>
  );
}

export function ColumnExplainer({ dataset, target }: Readonly<{ dataset: string; target: string }>) {
  const url = `/api/insights/${encodeURIComponent(dataset)}/explain/${encodeURIComponent(target)}`;
  // With the run's id in the address, reloading the page opens what was saved of it.
  const { events, status, problem, start, stop } = useLiveRun(url, "explanation", (id) =>
    window.history.replaceState(null, "", `/explain?run=${encodeURIComponent(id)}`),
  );
  const running = status === "running";

  return (
    <div>
      <button type="button" onClick={running ? stop : start} className={BUTTON}>
        {running ? "Stop" : status === "idle" ? "Find out" : "Run again"}
      </button>
      {problem ? (
        <p role="alert" className="mt-6 text-[var(--status-danger-ink)]">
          {problem}
        </p>
      ) : null}
      {status === "stopped" ? <p className="mt-6 text-[var(--muted)]">You stopped it before it finished.</p> : null}
      <Run events={events} running={running} />
    </div>
  );
}

const UNFINISHED: Record<Exclude<SavedRun["status"], "finished">, string> = {
  running: "This run may still be going. Reload the page to see more of it.",
  stopped: "This run was stopped before it finished. These are the steps it took.",
  failed: "This run broke off before it finished. These are the steps it took.",
  interrupted: "This run was cut off, most likely by a server restart. These are the steps it took.",
};

/** A run that is over. Nothing here calls a model. */
export function SavedRunView({ run, note }: Readonly<{ run: SavedRun; note?: string }>) {
  const { items, playing, play, skip } = useReplay(run.events);
  return (
    <div>
      <p className="mb-4 max-w-[65ch] text-[var(--muted)]">
        {run.status === "finished"
          ? `${note ?? `A saved run from ${savedOn(run.created_at)}.`} It cost $${run.cost_usd.toFixed(2)}.`
          : UNFINISHED[run.status]}
      </p>
      {run.events.length ? (
        <button type="button" onClick={playing ? skip : play} className={BUTTON}>
          {playing ? "Skip to the end" : note ? "Watch it run" : "Watch it again"}
        </button>
      ) : null}
      <Run events={items} running={playing} />
    </div>
  );
}
