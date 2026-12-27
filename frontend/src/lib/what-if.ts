/** Wording for changes. */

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
