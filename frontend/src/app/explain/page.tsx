import type { Metadata } from "next";

import { ColumnExplainer } from "@/components/explain/column-explainer";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Explain",
  description: "An agent starts from a simple regression and goes deeper, one experiment at a time.",
};

export default function ExplainPage() {
  return (
    <div className="mx-auto max-w-5xl py-4 text-[15px] leading-relaxed sm:py-8">
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">What goes with global temperature?</h1>
      <p className="mb-6 mt-4 max-w-[65ch] text-[var(--muted)]">
        Monthly NASA and NOAA records from 1960 to 2025. Code starts with a simple regression on CO2, El Niño, the Pacific
        pattern and how clear the air is. Then an agent picks up to four experiments, one at a time, and code keeps only
        those that clearly predict better. The last third of the data is kept back for a final test.
      </p>
      <ColumnExplainer dataset="climate" target="temperature" />
    </div>
  );
}
