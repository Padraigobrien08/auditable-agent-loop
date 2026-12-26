import { NextResponse } from "next/server";

import { getApiBaseUrl } from "@/lib/api/config";

const MESSAGES: Record<number, string> = {
  429: "Today’s limit for live questions is used up. Try again tomorrow.",
  503: "Live questions are switched off on this server.",
};

/** Passes the investigation through as it happens, one JSON event per line. */
export async function POST(req: Request, context: { params: Promise<{ dataset: string }> }) {
  const { dataset } = await context.params;
  try {
    const upstream = await fetch(`${getApiBaseUrl()}/v1/what-if/${encodeURIComponent(dataset)}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: await req.text(),
      cache: "no-store",
      // Ends the run, and its spending, when the visitor stops it or leaves.
      signal: req.signal,
    });
    if (!upstream.ok || !upstream.body) {
      const detail = MESSAGES[upstream.status] ?? "The investigation could not start.";
      return NextResponse.json({ detail }, { status: upstream.ok ? 502 : upstream.status });
    }
    return new Response(upstream.body, {
      headers: { "Content-Type": "application/x-ndjson", "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json({ detail: "The investigation could not start." }, { status: 502 });
  }
}
