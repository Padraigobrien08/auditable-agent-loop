import type { Metadata } from "next";

import { InsightSearch } from "@/components/insights/insight-search";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Insights",
  description: "Code finds patterns in public climate records, and an agent investigates each one.",
};

export default function InsightsPage() {
  return (
    <div className="mx-auto max-w-5xl py-4 text-[15px] leading-relaxed sm:py-8">
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">What’s in this data?</h1>
      <p className="mb-6 mt-4 max-w-[65ch] text-[var(--muted)]">
        Monthly NASA and NOAA records from 1960 to 2025: global temperature, CO2, El Niño, the Pacific pattern and how
        clear the air is. Code tests every simple pattern. Then an agent investigates each one it finds: what else could
        be behind it, and what would explain it. The last third of the data is kept back for a final test.
      </p>
      <InsightSearch dataset="climate" />
    </div>
  );
}
