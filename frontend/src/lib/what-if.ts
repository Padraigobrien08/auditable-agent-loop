/** Shapes of `POST /v1/what-if/{dataset}/simulate` and the wording built from them. */

export type WhatIfRequest = {
  /** Fractions: 0.1 raises the driver by 10%. */
  changes: Record<string, number>;
  /** The user's own effect for a driver, per `reference_change`. */
  assumptions: Record<string, number>;
};

export type WhatIfDriver = {
  name: string;
  label: string;
  change: number;
  min_change: number;
  max_change: number;
  before: number;
  after: number;
  observed_min: number;
  observed_max: number;
  periods_outside_data: number;
  effect: {
    source: "estimated" | "assumed";
    reference_change: number;
    value: number;
    low: number | null;
    high: number | null;
    estimated_value: number;
    ignoring_season_value: number | null;
  };
};

export type WhatIfOutcome = {
  name: string;
  label: string;
  format: "currency" | "count";
  before: number;
  after: number;
  low: number;
  high: number;
};

export type WhatIfPoint = { time: string; actual: number; value: number; low: number; high: number };

export type WhatIfResult = {
  dataset: string;
  title: string;
  rows: number;
  periods_replayed: number;
  range_level: number;
  drivers: WhatIfDriver[];
  outcomes: WhatIfOutcome[];
  identity: { label: string; rows_checked: number };
  season: { peak_month: number; lift: number } | null;
  series_outcome: string;
  series: WhatIfPoint[];
};

const count = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const pounds = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "GBP",
  maximumFractionDigits: 0,
});
const pence = new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" });

export function formatValue(value: number, format: "currency" | "count"): string {
  return (format === "currency" ? pounds : count).format(value);
}

/** Driver values are money too, but small ones such as a £21.37 price need the pence. */
export function formatDriver(value: number): string {
  return (value < 100 ? pence : pounds).format(value);
}

/** "+10%", "−14.7%", "0%". Rounds first, so −0.04% is "0%" rather than "−0%". */
export function formatChange(fraction: number, digits = 0): string {
  const rounded = Number((fraction * 100).toFixed(digits));
  if (rounded === 0) return "0%";
  return `${rounded > 0 ? "+" : "−"}${Math.abs(rounded)}%`;
}

/** "Price up 10%", "Ad spend doubled". */
export function describeStep(label: string, change: number): string {
  if (change === 1) return `${label} doubled`;
  return `${label} ${change < 0 ? "down" : "up"} ${Math.abs(Math.round(change * 100))}%`;
}

export function monthName(month: number): string {
  return new Date(Date.UTC(2000, month - 1, 1)).toLocaleString("en-GB", {
    month: "long",
    timeZone: "UTC",
  });
}

/** Says when a change reaches past anything the data has seen, or null when it does not. */
export function outsideDataNote(driver: WhatIfDriver, periods: number): string | null {
  if (!driver.periods_outside_data) return null;
  const span = `${formatDriver(driver.observed_min)} to ${formatDriver(driver.observed_max)}`;
  return `In ${driver.periods_outside_data} of ${periods} weeks this takes ${driver.label.toLowerCase()} outside what the data has seen (${span}), so the result is less reliable.`;
}
