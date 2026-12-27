import { proxyLiveRun } from "@/lib/api/live-stream";

export async function POST(req: Request, context: { params: Promise<{ dataset: string }> }) {
  const { dataset } = await context.params;
  return proxyLiveRun(req, `/v1/what-if/${encodeURIComponent(dataset)}/ask`);
}
