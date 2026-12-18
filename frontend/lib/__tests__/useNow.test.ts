import { describe, expect, it } from "vitest";
import { isWithinDays } from "../useNow";

const DAY = 24 * 60 * 60 * 1000;
const now = Date.parse("2026-12-18T12:00:00Z");

describe("isWithinDays", () => {
  it("is false until the client clock is known (server render, hydration)", () => {
    expect(isWithinDays("2026-12-18T00:00:00Z", 14, null)).toBe(false);
  });

  it("is true inside the window and false outside it", () => {
    expect(isWithinDays(new Date(now - 13 * DAY).toISOString(), 14, now)).toBe(true);
    expect(isWithinDays(new Date(now - 15 * DAY).toISOString(), 14, now)).toBe(false);
  });

  it("is false for a missing or unparseable date", () => {
    expect(isWithinDays(null, 14, now)).toBe(false);
    expect(isWithinDays(undefined, 14, now)).toBe(false);
    expect(isWithinDays("not a date", 14, now)).toBe(false);
  });
});
