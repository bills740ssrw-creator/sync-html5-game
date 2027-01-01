/**
 * Plain-language presentation helpers.
 *
 * Nothing here invents or changes a number. These functions only translate
 * the API's codes and units (T2M, VIIRS_NOAA20_NRT, "nominal") into words a
 * farmer can read, and group daily weather observations into one row per day.
 */
import type { ObservationResponse } from "@agrosat/api-client";

import { formatDistance, formatNumber } from "@/lib/format";

// --- weather -------------------------------------------------------------------

export interface WeatherVariableInfo {
  /** Everyday name, e.g. "Rain". */
  label: string;
  /** Unit as a person would write it, e.g. "mm". */
  shortUnit: string;
  /** One-line meaning of the reading. */
  meaning: string;
}

const WEATHER_VARIABLES: Record<string, WeatherVariableInfo> = {
  T2M: {
    label: "Average temperature",
    shortUnit: "°C",
    meaning: "How warm the air was on average.",
  },
  T2M_MAX: {
    label: "Hottest temperature",
    shortUnit: "°C",
    meaning: "The hottest part of the day.",
  },
  T2M_MIN: {
    label: "Coolest temperature",
    shortUnit: "°C",
    meaning: "The coolest part of the day, usually just before sunrise.",
  },
  RH2M: {
    label: "Humidity",
    shortUnit: "%",
    meaning: "How much water vapour was in the air.",
  },
  WS2M: {
    label: "Wind speed",
    shortUnit: "m/s",
    meaning: "How fast the wind blew on average.",
  },
  PRECTOTCORR: {
    label: "Rain",
    shortUnit: "mm",
    meaning: "Total rain that fell during the day.",
  },
  ALLSKY_SFC_SW_DWN: {
    label: "Sunlight",
    shortUnit: "MJ/m²",
    meaning: "How much sunshine energy reached the ground.",
  },
};

function humanizeCode(code: string): string {
  const spaced = code.replace(/_/g, " ").trim().toLowerCase();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function weatherVariableInfo(code: string): WeatherVariableInfo {
  const known = WEATHER_VARIABLES[code];
  if (known) return known;
  return {
    label: humanizeCode(code),
    shortUnit: "",
    meaning: "Weather reading from NASA POWER.",
  };
}

/** One calendar day of weather, with variables pivoted into named fields. */
export interface WeatherDay {
  /** YYYY-MM-DD (UTC). */
  date: string;
  tempAvg: number | null;
  tempMax: number | null;
  tempMin: number | null;
  humidity: number | null;
  wind: number | null;
  rain: number | null;
  sunlight: number | null;
  /** How many readings for this day have a value. */
  recorded: number;
  /** How many readings exist for this day in total (values plus gaps). */
  total: number;
}

const DAY_FIELDS: Record<string, keyof Pick<
  WeatherDay,
  "tempAvg" | "tempMax" | "tempMin" | "humidity" | "wind" | "rain" | "sunlight"
>> = {
  T2M: "tempAvg",
  T2M_MAX: "tempMax",
  T2M_MIN: "tempMin",
  RH2M: "humidity",
  WS2M: "wind",
  PRECTOTCORR: "rain",
  ALLSKY_SFC_SW_DWN: "sunlight",
};

/**
 * Pivot daily observations into one entry per day, newest first.
 * Days whose readings are all missing are kept so the UI can say
 * "NASA has not published this day yet" instead of silently dropping it.
 */
export function weatherDays(observations: ObservationResponse[]): WeatherDay[] {
  const byDate = new Map<string, WeatherDay>();
  for (const observation of observations) {
    const date = observation.observed_at.slice(0, 10);
    let day = byDate.get(date);
    if (!day) {
      day = {
        date,
        tempAvg: null,
        tempMax: null,
        tempMin: null,
        humidity: null,
        wind: null,
        rain: null,
        sunlight: null,
        recorded: 0,
        total: 0,
      };
      byDate.set(date, day);
    }
    day.total += 1;
    if (observation.value === null || observation.value === undefined) continue;
    day.recorded += 1;
    const field = DAY_FIELDS[observation.variable];
    if (field) day[field] = observation.value;
  }
  return [...byDate.values()].sort((a, b) => b.date.localeCompare(a.date));
}

export function formatDayNumber(date: string): string {
  // "2026-12-27" -> "27 Dec 2026"
  const parsed = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return date;
  const dd = String(parsed.getUTCDate()).padStart(2, "0");
  const month = parsed.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${dd} ${month} ${parsed.getUTCFullYear()}`;
}

/** "2026-12-30T09:00:00Z" -> "30 Dec 2026, 09:00 UTC". */
export function formatDateTimePlain(iso: string | null | undefined): string {
  if (!iso) return "Unknown time";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "Unknown time";
  const isoString = parsed.toISOString();
  return `${formatDayNumber(isoString.slice(0, 10))}, ${isoString.slice(11, 16)} UTC`;
}

/** Rain in millimetres without pretending tiny amounts are zero. */
export function formatRain(millimetres: number | null | undefined): string {
  if (millimetres === null || millimetres === undefined) return "No data";
  if (millimetres === 0) return "0 mm";
  if (millimetres < 0.1) return "less than 0.1 mm";
  return `${formatNumber(millimetres, 1)} mm`;
}

/** Shortest plain summary of a day's weather, or null if nothing is recorded. */
export function weatherDaySummary(day: WeatherDay): string | null {
  if (day.recorded === 0) return null;
  const parts: string[] = [];
  if (day.tempMin !== null && day.tempMax !== null) {
    parts.push(`${Math.round(day.tempMin)}–${Math.round(day.tempMax)} °C`);
    if (day.tempAvg !== null) parts.push(`average ${Math.round(day.tempAvg)} °C`);
  } else if (day.tempAvg !== null) {
    parts.push(`${Math.round(day.tempAvg)} °C`);
  }
  if (day.rain !== null) parts.push(`rain ${formatRain(day.rain)}`);
  if (day.humidity !== null) parts.push(`humidity ${Math.round(day.humidity)}%`);
  if (day.wind !== null) parts.push(`wind ${formatNumber(day.wind, 1)} m/s`);
  return parts.join(" · ");
}

// --- fire detections -------------------------------------------------------------

/** "nominal" -> "Medium": the word a farmer recognises. */
export function confidenceWord(confidence: string | null | undefined): string {
  switch (confidence) {
    case "high":
      return "High";
    case "nominal":
      return "Medium";
    case "low":
      return "Low";
    default:
      return "Not rated";
  }
}

/** "High confidence" / "Medium confidence" / "Not rated". */
export function confidenceSentence(confidence: string | null | undefined): string {
  const word = confidenceWord(confidence);
  return word === "Not rated" ? word : `${word} confidence`;
}

const SATELLITE_NAMES: Record<string, string> = {
  N20: "NOAA-20",
  N21: "NOAA-21",
  SNPP: "Suomi NPP",
  N: "Suomi NPP",
  TERRA: "Terra",
  AQUA: "Aqua",
  "1": "Terra",
  "2": "Aqua",
  L8: "Landsat 8",
  L9: "Landsat 9",
  "LANDSAT-8": "Landsat 8",
  "LANDSAT-9": "Landsat 9",
};

/** Satellite code as sent by FIRMS -> a name a person can read. */
export function describeSatellite(satellite: string | null | undefined): string {
  if (!satellite) return "A satellite";
  return SATELLITE_NAMES[satellite.toUpperCase()] ?? satellite;
}

/** Every FIRMS product the backend catalogue accepts, in plain words. */
export const FIRE_PRODUCT_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "VIIRS_NOAA20_NRT", label: "NOAA-20 satellite (fastest)" },
  { value: "VIIRS_SNPP_NRT", label: "Suomi NPP satellite (fastest)" },
  { value: "VIIRS_NOAA21_NRT", label: "NOAA-21 satellite (fastest)" },
  { value: "MODIS_NRT", label: "MODIS satellite (fastest)" },
  { value: "VIIRS_NOAA20_SP", label: "NOAA-20 satellite (final quality, slower)" },
  { value: "VIIRS_SNPP_SP", label: "Suomi NPP satellite (final quality, slower)" },
  { value: "VIIRS_NOAA21_SP", label: "NOAA-21 satellite (final quality, slower)" },
  { value: "MODIS_SP", label: "MODIS satellite (final quality, slower)" },
  { value: "LANDSAT_NRT", label: "Landsat satellite (USA and Canada only)" },
];

const FIRE_PRODUCT_LABELS: Record<string, string> = {
  VIIRS_NOAA20_NRT: "NOAA-20 satellite (fastest)",
  VIIRS_SNPP_NRT: "Suomi NPP satellite (fastest)",
  VIIRS_NOAA21_NRT: "NOAA-21 satellite (fastest)",
  MODIS_NRT: "MODIS satellite (fastest)",
  VIIRS_NOAA20_SP: "NOAA-20 satellite (final quality)",
  VIIRS_SNPP_SP: "Suomi NPP satellite (final quality)",
  VIIRS_NOAA21_SP: "NOAA-21 satellite (final quality)",
  MODIS_SP: "MODIS satellite (final quality)",
  LANDSAT_NRT: "Landsat satellite (USA and Canada only)",
};

export function fireProductLabel(productCode: string): string {
  return FIRE_PRODUCT_LABELS[productCode] ?? humanizeCode(productCode);
}

/** "inside Cardamom Plot" or "1.2 km from Cardamom Plot". */
export function describeDistanceTo(distanceMetres: number, target: string): string {
  if (distanceMetres < 1) return `inside ${target}`;
  return `${formatDistance(distanceMetres)} from ${target}`;
}

/** "Inside your field" or "0.4 km from your field". */
export function describeSpotPosition(distanceMetres: number): string {
  if (distanceMetres < 1) return "Inside your field";
  return `${formatDistance(distanceMetres)} from your field`;
}

// --- dates -----------------------------------------------------------------------

function utcDayNumber(date: Date): number {
  return Math.floor(
    Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate()) / 86_400_000,
  );
}

/**
 * "today" / "yesterday" / "3 days ago" / "in 2 days".
 * Useful to tell a farmer how old a reading is without reading timestamps.
 */
export function relativeDayLabel(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diff = utcDayNumber(now) - utcDayNumber(date);
  if (diff === 0) return "today";
  if (diff === 1) return "yesterday";
  if (diff > 1) return `${diff} days ago`;
  if (diff === -1) return "tomorrow";
  return `in ${-diff} days`;
}

// --- weather requests (ingestion) -------------------------------------------------

/** Ingestion job status -> what the farmer is waiting for. */
export function jobStatusLabel(status: string): string {
  switch (status) {
    case "pending":
      return "Waiting to start";
    case "running":
      return "Fetching from NASA";
    case "succeeded":
      return "Done";
    case "partial":
      return "Partly done";
    case "failed":
      return "Failed, will retry";
    case "exhausted":
    case "dead":
      return "Could not complete";
    default:
      return status;
  }
}

export function attemptStatusLabel(status: string): string {
  switch (status) {
    case "succeeded":
      return "Done";
    case "failed":
      return "Failed";
    case "running":
      return "Working";
    case "skipped":
      return "Skipped";
    default:
      return status;
  }
}

export function providerLabel(provider: string): string {
  switch (provider) {
    case "NASA_POWER":
      return "Weather";
    case "NASA_FIRMS":
      return "Fire data";
    default:
      return humanizeCode(provider);
  }
}

export function alertStatusLabel(status: string): string {
  switch (status) {
    case "active":
      return "Active";
    case "expired":
      return "Expired";
    case "acknowledged":
      return "Acknowledged";
    default:
      return humanizeCode(status);
  }
}
