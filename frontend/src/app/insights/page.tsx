import type { Metadata } from "next";

import { InsightSearch } from "@/components/insights/insight-search";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Insights",
  description: "An agent looks for patterns in public climate records, and code checks each one.",
};

export default function InsightsPage() {
  return (
    <div className="mx-auto max-w-5xl py-4 text-[15px] leading-relaxed sm:py-8">
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">What’s in this data?</h1>
      <p className="mb-6 mt-4 max-w-[65ch] text-[var(--muted)]">
        Monthly NASA and NOAA records from 1960 to 2025: global temperature, CO2, El Niño, the Pacific pattern and how
        clear the air is. An agent thinks of ideas and code tests them. The last third of the data is kept back to
        catch the ones that only worked by luck.
      </p>
      <InsightSearch dataset="climate" />
    </div>
  );
}
