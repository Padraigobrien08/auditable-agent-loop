import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { ColumnExplainer, SavedRunView } from "./column-explainer";

const base = { investigator: "a1", round: 1, why: null, arguments: {}, summary: null, result: {}, ok: true, finding: null, cost_usd: 0 };
const JUDGED = { ...base, seq: 1, kind: "step", by: "agent", tool: "leave_out", summary: "Leaves out queues.", result: { directions: { heat: "cause", queues: "result" }, reasons: { queues: "People queue to buy." } } };
const REGRESSION = { ...base, seq: 2, kind: "step", by: "code", tool: "regression", summary: "Typical miss 0.8.", result: { says: ["When heat is high, sales tends to be higher."], worst_periods: ["1976: 0.2 lower than the regression says"] } };
const TRIED = { ...base, seq: 3, kind: "step", by: "agent", tool: "delay", why: "Rain takes time.", summary: "Kept: clearly better.", result: { kept: true, change: "rain counts 2 months later" } };
const REFUSED = { ...base, seq: 4, kind: "step", by: "agent", tool: "curve", ok: false, summary: "You already tried that." };
const claim = (status: string, headline: string, meaning: string | null = null) => ({ status, about: "column", headline, detail: `Detail of ${headline}`, meaning });
const odd = (when: string, event: string | null, sure: string) => ({ when, miss: "0.2 lower than the regression says", seen: "In rain.", event, sure });
const ANSWER = {
  ...base, seq: 5, kind: "explanation", by: "code", tool: null,
  explanation: { target: "sales", headline: "1 column clearly goes with sales.", detail: "Typical miss 0.5.", odd_periods: [odd("1976", "A drought.", "know"), odd("1981", "A strike.", "guess"), odd("1990", null, "know")], claims: [claim("held_up", "Heat.", "People buy more in summer."), claim("no_clear_sign", "Chess.")], gaps: [], left_out: ["queues"], experiments: 1, kept: 1, explored: "1960 to 1999", held_back: "2000 to 2019", explanation: "A guess.", would_disprove: null },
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

it("shows a team side by side, in the lead’s order, and what is missing", async () => {
  const lead = { ...base, investigator: "lead", kind: "step" };
  const from = (seq: number, investigator: string, job: string, rest: object) => ({ ...base, seq, investigator, kind: "step", arguments: { job }, ...rest });
  const ASSIGN = { ...lead, seq: 1, tool: "assign", summary: "Gave out 2 jobs.", result: { jobs: ["Who comes?", "What does rain do?"] } };
  const RAIN = from(2, "a2", "What does rain do?", { tool: "worst_misses", summary: "Where in rain: Monday." });
  const FAILED = from(3, "a2", "What does rain do?", { tool: "report", ok: false, summary: "This investigator broke off. The others carried on.", result: { gone: true } });
  const REPORT = from(4, "a1", "Who comes?", { tool: "report", summary: "Reported back.", result: { answer: "Commuters.", unexplained: "Holidays." } });
  const COMBINE = { ...lead, seq: 5, by: "code", tool: "combine", summary: "1 of 2 still helps.", result: { changes: ["a new column, “commute”: 7 am to 9 am"], dropped: ["“wet”, found twice"] } };
  await run([{ ...REGRESSION, investigator: "lead", seq: 0 }, ASSIGN, RAIN, FAILED, REPORT, COMBINE, { ...ANSWER, seq: 6, explanation: { ...ANSWER.explanation, gaps: ["One investigator broke off."] } }]);
  const steps = within(screen.getByRole("region", { name: "Experiments" }));
  expect(steps.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Who comes?", "What does rain do?"]);
  expect(steps.getByRole("region", { name: "Who comes?" }).textContent).toMatch(/Finished.*Commuters\..*Still unexplained: Holidays\./);
  expect(steps.getByRole("region", { name: "What does rain do?" }).textContent).toMatch(/Didn’t finish.*Where in rain: Monday\..*broke off/);
  expect(steps.getByText("“wet”, found twice")).toBeTruthy();
  expect(steps.getByText("Before the team started (1 step)")).toBeTruthy();
  expect(steps.queryByText(/Not used/)).toBeNull();
  expect(within(screen.getByRole("region", { name: "Answer" })).getByText("One investigator broke off.")).toBeTruthy();
});

it("marks everything the agent only thinks as unchecked", async () => {
  await run([ANSWER]);
  const text = screen.getByRole("region", { name: "Answer" }).textContent;
  expect(text).toMatch(/What the agent thinks it means: People buy more in summer\./);
  expect(text).toMatch(/1976.*In rain\..*says it remembers this, not checked: A drought\./);
  expect(text).toMatch(/1981.*guess, not checked: A strike\./);
  expect(text).toMatch(/1990.*had no idea what happened\./);
});

const SAVED = { id: "r1", dataset: "climate", target: "temperature", mode: "team", headline: "Heat.", cost_usd: 0.0698, created_at: "2026-12-27T23:30:00" };

it("opens a saved run in full, and plays it again step by step without a new run", () => {
  vi.useFakeTimers();
  const fetched = vi.fn();
  vi.stubGlobal("fetch", fetched);
  render(<SavedRunView run={{ ...SAVED, status: "finished", events: [JUDGED, REGRESSION, ANSWER] as never }} />);
  expect(screen.getByText("A saved run from 27 December 2026. It cost $0.07.")).toBeTruthy();
  expect(screen.getByRole("region", { name: "Answer" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Watch it again" }));
  expect(screen.queryByRole("region", { name: "Answer" })).toBeNull();
  act(() => void vi.advanceTimersByTime(450));
  expect(screen.getByText(/Queues: a result of it/)).toBeTruthy();
  expect(screen.queryByText("Started with a simple regression")).toBeNull();
  for (let n = 0; n < 2; n++) act(() => void vi.advanceTimersByTime(450));
  expect(screen.getByRole("region", { name: "Answer" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Watch it again" }));
  fireEvent.click(screen.getByRole("button", { name: "Skip to the end" }));
  expect(screen.getByRole("region", { name: "Answer" })).toBeTruthy();
  expect(fetched).not.toHaveBeenCalled();
  vi.useRealTimers();
});

it("says that a saved run was cut off, and shows what it did", () => {
  render(<SavedRunView run={{ ...SAVED, headline: null, status: "interrupted", events: [JUDGED] as never }} />);
  expect(screen.getByText(/was cut off, most likely by a server restart/)).toBeTruthy();
  expect(screen.getByText(/Queues: a result of it/)).toBeTruthy();
});

it("puts a new run’s id in the address, so a reload opens what was saved", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(ANSWER) + "\n", { headers: { "X-Run-Id": "abc" } })));
  render(<ColumnExplainer dataset="climate" target="temperature" />);
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Find out" }));
    await new Promise((r) => setTimeout(r, 0));
  });
  expect(window.location.search).toBe("?run=abc");
});

it("keeps what was recorded apart from what the agent makes of it", async () => {
  const LOOKED = { ...base, seq: 1, kind: "step", by: "agent", tool: "look_up", summary: "Monday: 85 mm of rain.", result: { rows: ["85 mm of rain, more than on any other day."], source: "NOAA" } };
  const recorded = { ...odd("1976", "A flood kept people in.", "recorded"), record: "85 mm of rain.", source: "NOAA" };
  await run([LOOKED, { ...ANSWER, explanation: { ...ANSWER.explanation, odd_periods: [recorded, odd("1990", null, "no_idea")] } }]);
  const text = screen.getByRole("region", { name: "Answer" }).textContent;
  expect(text).toMatch(/NOAA recorded: 85 mm of rain\..*It may not be the reason: A flood kept people in\./);
  expect(text!.match(/recorded:/g)).toHaveLength(1);
  const steps = within(screen.getByRole("region", { name: "Experiments" }));
  expect(steps.getByText("Looked up the records for a day")).toBeTruthy();
  expect(steps.getByText("What NOAA recorded")).toBeTruthy();
});

it("says when it cannot start", async () => {
  await run([{ detail: "Live questions are switched off on this server." }], 503);
  expect(screen.getByRole("alert").textContent).toMatch(/switched off/);
});
