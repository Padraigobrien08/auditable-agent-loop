import type { Metadata } from "next";

import { Investigation } from "@/components/what-if/investigation";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "What if",
  description: "Ask what would change, and watch an agent work it out from past data.",
};

const EXAMPLES = [
  "What if we doubled our ad spend?",
  "What if we raised prices by 10%?",
  "What if we cut ad spend by a quarter?",
];

export default function WhatIfPage() {
  return (
    <div className="mx-auto max-w-5xl py-4 sm:py-8">
      <Investigation dataset="shop-sales" examples={EXAMPLES} />
    </div>
  );
}
