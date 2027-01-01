import { describe, expect, it } from "vitest";

import type { ObservationResponse } from "@agrosat/api-client";

import {
  alertStatusLabel,
  attemptStatusLabel,
  confidenceSentence,
  confidenceWord,
  describeDistanceTo,
  describeSatellite,
  describeSpotPosition,
  fireProductLabel,
  FIRE_PRODUCT_OPTIONS,
  formatDateTimePlain,
  formatDayNumber,
  formatRain,
  jobStatusLabel,
  providerLabel,
  relativeDayLabel,
  weatherDaySummary,
  weatherDays,
  weatherVariableInfo,
} from "@/lib/plain-language";

function observation(
  variable: string,
  value: number | null,
  observedAt: string,
  unit = "unit",
): ObservationResponse {
  return {
    id: `${variable}-${observedAt}`,
    dataset_id: "dataset",
    field_id: "field",
    variable,
    value,
    unit,
    observed_at: observedAt,
    period_end: null,
    published_at: null,
    ingested_at: observedAt,
    observation_type: "daily_mean",
    spatial_resolution: null,
    quality_flags: null,
    provenance: {},
    missing_data_reason: value === null ? "provider_fill_value" : null,
  };
}

describe("weatherVariableInfo", () => {
  it("decodes NASA POWER variable codes into everyday words", () => {
    expect(weatherVariableInfo("T2M")).toMatchObject({
      label: "Average temperature",
      shortUnit: "°C",
    });
    expect(weatherVariableInfo("PRECTOTCORR")).toMatchObject({ label: "Rain", shortUnit: "mm" });
    expect(weatherVariableInfo("RH2M")).toMatchObject({ label: "Humidity", shortUnit: "%" });
    expect(weatherVariableInfo("ALLSKY_SFC_SW_DWN")).toMatchObject({ label: "Sunlight" });
  });

  it("falls back to a readable label for an unknown code", () => {
    expect(weatherVariableInfo("SOME_NEW_VAR").label).toBe("Some new var");
  });
});

describe("weatherDays", () => {
  it("groups observations into one entry per day, newest first", () => {
    const days = weatherDays([
      observation("T2M", 22.87, "2026-12-27T00:00:00Z"),
      observation("T2M_MIN", 18.68, "2026-12-27T00:00:00Z"),
      observation("T2M_MAX", 27.2, "2026-12-27T00:00:00Z"),
      observation("RH2M", 78.01, "2026-12-27T00:00:00Z"),
      observation("WS2M", 1.2, "2026-12-27T00:00:00Z"),
      observation("PRECTOTCORR", 0.03, "2026-12-27T00:00:00Z"),
      observation("T2M", 22.0, "2026-12-26T00:00:00Z"),
      observation("T2M", null, "2026-12-29T00:00:00Z"),
    ]);

    expect(days.map((day) => day.date)).toEqual(["2026-12-29", "2026-12-27", "2026-12-26"]);

    const day27 = days[1]!;
    expect(day27).toMatchObject({
      tempAvg: 22.87,
      tempMax: 27.2,
      tempMin: 18.68,
      humidity: 78.01,
      wind: 1.2,
      rain: 0.03,
      recorded: 6,
      total: 6,
    });

    const missingDay = days[0]!;
    expect(missingDay.recorded).toBe(0);
    expect(missingDay.total).toBe(1);
    expect(weatherDaySummary(missingDay)).toBeNull();
  });
});

describe("weatherDaySummary", () => {
  it("writes a plain sentence fragment for the day", () => {
    const [day] = weatherDays([
      observation("T2M", 22.87, "2026-12-27T00:00:00Z"),
      observation("T2M_MIN", 18.68, "2026-12-27T00:00:00Z"),
      observation("T2M_MAX", 27.2, "2026-12-27T00:00:00Z"),
      observation("RH2M", 78.01, "2026-12-27T00:00:00Z"),
      observation("WS2M", 1.2, "2026-12-27T00:00:00Z"),
      observation("PRECTOTCORR", 0, "2026-12-27T00:00:00Z"),
    ]);
    expect(weatherDaySummary(day!)).toBe(
      "19–27 °C · average 23 °C · rain 0 mm · humidity 78% · wind 1.2 m/s",
    );
  });

  it("does not pretend that a tiny amount of rain is zero", () => {
    expect(formatRain(0)).toBe("0 mm");
    expect(formatRain(0.03)).toBe("less than 0.1 mm");
    expect(formatRain(2.4)).toBe("2.4 mm");
    expect(formatRain(null)).toBe("No data");
  });
});

describe("formatDayNumber", () => {
  it("formats an ISO date as a readable day", () => {
    expect(formatDayNumber("2026-12-27")).toBe("27 Dec 2026");
  });
});

describe("relativeDayLabel", () => {
  const now = new Date("2027-01-01T12:00:00Z");

  it("explains how old a reading is in days", () => {
    expect(relativeDayLabel("2026-12-27T00:00:00Z", now)).toBe("5 days ago");
    expect(relativeDayLabel("2026-12-31T23:00:00Z", now)).toBe("yesterday");
    expect(relativeDayLabel("2027-01-01T03:00:00Z", now)).toBe("today");
    expect(relativeDayLabel(null, now)).toBe("");
  });
});

describe("fire wording", () => {
  it("turns confidence codes into recognisable words", () => {
    expect(confidenceWord("high")).toBe("High");
    expect(confidenceWord("nominal")).toBe("Medium");
    expect(confidenceWord("low")).toBe("Low");
    expect(confidenceWord(null)).toBe("Not rated");
    expect(confidenceSentence("high")).toBe("High confidence");
    expect(confidenceSentence(null)).toBe("Not rated");
  });

  it("names the satellites instead of their codes", () => {
    expect(describeSatellite("N20")).toBe("NOAA-20");
    expect(describeSatellite("SNPP")).toBe("Suomi NPP");
    expect(describeSatellite("TERRA")).toBe("Terra");
    expect(describeSatellite("CUSTOM")).toBe("CUSTOM");
  });

  it("names the FIRMS products in plain words", () => {
    expect(fireProductLabel("VIIRS_NOAA20_NRT")).toBe("NOAA-20 satellite (fastest)");
    expect(fireProductLabel("MODIS_SP")).toBe("MODIS satellite (final quality)");
    expect(FIRE_PRODUCT_OPTIONS.map((option) => option.value)).toContain("LANDSAT_NRT");
  });

  it("says where a heat spot is in relation to a field", () => {
    expect(describeDistanceTo(0, "Cardamom Plot")).toBe("inside Cardamom Plot");
    expect(describeDistanceTo(1200, "Cardamom Plot")).toBe("1.2 km from Cardamom Plot");
    expect(describeSpotPosition(0)).toBe("Inside your field");
    expect(describeSpotPosition(400)).toBe("400 m from your field");
  });
});

describe("weather request wording", () => {
  it("translates job and attempt statuses into waiting messages", () => {
    expect(jobStatusLabel("pending")).toBe("Waiting to start");
    expect(jobStatusLabel("running")).toBe("Fetching from NASA");
    expect(jobStatusLabel("succeeded")).toBe("Done");
    expect(jobStatusLabel("failed")).toBe("Failed, will retry");
    expect(attemptStatusLabel("succeeded")).toBe("Done");
    expect(attemptStatusLabel("failed")).toBe("Failed");
  });

  it("names requests and alert statuses in everyday words", () => {
    expect(providerLabel("NASA_POWER")).toBe("Weather");
    expect(providerLabel("NASA_FIRMS")).toBe("Fire data");
    expect(alertStatusLabel("active")).toBe("Active");
    expect(alertStatusLabel("expired")).toBe("Expired");
  });
});

describe("formatDateTimePlain", () => {
  it("writes a UTC timestamp as day, month, year and time", () => {
    expect(formatDateTimePlain("2026-12-30T09:00:00Z")).toBe("30 Dec 2026, 09:00 UTC");
    expect(formatDateTimePlain(null)).toBe("Unknown time");
  });
});
