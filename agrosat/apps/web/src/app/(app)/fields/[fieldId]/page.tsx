"use client";

/**
 * One field, in the order a farmer needs it:
 * 1. fire alerts for this field, 2. the weather day by day, 3. asking NASA
 * for fresh readings. Everything is worded in plain language.
 */
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { CloudSun, Flame, Satellite } from "lucide-react";

import type { FireAlertResponse, IngestionJobResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import {
  alertStatusLabel,
  confidenceSentence,
  describeDistanceTo,
  formatDateTimePlain,
  formatDayNumber,
  jobStatusLabel,
  providerLabel,
} from "@/lib/plain-language";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { WeatherDays } from "@/components/weather-days";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const TERMINAL = new Set(["succeeded", "partial", "exhausted", "dead"]);

function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);
}

export default function FieldDetailPage() {
  const params = useParams<{ fieldId: string }>();
  const fieldId = params.fieldId;
  const field = useApiResource(() => api.getField(fieldId), [fieldId]);
  const observations = useApiResource(
    () => api.listFieldObservations(fieldId, { limit: 200 }),
    [fieldId],
  );
  const farmId = field.resource.kind === "ready" ? field.resource.data.farm_id : null;
  const farmAlerts = useApiResource(
    () => (farmId ? api.listFarmFireAlerts(farmId, { limit: 50 }) : Promise.resolve(null)),
    [farmId],
  );
  const fieldAlerts: FireAlertResponse[] =
    farmAlerts.resource.kind === "ready" && farmAlerts.resource.data
      ? farmAlerts.resource.data.items.filter((alert) => alert.field_id === fieldId)
      : [];

  const [startDate, setStartDate] = useState(isoDaysAgo(7));
  const [endDate, setEndDate] = useState(isoDaysAgo(1));
  const [job, setJob] = useState<IngestionJobResponse | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"power" | "firms" | null>(null);

  // While the request is still moving, ask the API how it is doing.
  useEffect(() => {
    if (!job || TERMINAL.has(job.status)) return;
    const timer = setInterval(async () => {
      try {
        setJob(await api.getIngestionJob(job.id));
      } catch {
        // A lost poll is not a lost request; the next tick retries.
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [job]);

  // When the request finishes, refresh what the page shows.
  const lastReloaded = useRef<string | null>(null);
  const { reload: reloadObservations } = observations;
  const { reload: reloadAlerts } = farmAlerts;
  useEffect(() => {
    if (!job) return;
    if (
      (job.status === "succeeded" || job.status === "partial") &&
      lastReloaded.current !== job.id
    ) {
      lastReloaded.current = job.id;
      reloadObservations();
      reloadAlerts();
    }
  }, [job, reloadObservations, reloadAlerts]);

  async function requestIngestion(kind: "power" | "firms") {
    setBusy(kind);
    setJobError(null);
    try {
      const created =
        kind === "power"
          ? await api.requestPowerIngestion({
              field_id: fieldId,
              start_date: startDate,
              end_date: endDate,
            })
          : await api.requestFirmsIngestion({
              field_id: fieldId,
              start_date: startDate,
              end_date: endDate,
            });
      setJob(created);
    } catch (cause) {
      setJobError(cause instanceof Error ? cause.message : "The request failed.");
    } finally {
      setBusy(null);
    }
  }

  const fieldName = field.resource.kind === "ready" ? field.resource.data.name : "this field";

  return (
    <div>
      <PageHeader
        title={field.resource.kind === "ready" ? field.resource.data.name : "Field"}
        lede={
          field.resource.kind === "ready"
            ? `${field.resource.data.area} ${field.resource.data.area_unit} · ${field.resource.data.centroid.latitude.toFixed(2)}, ${field.resource.data.centroid.longitude.toFixed(2)}`
            : undefined
        }
      />

      <section aria-label="Fire alerts for this field" className="mb-10">
        <h2 className="mb-3 flex items-center gap-2 font-display text-xl tracking-tight">
          <Flame aria-hidden="true" className="size-4 text-primary" />
          Fire alerts for this field
        </h2>
        {farmAlerts.resource.kind === "loading" && <ListSkeleton rows={2} />}
        {farmAlerts.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {farmAlerts.resource.message}
          </p>
        )}
        {farmAlerts.resource.kind === "ready" && fieldAlerts.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No fire alerts for this field. One appears if a satellite sees a heat spot within 25 km
            of it.
          </p>
        )}
        {fieldAlerts.length > 0 && (
          <div className="flex flex-col gap-2">
            {fieldAlerts.map((alert) => (
              <div
                key={alert.id}
                className="animate-fade-up flex flex-col gap-1 rounded-md border border-border bg-card px-4 py-3"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="text-sm font-medium">
                    Heat spot {describeDistanceTo(alert.distance_m, fieldName)}
                  </p>
                  <Badge variant={alert.status === "active" ? "default" : "secondary"}>
                    {alertStatusLabel(alert.status)}
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground">
                  Seen around {formatDayNumber(alert.window_start.slice(0, 10))} ·{" "}
                  {alert.detection_count} satellite reading(s) ·{" "}
                  {confidenceSentence(alert.confidence)}
                </p>
              </div>
            ))}
            <Link
              href="/alerts"
              className="w-fit text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
            >
              Why this alert?
            </Link>
          </div>
        )}
      </section>

      <section aria-label="Weather for this field" className="mb-10">
        <h2 className="mb-3 flex items-center gap-2 font-display text-xl tracking-tight">
          <CloudSun aria-hidden="true" className="size-4 text-primary" />
          Weather for this field
        </h2>
        {observations.resource.kind === "loading" && <ListSkeleton rows={5} />}
        {observations.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {observations.resource.message}
          </p>
        )}
        {observations.resource.kind === "ready" && observations.resource.data.items.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No weather yet. Use &ldquo;Get fresh data for this field&rdquo; below to ask NASA.
          </p>
        )}
        {observations.resource.kind === "ready" &&
          observations.resource.data.items.length > 0 && (
            <WeatherDays observations={observations.resource.data.items} />
          )}
        <p className="mt-3 text-xs text-muted-foreground">
          Daily values from NASA&apos;s weather model for the area around this field (about 50 km).
          NASA usually publishes them 2 to 3 days after the day itself, so the most recent days may
          still be empty.
        </p>
      </section>

      <section aria-label="Get fresh data for this field" className="mb-10 max-w-xl">
        <h2 className="mb-1 flex items-center gap-2 font-display text-xl tracking-tight">
          <Satellite aria-hidden="true" className="size-4 text-primary" />
          Get fresh data for this field
        </h2>
        <p className="mb-4 text-sm text-muted-foreground">
          Pick the dates, then ask NASA for the readings. It is free and runs in the background;
          the results appear on this page when they are ready.
        </p>
        <div className="mb-4 flex gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="start-date">From</Label>
            <Input
              id="start-date"
              type="date"
              value={startDate}
              max={endDate}
              onChange={(event) => setStartDate(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="end-date">To</Label>
            <Input
              id="end-date"
              type="date"
              value={endDate}
              min={startDate}
              onChange={(event) => setEndDate(event.target.value)}
            />
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          <Button variant="outline" onClick={() => requestIngestion("power")} disabled={busy !== null}>
            {busy === "power" ? "Asking NASA…" : "Get weather"}
          </Button>
          <Button variant="outline" onClick={() => requestIngestion("firms")} disabled={busy !== null}>
            {busy === "firms" ? "Asking NASA…" : "Get fire data"}
          </Button>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Weather is usually ready 2 to 3 days after the date. Fire data is usually ready within a
          few hours.
        </p>
        {jobError && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {jobError}
          </p>
        )}
        {job && (
          <div className="animate-fade-up mt-4 rounded-md border border-border bg-card px-4 py-3">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              {providerLabel(job.provider)} request
              <Badge variant={job.status === "succeeded" ? "default" : "secondary"}>
                {jobStatusLabel(job.status)}
              </Badge>
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Try {job.attempt_count} of {job.max_attempts} · asked{" "}
              {formatDateTimePlain(job.started_at)}
            </p>
            {!TERMINAL.has(job.status) && (
              <p className="mt-1 text-xs text-muted-foreground">
                You can leave this page and come back later; the result will be saved here.
              </p>
            )}
          </div>
        )}
      </section>

      {field.resource.kind === "ready" && (
        <Link
          href={`/farms/${field.resource.data.farm_id}`}
          className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          Back to the farm
        </Link>
      )}
    </div>
  );
}
