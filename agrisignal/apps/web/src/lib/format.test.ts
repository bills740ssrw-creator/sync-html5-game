/**
 * Pinning tests for the presentation helpers the pages rely on.
 */
import { describe, expect, it } from "vitest";

import {
  confidenceClasses,
  confidenceLabel,
  formatDistance,
  formatNumber,
  formatUtc,
  parsePolygon,
  squarePolygonAround,
} from "@/lib/format";

describe("format helpers", () => {
  it("formats UTC timestamps as ledger dates", () => {
    expect(formatUtc("2026-12-20T13:45:00+00:00")).toBe("2026-12-20, 13:45 UTC");
    expect(formatUtc(null)).toBe("—");
    expect(formatUtc("not-a-date")).toBe("—");
  });

  it("renders metres below a kilometre and kilometres above", () => {
    expect(formatDistance(42)).toBe("42 m");
    expect(formatDistance(999)).toBe("999 m");
    expect(formatDistance(2092.148)).toBe("2.1 km");
    expect(formatDistance(null)).toBe("—");
  });

  it("keeps missing measurements missing", () => {
    expect(formatNumber(null)).toBe("—");
    expect(formatNumber(12.34, 1)).toBe("12.3");
  });

  it("labels the confidence vocabulary and leaves ratings quiet", () => {
    expect(confidenceLabel("high")).toBe("High");
    expect(confidenceLabel("nominal")).toBe("Nominal");
    expect(confidenceLabel("low")).toBe("Low");
    expect(confidenceLabel(null)).toBe("Unrated");
    expect(confidenceClasses(null)).toContain("dashed");
  });

  it("accepts a valid polygon and rejects broken ones", () => {
    const square = parsePolygon(
      '{"type":"Polygon","coordinates":[[[0,0],[1,0],[1,1],[0,1],[0,0]]]}',
    );
    expect(square).toEqual({
      ok: true,
      coordinates: [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
    });

    expect(parsePolygon("nope").ok).toBe(false);
    expect(parsePolygon("{}").ok).toBe(false);
    // A ring with fewer than four positions is not a polygon.
    expect(
      parsePolygon('{"coordinates":[[[0,0],[1,0],[1,1]]]}').ok,
    ).toBe(false);
    // Positions must be numeric [lon, lat] pairs.
    expect(
      parsePolygon('{"coordinates":[[["0","0"],[1,0],[1,1],[0,1],[0,0]]]}').ok,
    ).toBe(false);
    expect(
      parsePolygon('{"coordinates":[[[200,0],[201,0],[201,1],[200,1],[200,0]]]}').ok,
    ).toBe(false); // outside WGS84
  });

  it("builds a starter square polygon around a point", () => {
    const text = squarePolygonAround(20.05, 78.05, 0.02);
    const parsed = parsePolygon(text);
    expect(parsed.ok).toBe(true);
  });
});
