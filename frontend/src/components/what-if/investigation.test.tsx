import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { readEvents, type InvestigationEvent } from "@/lib/investigation-events";

import { Investigation } from "./investigation";

function event(seq: number, extra: Partial<InvestigationEvent>): InvestigationEvent {
  return {
    investigator: "a1", seq, round: seq, kind: "step", tool: null, why: null, arguments: {}, summary: null,
    result: {}, ok: true, finding: null, cost_usd: 0, ...extra,
  };
}

const fit = (seq: number, round: number, model: string, percent: number) =>
  event(seq, {
    round, tool: "fit", why: `Trying ${model}.`, summary: model,
    result: { model, effects: { ad_spend: { if_up_10_percent: 1, if_up_10_likely: [0, 2], if_doubled_percent: percent, if_doubled_likely: [percent - 2, percent + 2] } } },
  });

const RUN: InvestigationEvent[] = [
  event(1, { kind: "started", round: 0 }),
  fit(2, 1, "m1", 28.9),
  fit(3, 2, "m2", 7.9),
  fit(4, 2, "m3", 7.7),
  event(5, {
    tool: "depends_on", by: "code", round: 3, summary: "Rests on",
    result: { with_everything: { percent: 7.9 }, if_left_out: { price: { percent: 9.1 }, "time of year": { percent: 31.5 } } },
  }),
  event(6, {
    kind: "finding", round: 4, tool: "finish",
    finding: {
      status: "answered", headline: "Doubling ad spend would probably raise units sold by about 8%.",
      outcomes: [{ name: "units_sold", value: 0.078, low: 0.06, high: 0.097, clear: true, basis: "estimated" }],
      changes: { ad_spend: 1 }, doubts: ["Ads may just follow busy weeks."], would_settle_it: "A test.", left_out: { store_visits: "Ads bring the visits." }, models_tried: 3, models_kept: 2,
    },
  }),
];

let push: (events: InvestigationEvent[]) => Promise<void>;
let close: () => Promise<void>;

function openStream(): Response {
  let sink: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (sink = c) });
  const settle = () => act(() => new Promise((r) => setTimeout(r, 0)));
  push = async (events) => {
    sink.enqueue(new TextEncoder().encode(events.map((e) => JSON.stringify(e) + "\n").join("")));
    await settle();
  };
  close = async () => {
    sink.close();
    await settle();
  };
  return new Response(body);
}

async function begin() {
  render(<Investigation dataset="shop-sales" question="What if we doubled our ad spend?" />);
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Find out" })));
}

beforeEach(() => vi.stubGlobal("fetch", vi.fn(async () => openStream())));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows each step as it arrives, then the answer above them", async () => {
  await begin();
  await push(RUN.slice(0, 2));
  expect(screen.getByText("Trying m1.")).toBeTruthy();
  expect(screen.getByText("+28.9%")).toBeTruthy();
  expect(screen.getByText("Deciding what to try next")).toBeTruthy();

  await push(RUN.slice(2));
  await close();
  const answer = screen.getByRole("heading", { name: /raise units sold by about 8%/ });
  const steps = screen.getByRole("heading", { name: "How it worked this out" });
  expect(answer.compareDocumentPosition(steps) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText(/Likely \+6% to \+10%/)).toBeTruthy();
  expect(screen.getByText("2 experiments at the same time")).toBeTruthy();
  expect(screen.getAllByText("Agent")).toHaveLength(3);
  expect(screen.getAllByText("Standard check")).toHaveLength(1);
  expect(screen.getAllByText(/^(Everything|Without)/).map((e) => e.textContent)).toEqual([
    "Everything allowed for", "Without time of year", "Without price",
  ]);
  expect(screen.getByText(/It left out store visits: Ads bring the visits\./)).toBeTruthy();
});

it("says so when the run breaks off without an answer", async () => {
  await begin();
  await push(RUN.slice(0, 2));
  await close();
  expect(screen.getByRole("alert").textContent).toMatch(/broke off/);
});

it("passes on why a run could not start", async () => {
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Switched off." }), { status: 503 }));
  await begin();
  expect(screen.getByRole("alert").textContent).toBe("Switched off.");
});

it("reads events split across chunks, including inside a character", async () => {
  const bytes = new TextEncoder().encode(JSON.stringify(event(1, { summary: "£5 × 2" })) + "\n");
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const byte of bytes) c.enqueue(new Uint8Array([byte]));
      c.close();
    },
  });
  const read = [];
  for await (const e of readEvents(body)) read.push(e.summary);
  expect(read).toEqual(["£5 × 2"]);
});
