import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatChange, outsideDataNote, type WhatIfResult } from "@/lib/what-if";

import { WhatIfScreen } from "./what-if-screen";

vi.mock("./what-if-chart", () => ({ WhatIfChart: () => null }));

function result(after = 9341): WhatIfResult {
  const effect = { source: "estimated" as const, reference_change: 0.1, value: -0.147, low: -0.155, high: -0.139, estimated_value: -0.147, ignoring_season_value: -0.14 };
  return {
    dataset: "shop-sales", title: "Shop sales", rows: 156, periods_replayed: 52, range_level: 0.8,
    drivers: [
      { name: "price", label: "Price", change: 0.1, min_change: -0.3, max_change: 0.3, before: 20, after: 22, observed_min: 18, observed_max: 23, periods_outside_data: 9, effect },
      { name: "ad_spend", label: "Ad spend", change: 0, min_change: -0.5, max_change: 1, before: 500, after: 500, observed_min: 200, observed_max: 1500, periods_outside_data: 0,
        effect: { ...effect, reference_change: 1, value: 0.08, low: 0.05, high: 0.1, estimated_value: 0.08, ignoring_season_value: 0.326 } },
    ],
    outcomes: [{ name: "revenue", label: "Revenue", format: "currency", before: 10000, after, low: after - 100, high: after + 100 }],
    identity: { label: "Revenue = price × units sold", rows_checked: 156 },
    season: { peak_month: 12, lift: 0.6 }, series_outcome: "revenue", series: [],
  };
}

const settle = () => act(() => vi.advanceTimersByTimeAsync(200));
const sent = (call: number) => JSON.parse(vi.mocked(fetch).mock.calls[call][1]!.body as string);

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(result(8000)))));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("WhatIfScreen", () => {
  it("shows the server's first answer without asking again", async () => {
    render(<WhatIfScreen initial={result()} />);
    await settle();
    expect(screen.getByText("£9,341")).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("sends one request for a drag and shows the new result", async () => {
    render(<WhatIfScreen initial={result()} />);
    const price = screen.getByLabelText("Price");
    for (const value of ["12", "15", "20"]) fireEvent.change(price, { target: { value } });
    await settle();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(sent(0).changes).toEqual({ price: 0.2, ad_spend: 0 });
    expect(screen.getByText("£8,000")).toBeTruthy();
  });

  it("sends an edited assumption, ignores invalid text, and can go back to the estimate", async () => {
    render(<WhatIfScreen initial={result()} />);
    fireEvent.click(screen.getByRole("button", { name: "Change the effect of price" }));
    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "-5" } });
    await settle();
    expect(sent(0).assumptions).toEqual({ price: -0.05 });
    expect(screen.getByText("Your assumption")).toBeTruthy();

    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "-200" } });
    await settle();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Enter a number/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Use the estimate" }));
    await settle();
    expect(sent(1).assumptions).toEqual({});
  });

  it("keeps the last numbers and says so when a request fails", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(new Response("", { status: 502 }));
    render(<WhatIfScreen initial={result()} />);
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "20" } });
    await settle();
    expect(screen.getByRole("alert").textContent).toMatch(/previous numbers/);
    expect(screen.getByText("£9,341")).toBeTruthy();
  });

  it("explains the driver the season would have distorted most", () => {
    render(<WhatIfScreen initial={result()} />);
    expect(screen.getByText(/ad spend doubled.*\+32\.6% instead of \+8%/)).toBeTruthy();
  });
});

describe("wording", () => {
  it("never shows a signed zero", () => {
    expect([formatChange(-0.0004), formatChange(0.1), formatChange(-0.147, 1)]).toEqual(["0%", "+10%", "−14.7%"]);
  });
  it("warns only when a change leaves the data", () => {
    const [price, ads] = result().drivers;
    expect(outsideDataNote(price, 52)).toMatch(/9 of 52 weeks.*£18\.00 to £23\.00/);
    expect(outsideDataNote(ads, 52)).toBeNull();
  });
});
