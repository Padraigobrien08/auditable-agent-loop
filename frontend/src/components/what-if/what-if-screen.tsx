"use client";

import { useEffect, useRef, useState } from "react";

import { WhatIfChart } from "@/components/what-if/what-if-chart";
import {
  describeStep,
  formatChange,
  formatDriver,
  formatValue,
  monthName,
  outsideDataNote,
  type WhatIfDriver,
  type WhatIfOutcome,
  type WhatIfRequest,
  type WhatIfResult,
} from "@/lib/what-if";

/** Long enough to skip most of a drag, short enough to feel immediate. */
const SETTLE_MS = 80;

const quietButton =
  "rounded-chip text-[13px] font-medium text-[var(--accent)] underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]";

function requestFrom(result: WhatIfResult): WhatIfRequest {
  return {
    changes: Object.fromEntries(result.drivers.map((d) => [d.name, d.change])),
    assumptions: {},
  };
}

function Slider({
  driver,
  change,
  onChange,
}: Readonly<{ driver: WhatIfDriver; change: number; onChange: (value: number) => void }>) {
  const id = `what-if-${driver.name}`;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-4">
        <label htmlFor={id} className="font-medium">
          {driver.label}
        </label>
        <output htmlFor={id} className="tabular-nums">
          <span className="text-lg font-semibold">{formatChange(change)}</span>{" "}
          <span className="text-[13px] text-[var(--muted)]">
            {formatDriver(driver.before)} → {formatDriver(driver.before * (1 + change))} average
          </span>
        </output>
      </div>
      <input
        id={id}
        type="range"
        className="mt-3 block h-6 w-full cursor-pointer accent-[var(--accent)]"
        min={Math.round(driver.min_change * 100)}
        max={Math.round(driver.max_change * 100)}
        step={1}
        value={Math.round(change * 100)}
        aria-valuetext={formatChange(change)}
        onChange={(e) => onChange(Number(e.target.value) / 100)}
      />
      <div className="flex justify-between text-[13px] tabular-nums text-[var(--muted)]">
        <span>{formatChange(driver.min_change)}</span>
        <span>{formatChange(driver.max_change)}</span>
      </div>
    </div>
  );
}

function Outcome({ outcome }: Readonly<{ outcome: WhatIfOutcome }>) {
  const show = (v: number) => formatValue(v, outcome.format);
  const hasRange = show(outcome.low) !== show(outcome.high);
  return (
    <div>
      <p className="text-[var(--muted)]">{outcome.label}, average week</p>
      <p className="mt-1 flex flex-wrap items-baseline gap-x-3 tabular-nums">
        <span className="text-3xl font-semibold">{show(outcome.after)}</span>
        <span className="font-medium">{formatChange(outcome.after / outcome.before - 1, 1)}</span>
      </p>
      <p className="mt-1 text-[13px] tabular-nums text-[var(--muted)]">
        {hasRange ? `Likely ${show(outcome.low)} to ${show(outcome.high)}. ` : ""}It was {show(outcome.before)}.
      </p>
    </div>
  );
}

function Basis({ tag, children }: Readonly<{ tag: string; children: React.ReactNode }>) {
  return (
    <li className="grid gap-1 border-t border-[var(--border)] py-4 sm:grid-cols-[9rem_1fr] sm:gap-6">
      <span className="text-[13px] font-medium text-[var(--muted)]">{tag}</span>
      <div>{children}</div>
    </li>
  );
}

function EffectRow({
  driver,
  assumption,
  onAssume,
}: Readonly<{
  driver: WhatIfDriver;
  assumption: number | undefined;
  onAssume: (value: number | undefined) => void;
}>) {
  const { effect } = driver;
  const [draft, setDraft] = useState<string | null>(null);
  const step = describeStep(driver.label, effect.reference_change);
  const estimate = formatChange(effect.estimated_value, 1);
  const parsed = draft === null || draft.trim() === "" ? NaN : Number(draft);
  const invalid = draft !== null && !(parsed >= -95 && parsed <= 500);

  function edit(text: string) {
    setDraft(text);
    const value = text.trim() === "" ? NaN : Number(text);
    if (value >= -95 && value <= 500) onAssume(value / 100);
  }

  return (
    <Basis tag={assumption === undefined ? "Estimated, not proven" : "Your assumption"}>
      {draft === null ? (
        <p className="flex flex-wrap items-baseline gap-x-3">
          <span>
            {step}: units sold change by <strong>{formatChange(effect.value, 1)}</strong>
          </span>
          <button
            type="button"
            className={quietButton}
            aria-label={`Change the effect of ${driver.label.toLowerCase()}`}
            onClick={() => setDraft(String(Number((effect.value * 100).toFixed(1))))}
          >
            Change
          </button>
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <label className="flex flex-wrap items-center gap-2">
            {step}: units sold change by
            <input
              type="number"
              step="any"
              autoFocus
              value={draft}
              aria-invalid={invalid}
              onChange={(e) => edit(e.target.value)}
              className="w-24 rounded-chip border border-[var(--border)] bg-[var(--surface)] px-2 py-1 tabular-nums focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--accent)]"
            />
            %
          </label>
          <button
            type="button"
            className={quietButton}
            onClick={() => {
              setDraft(null);
              onAssume(undefined);
            }}
          >
            Use the estimate
          </button>
        </div>
      )}
      <p className="mt-1 text-[13px] text-[var(--muted)]">
        {invalid
          ? "Enter a number from −95 to 500."
          : assumption === undefined && effect.low !== null && effect.high !== null
            ? `Likely ${formatChange(effect.low, 1)} to ${formatChange(effect.high, 1)}, from how sales moved in the past.`
            : `The data suggests ${estimate}.`}
      </p>
    </Basis>
  );
}

function SeasonRow({ result }: Readonly<{ result: WhatIfResult }>) {
  if (!result.season) return null;
  const month = monthName(result.season.peak_month);
  // The driver whose estimate would have been furthest out had the season been ignored.
  const gap = (d: WhatIfDriver) =>
    Math.abs((d.effect.ignoring_season_value ?? d.effect.estimated_value) - d.effect.estimated_value);
  const misled = [...result.drivers].sort((a, b) => gap(b) - gap(a))[0];
  return (
    <Basis tag="Accounted for">
      <p>
        {month} is the busiest month: unit sales run {Math.round(result.season.lift * 100)}% above the other months.
      </p>
      {misled && gap(misled) >= 0.05 ? (
        <p className="mt-1 text-[13px] text-[var(--muted)]">
          Ignoring the time of year, “{describeStep(misled.label, misled.effect.reference_change).toLowerCase()}” would
          look like {formatChange(misled.effect.ignoring_season_value!, 1)} instead of{" "}
          {formatChange(misled.effect.estimated_value, 1)}.
        </p>
      ) : null}
    </Basis>
  );
}

export function WhatIfScreen({ initial }: Readonly<{ initial: WhatIfResult }>) {
  const [result, setResult] = useState(initial);
  const [scenario, setScenario] = useState(() => requestFrom(initial));
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const first = useRef(true);

  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    // Aborting on the next change means an older, slower reply can never overwrite a newer one.
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/what-if/${encodeURIComponent(initial.dataset)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(scenario),
          signal: controller.signal,
        });
        if (!res.ok) throw new Error(`what-if ${res.status}`);
        setResult((await res.json()) as WhatIfResult);
        setFailed(false);
        setPending(false);
      } catch {
        if (controller.signal.aborted) return;
        setFailed(true);
        setPending(false);
      }
    }, SETTLE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [scenario, initial.dataset]);

  function update(next: WhatIfRequest) {
    setPending(true);
    setScenario(next);
  }

  function assume(name: string, value: number | undefined) {
    const assumptions = { ...scenario.assumptions };
    if (value === undefined) delete assumptions[name];
    else assumptions[name] = value;
    update({ ...scenario, assumptions });
  }

  const notes = result.drivers
    .map((d) => outsideDataNote(d, result.periods_replayed))
    .filter((note): note is string => note !== null);
  const changed = Object.values(scenario.changes).some((c) => c !== 0);

  return (
    <section aria-labelledby="try-it" className="text-[15px] leading-relaxed">
      <h2 id="try-it" className="text-2xl font-semibold tracking-tight">
        Try your own changes
      </h2>
      <p className="mt-1 max-w-[65ch] text-[var(--muted)]">
        Replays the last {result.periods_replayed} weeks with your changes, using what {result.rows} weeks of sales
        suggest. Demo data, made up for this example.
      </p>

      <div className="mt-8 grid gap-10 lg:grid-cols-[20rem_1fr] lg:gap-14">
        <section aria-label="Your changes" className="space-y-8">
          {result.drivers.map((d) => (
            <Slider
              key={d.name}
              driver={d}
              change={scenario.changes[d.name] ?? 0}
              onChange={(value) => update({ ...scenario, changes: { ...scenario.changes, [d.name]: value } })}
            />
          ))}
          <button
            type="button"
            className={`${quietButton} disabled:cursor-default disabled:text-[var(--muted)] disabled:no-underline`}
            disabled={!changed}
            onClick={() =>
              update({ ...scenario, changes: Object.fromEntries(result.drivers.map((d) => [d.name, 0])) })
            }
          >
            Undo changes
          </button>
        </section>

        <section aria-label="Result" aria-busy={pending} className={`transition-opacity ${pending ? "opacity-70" : ""}`}>
          <div className="grid gap-6 sm:grid-cols-2">
            {result.outcomes.map((o) => (
              <Outcome key={o.name} outcome={o} />
            ))}
          </div>
          {failed ? (
            <p role="alert" className="mt-4 text-[var(--status-danger-ink)]">
              That change couldn’t be calculated, so these are the previous numbers. Move a slider to try again.
            </p>
          ) : null}
          {notes.map((note) => (
            <p
              key={note}
              className="mt-4 rounded-control border border-[var(--status-warning-border)] bg-[var(--status-warning-bg)] px-4 py-3 text-[13px] text-[var(--status-warning-ink)]"
            >
              {note}
            </p>
          ))}
          <div className="mt-8">
            <WhatIfChart series={result.series} />
          </div>
        </section>
      </div>

      <section className="mt-12">
        <h3 className="text-lg font-semibold">What this is based on</h3>
        <ul className="mt-4 border-b border-[var(--border)]">
          <Basis tag="Exact">
            <p>{result.identity.label}</p>
            <p className="mt-1 text-[13px] text-[var(--muted)]">Checked on all {result.identity.rows_checked} weeks.</p>
          </Basis>
          {result.drivers.map((d) => (
            <EffectRow
              key={d.name}
              driver={d}
              assumption={scenario.assumptions[d.name]}
              onAssume={(value) => assume(d.name, value)}
            />
          ))}
          <SeasonRow result={result} />
        </ul>
        <p className="mt-4 max-w-[70ch] text-[13px] text-[var(--muted)]">
          “Likely” is an {Math.round(result.range_level * 100)}% range. It covers uncertainty within one model of the
          data, and doesn’t yet compare other explanations.
        </p>
      </section>
    </section>
  );
}
