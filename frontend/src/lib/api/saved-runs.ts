import "server-only";

import type { SavedRun, SavedRuns } from "@/lib/investigation-events";

import { apiGet } from "./client";
import { ApiError } from "./errors";

/** The latest finished runs on one column, or null when they cannot be read. The page still works without them. */
export async function listSavedRuns(dataset: string, target: string): Promise<SavedRuns | null> {
  try {
    return await apiGet<SavedRuns>(`/v1/insights/${encodeURIComponent(dataset)}/explain/${encodeURIComponent(target)}/runs`);
  } catch {
    return null;
  }
}

/** One saved run, "missing" when there is no such run, or "unavailable" when the server cannot say. */
export async function getSavedRun(id: string): Promise<SavedRun | "missing" | "unavailable"> {
  try {
    return await apiGet<SavedRun>(`/v1/insights/runs/${encodeURIComponent(id)}`);
  } catch (error) {
    // 422: the id in the address is not an id at all.
    return error instanceof ApiError && [404, 422].includes(error.status) ? "missing" : "unavailable";
  }
}
