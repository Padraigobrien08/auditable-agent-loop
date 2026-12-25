import type { Metadata } from "next";

import { Investigation } from "@/components/what-if/investigation";
import { WhatIfScreen } from "@/components/what-if/what-if-screen";
import { simulateWhatIf } from "@/lib/api/what-if";
import type { WhatIfRequest, WhatIfResult } from "@/lib/what-if";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "What if",
  description: "Change a price or a budget and see what past data suggests would have happened.",
};

const DATASET = "shop-sales";
const QUESTION = "What if we doubled our ad spend?";
/** Opens on a real question, so the first view shows an answer rather than a flat line. */
const OPENING: WhatIfRequest = { changes: { price: 0.1 }, assumptions: {} };

export default async function WhatIfPage() {
  let initial: WhatIfResult | null = null;
  try {
    initial = await simulateWhatIf(DATASET, OPENING);
  } catch (error) {
    console.error("what-if: first simulation failed", error);
  }
  if (!initial) {
    return (
      <div className="mx-auto max-w-2xl py-16">
        <h1 className="text-xl font-semibold">The simulator isn’t available right now</h1>
        <p className="mt-2 text-[var(--muted)]">It couldn’t reach its server. Try reloading the page.</p>
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-5xl py-4 sm:py-8">
      <Investigation dataset={DATASET} question={QUESTION} />
      <div className="mt-16 border-t border-[var(--border)] pt-10">
        <WhatIfScreen initial={initial} />
      </div>
    </div>
  );
}
