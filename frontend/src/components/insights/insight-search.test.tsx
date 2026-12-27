import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { InsightSearch } from "./insight-search";

const base = { investigator: "a1", round: 1, tool: null, why: null, arguments: {}, summary: null, result: {}, ok: true, finding: null, cost_usd: 0 };
const SCAN = { ...base, investigator: "code", seq: 1, kind: "step", tool: "scan", by: "code", summary: "325 tests left 2 patterns.", result: { patterns: { p1: "Rain, then river.", p2: "Ice cream and swimming." } } };
const STEP = { ...base, investigator: "p2", seq: 2, kind: "step", tool: "suspects", summary: "Suspects heat.", result: { verdicts: { heat: "common_cause" }, reasons: { heat: "Hot days bring both." } } };
const insight = (investigator: string, status: string, interest: string) => ({ investigator, status, interest, headline: `Headline ${investigator}.`, detail: `Detail ${investigator}.`, explanation: "A guess.", would_disprove: null });
const REPORT = {
  ...base, investigator: "code", seq: 3, kind: "report",
  report: { insights: [insight("p1", "held_up", "obvious"), insight("p2", "explained_away", "worth_knowing")], ideas_tried: 326, explored: "1960 to 2003", held_back: "2004 to 2025" },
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

it("shows what held up, what was explained away, and who investigated it", async () => {
  await run([SCAN, STEP, REPORT]);
  expect(screen.getByRole("heading", { name: "1 pattern held up" })).toBeTruthy();
  expect(screen.getByText(/326 tests on 1960 to 2003.*called 1 of them obvious/)).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Explained by something else" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Couldn’t be checked" })).toBeNull();
  // Only the second pattern has steps, and they sit under it.
  const steps = screen.getByText("How it was investigated").closest("li");
  expect(steps?.textContent).toMatch(/Headline p2.*Heat: could be behind both\. Hot days bring both\./);
});

it("shows each agent at work before there is a report, and says when a search breaks off", async () => {
  await run([SCAN, STEP]);
  expect(screen.getByRole("heading", { name: "2 agents, one for each pattern" })).toBeTruthy();
  expect(screen.getByText("Ice cream and swimming.").closest("li")?.textContent).toMatch(/Suspects heat/);
  expect(screen.getByRole("alert").textContent).toMatch(/broke off/);
});

it("says when it cannot start", async () => {
  await run([{ detail: "Live questions are switched off on this server." }], 503);
  expect(screen.getByRole("alert").textContent).toMatch(/switched off/);
});
