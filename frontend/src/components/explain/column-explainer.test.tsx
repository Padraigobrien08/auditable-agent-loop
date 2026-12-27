import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { ColumnExplainer } from "./column-explainer";

const base = { investigator: "a1", round: 1, why: null, arguments: {}, summary: null, result: {}, ok: true, finding: null, cost_usd: 0 };
const JUDGED = { ...base, seq: 1, kind: "step", by: "agent", tool: "leave_out", summary: "Leaves out queues.", result: { directions: { heat: "cause", queues: "result" }, reasons: { queues: "People queue to buy." } } };
const REGRESSION = { ...base, seq: 2, kind: "step", by: "code", tool: "regression", summary: "Typical miss 0.8.", result: { says: ["When heat is high, sales tends to be higher."], worst_periods: ["1976: 0.2 lower than the regression says"] } };
const TRIED = { ...base, seq: 3, kind: "step", by: "agent", tool: "delay", why: "Rain takes time.", summary: "Kept: clearly better.", result: { kept: true, change: "rain counts 2 months later" } };
const REFUSED = { ...base, seq: 4, kind: "step", by: "agent", tool: "curve", ok: false, summary: "You already tried that." };
const claim = (status: string, headline: string, meaning: string | null = null) => ({ status, about: "column", headline, detail: `Detail of ${headline}`, meaning });
const odd = (when: string, event: string | null, sure: string) => ({ when, miss: "0.2 lower than the regression says", seen: "In rain.", event, sure });
const ANSWER = {
  ...base, seq: 5, kind: "explanation", by: "code", tool: null,
  explanation: { target: "sales", headline: "1 column clearly goes with sales.", detail: "Typical miss 0.5.", odd_periods: [odd("1976", "A drought.", "know"), odd("1981", "A strike.", "guess"), odd("1990", null, "know")], claims: [claim("held_up", "Heat.", "People buy more in summer."), claim("no_clear_sign", "Chess.")], left_out: ["queues"], experiments: 1, kept: 1, explored: "1960 to 1999", held_back: "2000 to 2019", explanation: "A guess.", would_disprove: null },
};

async function run(events: unknown[], status = 200) {
  const body = status === 200 ? events.map((e) => JSON.stringify(e) + "\n").join("") : JSON.stringify(events[0]);
  const fetched = vi.fn(async () => new Response(body, { status }));
  vi.stubGlobal("fetch", fetched);
  render(<ColumnExplainer dataset="climate" target="temperature" />);
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Find out" }));
    await new Promise((r) => setTimeout(r, 0));
  });
  return fetched;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the answer by how each part fared, and that it is not about cause", async () => {
  const fetched = await run([JUDGED, REGRESSION, TRIED, REFUSED, ANSWER]);
  expect(fetched.mock.calls[0]).toMatchObject(["/api/insights/climate/explain/temperature", { method: "POST" }]);
  const answer = within(screen.getByRole("region", { name: "Answer" }));
  expect(answer.getByRole("heading", { name: "1 column clearly goes with sales." })).toBeTruthy();
  expect(answer.getByText(/1 experiment, 1 kept\. This shows what goes together, not what causes what\. Left out as results: queues\./)).toBeTruthy();
  expect(answer.getByRole("heading", { name: "No clear sign it matters" })).toBeTruthy();
  expect(answer.queryByRole("heading", { name: "Didn’t hold up" })).toBeNull();
});

it("shows each experiment as it happens, with the agent’s reason, and says when it breaks off", async () => {
  await run([JUDGED, REGRESSION, TRIED, REFUSED]);
  const steps = within(screen.getByRole("region", { name: "Experiments" })).getAllByRole("listitem").map((li) => li.textContent);
  expect(steps[0]).toMatch(/Queues: a result of it, so left out\. People queue to buy\./);
  expect(steps.join(" ")).toMatch(/Tried: rain counts 2 months later Agent.*Rain takes time\..*Kept: clearly better\./);
  expect(steps.join(" ")).toMatch(/Not used: You already tried that\./);
  expect(screen.getByRole("alert").textContent).toMatch(/broke off/);
});

it("shows a closer look and a column the agent made", async () => {
  const LOOKED = { ...base, seq: 1, kind: "step", by: "agent", tool: "look_at", why: "Why so low?", summary: "Monday: 50 fewer than expected.", result: { rows: ["8 am: 3, expected 53."] } };
  const MADE = { ...base, seq: 2, kind: "step", by: "agent", tool: "make_column", summary: "Kept: clearly better.", result: { kept: true, change: "a new column, “stormy”: wind from 35 to 60 km/h and in rain" } };
  await run([LOOKED, MADE, { ...MADE, seq: 3, ok: false, result: {}, summary: "Use wider limits." }]);
  const steps = within(screen.getByRole("region", { name: "Experiments" }));
  expect(steps.getByText("Took a closer look")).toBeTruthy();
  expect(steps.getByText("8 am: 3, expected 53.")).toBeTruthy();
  expect(steps.getByText(/Tried: a new column, “stormy”: wind from 35/)).toBeTruthy();
  expect(steps.getByText("Tried to make a new column")).toBeTruthy();
});

it("marks everything the agent only thinks as unchecked", async () => {
  await run([ANSWER]);
  const text = screen.getByRole("region", { name: "Answer" }).textContent;
  expect(text).toMatch(/What the agent thinks it means: People buy more in summer\./);
  expect(text).toMatch(/1976.*In rain\..*says it remembers this, not checked: A drought\./);
  expect(text).toMatch(/1981.*guess, not checked: A strike\./);
  expect(text).toMatch(/1990.*had no idea what happened\./);
});

it("says when it cannot start", async () => {
  await run([{ detail: "Live questions are switched off on this server." }], 503);
  expect(screen.getByRole("alert").textContent).toMatch(/switched off/);
});
