import type { Metadata } from "next";
import Link from "next/link";

import { ColumnExplainer, SavedRunView } from "@/components/explain/column-explainer";
import { staticShowcase } from "@/lib/api/demos";
import { getSavedRun, listSavedRuns } from "@/lib/api/saved-runs";
import { EXAMPLE_NOTE, EXAMPLE_RUN } from "@/lib/explain-example";
import { savedOn } from "@/lib/saved-on";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Explain",
  description: "A team of agents investigates one column. Code checks everything they find.",
};

const EXAMPLES = {
  bikes: {
    name: "Bike rides",
    target: "rides",
    title: "What goes with bike rides?",
    data: "Every hour of 2011 and 2012 in Washington DC’s bike scheme. Code starts with a simple regression on the weather, working days and how long the scheme has run.",
    credit: { text: "Data: Fanaee-T and Gama, UCI, CC BY 4.0, adapted.", href: "https://doi.org/10.24432/C5W894" },
  },
  climate: {
    name: "Global temperature",
    target: "temperature",
    title: "What goes with global temperature?",
    data: "Monthly NASA and NOAA records from 1960 to 2025. Code starts with a simple regression on CO2, El Niño, the Pacific pattern and how clear the air is.",
    credit: null,
  },
} as const;

type Example = keyof typeof EXAMPLES;

export default async function ExplainPage({ searchParams }: Readonly<{ searchParams: Promise<{ data?: string | string[]; run?: string | string[] }> }>) {
  const { data, run: runId } = await searchParams;
  const noServer = staticShowcase();
  const opened =
    typeof runId !== "string" ? null : runId === EXAMPLE_RUN.id ? EXAMPLE_RUN : noServer ? "missing" : await getSavedRun(runId);
  const asked = opened !== null && typeof opened === "object" ? opened : null;
  const chosen: Example = (asked?.dataset ?? data) === "climate" ? "climate" : "bikes";
  const example = EXAMPLES[chosen];
  const saved = noServer ? null : await listSavedRuns(chosen, example.target);
  const off = noServer || saved?.live === false;
  // Where no new run can be started, the example is the page.
  const run = asked ?? (off && opened === null && chosen === EXAMPLE_RUN.dataset ? EXAMPLE_RUN : null);
  const examples = chosen === EXAMPLE_RUN.dataset ? [EXAMPLE_RUN] : [];
  const others = [...(saved?.runs ?? []), ...examples].filter((r) => r.id !== run?.id);
  const home = chosen === "bikes" ? "/explain" : `/explain?data=${chosen}`;
  return (
    <div className="mx-auto max-w-5xl py-4 text-[15px] leading-relaxed sm:py-8">
      <nav aria-label="Examples" className="mb-6 flex gap-5">
        {(Object.keys(EXAMPLES) as Example[]).map((key) => (
          <Link
            key={key}
            href={key === "bikes" ? "/explain" : `/explain?data=${key}`}
            aria-current={key === chosen ? "page" : undefined}
            className="py-1 text-[var(--muted)] hover:underline aria-[current]:font-medium aria-[current]:text-[var(--foreground)] aria-[current]:underline aria-[current]:underline-offset-8"
          >
            {EXAMPLES[key].name}
          </Link>
        ))}
      </nav>
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{example.title}</h1>
      <p className="mb-6 mt-4 max-w-[65ch] text-[var(--muted)]">
        {example.data} Then a lead agent splits the question between investigators, who work at the same time and make new columns
        from what they know. Code keeps only what clearly predicts better, and gets stricter with every try. The last third of the data is kept back for a final test.
        {example.credit ? (
          <>
            {" "}
            <a href={example.credit.href} className="underline underline-offset-4">
              {example.credit.text}
            </a>
          </>
        ) : null}
      </p>
      {typeof opened === "string" ? (
        <p role="alert" className="mb-6 text-[var(--status-danger-ink)]">
          {opened === "missing" ? "There is no saved run at this address." : "Saved runs can’t be read right now. Try again in a moment."}
        </p>
      ) : null}
      {run ? (
        <SavedRunView key={run.id} run={run} note={run.id === EXAMPLE_RUN.id ? EXAMPLE_NOTE : undefined} />
      ) : off ? (
        <p className="max-w-[65ch] text-[var(--muted)]">
          New runs are switched off on this server.{others.length ? " You can open a saved one below." : ""}
        </p>
      ) : (
        <ColumnExplainer key={chosen} dataset={chosen} target={example.target} />
      )}
      {run || others.length ? (
        <section aria-label="Saved runs" className="mt-12">
          {others.length ? (
            <>
              <h2 className="text-lg font-semibold">{run ? "Other saved runs" : "Saved runs"}</h2>
              <ul className="mt-2 max-w-[65ch] divide-y divide-[var(--border)]">
                {others.map((other) => (
                  <li key={other.id} className="py-3">
                    <Link href={`/explain?run=${other.id}`} className="underline underline-offset-4">
                      {other.headline ?? "A run with no answer"}
                    </Link>
                    <p className="text-[13px] text-[var(--muted)]">{other.id === EXAMPLE_RUN.id ? "An example to replay, " : ""}{savedOn(other.created_at)}</p>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
          {run && saved?.live ? (
            <Link href={home} className="mt-4 inline-block underline underline-offset-4">
              Start a new run
            </Link>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
