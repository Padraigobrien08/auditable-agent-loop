import "server-only";

import type { WhatIfRequest, WhatIfResult } from "@/lib/what-if";

import { apiPost } from "./client";

export function simulateWhatIf(dataset: string, body: WhatIfRequest): Promise<WhatIfResult> {
  return apiPost<WhatIfResult>(`/v1/what-if/${encodeURIComponent(dataset)}/simulate`, body);
}
