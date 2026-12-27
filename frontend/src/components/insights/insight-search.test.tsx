import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { InsightSearch } from "./insight-search";

const base = { investigator: "a1", round: 1, tool: null, why: null, arguments: {}, summary: null, result: {}, ok: true, finding: null, cost_usd: 0 };
const STEP = { ...base, seq: 2, kind: "step", tool: "test_link", why: "Oceans warm the air.", summary: "No clear sign of that.", result: { outcome: "no" } };
const insight = (idea: string, status: string) => ({ idea, status, headline: `Headline ${idea}.`, detail: `Detail ${idea}.`, meaning: "A guess." });
const REPORT = {
  ...base, seq: 3, kind: "report",
  report: { insights: [insight("i1", "held_up"), insight("i2", "did_not_hold")], ideas_tried: 7, explored: "1960 to 2003", held_back: "2004 to 2025" },
};

async function run(events: unknown[], status = 200) {
  const body = status === 200 ? events.map((e) => JSON.stringify(e) + "\n").join("") : JSON.stringify(events[0]);
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status })));
  render(<InsightSearch dataset="climate" />);
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Look for patterns" }));
    await new Promise((r) => setTimeout(r, 0));
  });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows what held up, what did not, and how many ideas it took", async () => {
  await run([STEP, REPORT]);
  expect(screen.getByRole("heading", { name: "1 pattern held up" })).toBeTruthy();
  expect(screen.getByText(/tested 7 ideas on 1960 to 2003/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Didn’t hold up" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Couldn’t be checked" })).toBeNull();
  expect(screen.getByText("No clear sign")).toBeTruthy();
});

it("says so when a search breaks off or cannot start", async () => {
  await run([STEP]);
  expect(screen.getByRole("alert").textContent).toMatch(/broke off/);
  cleanup();
  await run([{ detail: "Live questions are switched off on this server." }], 503);
  expect(screen.getByRole("alert").textContent).toMatch(/switched off/);
});
