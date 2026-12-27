"use client";

import { useEffect, useRef, useState } from "react";

import { readEvents, type InvestigationEvent } from "./investigation-events";

export type RunStatus = "idle" | "running" | "done" | "stopped" | "failed";

/** Starts a live run, collects its events as they arrive, and ends it when the visitor stops it or leaves. */
export function useLiveRun(url: string, lastKind: InvestigationEvent["kind"]) {
  const [events, setEvents] = useState<InvestigationEvent[]>([]);
  const [status, setStatus] = useState<RunStatus>("idle");
  const [problem, setProblem] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  async function start() {
    const current = new AbortController();
    controller.current = current;
    setEvents([]);
    setProblem(null);
    setStatus("running");
    const fail = (message: string) => {
      setProblem(message);
      setStatus("failed");
    };
    try {
      const res = await fetch(url, { method: "POST", signal: current.signal });
      if (!res.ok || !res.body) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null;
        return fail(body?.detail ?? "The search could not start.");
      }
      let last: InvestigationEvent | undefined;
      for await (const event of readEvents(res.body)) {
        last = event;
        setEvents((all) => [...all, event]);
      }
      if (last?.kind === lastKind) setStatus("done");
      else fail("The search broke off before it finished.");
    } catch {
      if (current.signal.aborted) setStatus("stopped");
      else fail("The connection dropped before the search finished.");
    }
  }

  return { events, status, problem, start, stop: () => controller.current?.abort() };
}
