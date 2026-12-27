import "server-only";

import { NextResponse } from "next/server";

import { getApiBaseUrl } from "./config";

const MESSAGES: Record<number, string> = {
  429: "Today’s limit for live questions is used up. Try again tomorrow.",
  503: "Live questions are switched off on this server.",
};

/** Passes a live run through as it happens, one JSON event per line. */
export async function proxyLiveRun(req: Request, path: string): Promise<Response> {
  try {
    const upstream = await fetch(`${getApiBaseUrl()}${path}`, {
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
    const runId = upstream.headers.get("X-Run-Id");
    return new Response(upstream.body, {
      headers: {
        "Content-Type": "application/x-ndjson",
        "Cache-Control": "no-store",
        ...(runId ? { "X-Run-Id": runId } : {}),
      },
    });
  } catch {
    return NextResponse.json({ detail: "The investigation could not start." }, { status: 502 });
  }
}
