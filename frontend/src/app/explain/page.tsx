import type { Metadata } from "next";
import Link from "next/link";

import { ColumnExplainer } from "@/components/explain/column-explainer";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Explain",
  description: "An agent investigates one column its own way. Code checks everything it finds.",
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

export default async function ExplainPage({ searchParams }: Readonly<{ searchParams: Promise<{ data?: string | string[] }> }>) {
  const { data } = await searchParams;
  const chosen: Example = data === "climate" ? "climate" : "bikes";
  const example = EXAMPLES[chosen];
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
        {example.data} Then an agent decides what to look into: it can study a day or year closely, make new columns from what it
        knows, or let code search. Code keeps only what clearly predicts better, and gets stricter with every try. The last third of the data is kept back for a final test.
        {example.credit ? (
          <>
            {" "}
            <a href={example.credit.href} className="underline underline-offset-4">
              {example.credit.text}
            </a>
          </>
        ) : null}
      </p>
      <ColumnExplainer key={chosen} dataset={chosen} target={example.target} />
    </div>
  );
}
