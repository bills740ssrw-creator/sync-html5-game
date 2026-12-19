/**
 * Small presentation helpers shared by the app pages.
 *
 * Kept dependency-free and pure so they can be pinned with plain tests.
 */

/** "2026-12-20T13:45:00+00:00" → "20 Dec 2026, 13:45 UTC". */
export function formatUtc(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return `${date.toISOString().slice(0, 10)}, ${date.toISOString().slice(11, 16)} UTC`;
}

/** Compact distance: metres below 1 km, kilometres with one decimal above. */
export function formatDistance(metres: number | null | undefined): string {
  if (metres === null || metres === undefined) return "—";
  if (metres < 1000) return `${Math.round(metres)} m`;
  return `${(metres / 1000).toFixed(1)} km`;
}

/** Fixed decimals with an em dash for missing values. */
export function formatNumber(
  value: number | null | undefined,
  decimals = 1,
): string {
  if (value === null || value === undefined) return "—";
  return value.toFixed(decimals);
}

export type ConfidenceLevel = "low" | "nominal" | "high";

/** Human wording for the normalised confidence vocabulary. */
export function confidenceLabel(confidence: string | null | undefined): string {
  switch (confidence) {
    case "low":
      return "Low";
    case "nominal":
      return "Nominal";
    case "high":
      return "High";
    default:
      return "Unrated";
  }
}

/** Tailwind classes for a confidence pill; "Unrated" stays deliberately quiet. */
export function confidenceClasses(confidence: string | null | undefined): string {
  switch (confidence) {
    case "high":
      return "bg-[--chart-1] text-[--primary-foreground]";
    case "nominal":
      return "bg-secondary text-secondary-foreground";
    case "low":
      return "bg-muted text-muted-foreground";
    default:
      return "bg-transparent text-muted-foreground border border-dashed border-border";
  }
}

/** Hours → "3 h" / "26 h" / "—". */
export function formatHours(hours: number | null | undefined): string {
  if (hours === null || hours === undefined) return "—";
  return `${Math.round(hours)} h`;
}

/**
 * Validate a GeoJSON Polygon well enough to catch typos before the API does:
 * [lon, lat] pairs, at least four positions, first equals last.
 */
export function parsePolygon(input: string):
  | { ok: true; coordinates: number[][][] }
  | { ok: false; error: string } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(input);
  } catch {
    return { ok: false, error: "Not valid JSON." };
  }
  const coordinates = (parsed as { coordinates?: unknown })?.coordinates;
  if (!Array.isArray(coordinates) || coordinates.length === 0) {
    return { ok: false, error: "Expected { \"type\": \"Polygon\", \"coordinates\": [...] }." };
  }
  for (const ring of coordinates) {
    if (!Array.isArray(ring) || ring.length < 4) {
      return { ok: false, error: "Each ring needs at least four positions." };
    }
    for (const position of ring) {
      if (
        !Array.isArray(position) ||
        position.length < 2 ||
        typeof position[0] !== "number" ||
        typeof position[1] !== "number"
      ) {
        return { ok: false, error: "Positions must be [longitude, latitude] number pairs." };
      }
      const [lon, lat] = position as [number, number];
      if (lon < -180 || lon > 180 || lat < -90 || lat > 90) {
        return { ok: false, error: "Coordinates must stay within WGS84 bounds." };
      }
    }
    const first = ring[0] as number[];
    const last = ring[ring.length - 1] as number[];
    if (first[0] !== last[0] || first[1] !== last[1]) {
      return { ok: false, error: "A ring must start and end at the same position." };
    }
  }
  return { ok: true, coordinates: coordinates as number[][][] };
}

/** A small square around [latitude, longitude] as a copy-ready polygon. */
export function squarePolygonAround(
  latitude: number,
  longitude: number,
  sizeDegrees = 0.02,
): string {
  const half = sizeDegrees / 2;
  const ring = [
    [longitude - half, latitude - half],
    [longitude + half, latitude - half],
    [longitude + half, latitude + half],
    [longitude - half, latitude + half],
    [longitude - half, latitude - half],
  ];
  return JSON.stringify({ type: "Polygon", coordinates: [ring] }, null, 2);
}
