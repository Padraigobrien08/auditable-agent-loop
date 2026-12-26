"use client";

import { columnLabel, type Assumption, type Verdict } from "@/lib/investigation-events";

const HEADINGS: Record<Verdict, (cause: string, column: string) => string> = {
  caused_by_change: (cause, column) => `${cause} brings about ${column}`,
  separate_cause: (_, column) => `${columnLabel(column)} would have happened anyway`,
  cannot_tell: (cause, column) => `We can’t tell whether ${cause.toLowerCase()} brings about ${column}`,
};

/** Judgements the data can’t settle. The visitor knows their business, so they have the last word. */
export function Assumptions({
  assumptions,
  cause,
  corrected,
  busy,
  onCorrect,
}: Readonly<{
  assumptions: Assumption[];
  cause: string;
  corrected: ReadonlySet<string>;
  busy: boolean;
  onCorrect: (column: string, verdict: Verdict) => void;
}>) {
  if (!assumptions.length) return null;
  return (
    <section aria-label="What this assumes" className="mt-8 max-w-[70ch]">
      <h3 className="text-lg font-semibold">What this assumes</h3>
      <p className="mt-1 text-[var(--muted)]">
        The numbers can’t settle {assumptions.length > 1 ? "these" : "this"}. If you know better, change it and the
        answer updates.
      </p>
      {assumptions.map((a) => {
        const name = columnLabel(a.column).toLowerCase();
        const options: { verdict: Verdict; label: string }[] = [
          { verdict: "caused_by_change", label: `${cause} brings it about` },
          { verdict: "separate_cause", label: "It would happen anyway" },
        ];
        return (
          <fieldset key={a.column} disabled={busy} className="mt-4 border-t border-[var(--border)] pt-4">
            <legend className="sr-only">{columnLabel(a.column)}</legend>
            <p className="font-medium">{HEADINGS[a.verdict](cause, name)}</p>
            <p className="mt-1 text-[13px] text-[var(--muted)]">
              {corrected.has(a.column) ? "You said so." : a.reason ? `The agent’s reason: ${a.reason}` : null}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {options.map((o) => (
                <label
                  key={o.verdict}
                  className="cursor-pointer rounded-control border border-[var(--border)] px-3 py-1.5 text-[13px] has-[:checked]:border-[var(--accent)] has-[:checked]:text-[var(--accent)] has-[:disabled]:opacity-60 has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[var(--accent)]"
                >
                  <input
                    type="radio"
                    name={`assume-${a.column}`}
                    className="sr-only"
                    checked={a.verdict === o.verdict}
                    onChange={() => onCorrect(a.column, o.verdict)}
                  />
                  {o.label}
                </label>
              ))}
            </div>
            <p className="mt-2 text-[13px]">
              <span className="text-[var(--muted)]">Otherwise:</span> {a.if_switched}
            </p>
          </fieldset>
        );
      })}
    </section>
  );
}
