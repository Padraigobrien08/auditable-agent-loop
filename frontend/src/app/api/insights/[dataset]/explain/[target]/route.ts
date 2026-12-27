import { proxyLiveRun } from "@/lib/api/live-stream";

export async function POST(req: Request, context: { params: Promise<{ dataset: string; target: string }> }) {
  const { dataset, target } = await context.params;
  return proxyLiveRun(req, `/v1/insights/${encodeURIComponent(dataset)}/explain/${encodeURIComponent(target)}?mode=team`);
}
