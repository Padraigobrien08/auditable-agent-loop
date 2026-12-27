import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { staticShowcase } from "@/lib/api/demos";
import { getSavedRun, listSavedRuns } from "@/lib/api/saved-runs";

import ExplainPage from "./page";

vi.mock("@/lib/api/demos", () => ({ staticShowcase: vi.fn(() => false) }));
vi.mock("@/lib/api/saved-runs", () => ({ getSavedRun: vi.fn(), listSavedRuns: vi.fn() }));

const NOTE = /A real practice run from 27 December 2026, unedited\..* It cost \$0\.06\./;

async function open(searchParams: { data?: string; run?: string } = {}) {
  render(await ExplainPage({ searchParams: Promise.resolve(searchParams) }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(staticShowcase).mockReturnValue(false);
});
afterEach(cleanup);

it("opens on the example where no new run can be started", async () => {
  vi.mocked(listSavedRuns).mockResolvedValue({ live: false, runs: [] });
  await open();
  expect(screen.getByText(NOTE)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Watch it run" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Find out" })).toBeNull();
});

it("replays the example with no server at all, and asks for nothing", async () => {
  vi.mocked(staticShowcase).mockReturnValue(true);
  await open();
  expect(screen.getByText(NOTE)).toBeTruthy();
  expect(listSavedRuns).not.toHaveBeenCalled();
  expect(getSavedRun).not.toHaveBeenCalled();
});

it("offers the example beside a new run where live runs are on", async () => {
  vi.mocked(listSavedRuns).mockResolvedValue({ live: true, runs: [] });
  await open();
  expect(screen.getByRole("button", { name: "Find out" })).toBeTruthy();
  expect(screen.getByText(/An example to replay/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Working days goes with the number of bike rides." }).getAttribute("href")).toBe("/explain?run=example");
});

it("does not show the bike example under climate, or in place of a run that is missing", async () => {
  vi.mocked(listSavedRuns).mockResolvedValue({ live: false, runs: [] });
  await open({ data: "climate" });
  expect(screen.queryByText(NOTE)).toBeNull();
  expect(screen.getByText(/New runs are switched off/)).toBeTruthy();
  cleanup();
  vi.mocked(getSavedRun).mockResolvedValue("missing");
  await open({ run: "nope" });
  expect(screen.getByRole("alert").textContent).toMatch(/no saved run at this address/);
  expect(screen.queryByText(NOTE)).toBeNull();
});
