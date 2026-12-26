import { expect, it } from "vitest";

import { formatChange } from "./what-if";

it("never shows a change that rounds to nothing as minus zero", () => {
  expect(formatChange(-0.0004)).toBe("0%");
  expect(formatChange(-0.147, 1)).toBe("−14.7%");
  expect(formatChange(0.1)).toBe("+10%");
});
