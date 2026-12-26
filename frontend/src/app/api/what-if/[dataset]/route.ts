import { NextResponse } from "next/server";

import { ApiError } from "@/lib/api/errors";
import { simulateWhatIf } from "@/lib/api/what-if";

/** Proxies slider moves to FastAPI, which the browser never calls directly. */
export async function POST(req: Request, context: { params: Promise<{ dataset: string }> }) {
  const { dataset } = await context.params;
  let body;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ detail: "Invalid JSON" }, { status: 400 });
  }
  try {
    return NextResponse.json(await simulateWhatIf(dataset, body));
  } catch (e) {
    const status = e instanceof ApiError ? e.status : 502;
    return NextResponse.json({ detail: "The simulation could not run" }, { status });
  }
}
