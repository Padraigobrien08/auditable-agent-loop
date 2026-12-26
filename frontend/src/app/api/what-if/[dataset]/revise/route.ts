import { NextResponse } from "next/server";

import { getApiBaseUrl } from "@/lib/api/config";

/** Answers again after the visitor corrects what the answer assumed. No model is involved. */
export async function POST(req: Request, context: { params: Promise<{ dataset: string }> }) {
  const { dataset } = await context.params;
  try {
    const upstream = await fetch(`${getApiBaseUrl()}/v1/what-if/${encodeURIComponent(dataset)}/revise`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: await req.text(),
      cache: "no-store",
      signal: req.signal,
    });
    if (!upstream.ok) {
      return NextResponse.json({ detail: "The answer could not be updated." }, { status: upstream.status });
    }
    return NextResponse.json(await upstream.json());
  } catch {
    return NextResponse.json({ detail: "The answer could not be updated." }, { status: 502 });
  }
}
