"use client";

/**
 * One field: its observations, and the two ingestion actions that feed it.
 * The weather table is deliberately plain — variable, value, unit, time —
 * like a column in a field notebook.
 */
import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";

import type { IngestionJobResponse, ObservationResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { formatNumber, formatUtc } from "@/lib/format";
import { TableSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);
}

export default function FieldDetailPage() {
  const params = useParams<{ fieldId: string }>();
  const fieldId = params.fieldId;
  const field = useApiResource(() => api.getField(fieldId), [fieldId]);
  const observations = useApiResource(
    () => api.listFieldObservations(fieldId, { limit: 50 }),
    [fieldId],
  );

  const [startDate, setStartDate] = useState(isoDaysAgo(7));
  const [endDate, setEndDate] = useState(isoDaysAgo(1));
  const [job, setJob] = useState<IngestionJobResponse | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"power" | "firms" | null>(null);

  async function requestIngestion(kind: "power" | "firms") {
    setBusy(kind);
    setJobError(null);
    try {
      const created =
        kind === "power"
          ? await api.requestPowerIngestion({ field_id: fieldId, start_date: startDate, end_date: endDate })
          : await api.requestFirmsIngestion({ field_id: fieldId, start_date: startDate, end_date: endDate });
      setJob(created);
    } catch (cause) {
      setJobError(cause instanceof Error ? cause.message : "The request failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div>
      <PageHeader
        title={field.resource.kind === "ready" ? field.resource.data.name : "Field"}
        lede={
          field.resource.kind === "ready"
            ? `${field.resource.data.area} ${field.resource.data.area_unit} · centred at ${field.resource.data.centroid.latitude.toFixed(4)}, ${field.resource.data.centroid.longitude.toFixed(4)}`
            : undefined
        }
      />

      <section aria-label="Ingest data" className="mb-10 max-w-xl">
        <h2 className="mb-1 font-display text-xl tracking-tight">Ask the satellites</h2>
        <p className="mb-4 text-sm text-muted-foreground">
          Weather comes from NASA POWER, fire pixels from NASA FIRMS. Jobs run in the
          background; their progress appears below once an attempt has been recorded.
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
        <div className="flex gap-3">
          <Button variant="outline" onClick={() => requestIngestion("power")} disabled={busy !== null}>
            {busy === "power" ? "Requesting…" : "Fetch weather"}
          </Button>
          <Button variant="outline" onClick={() => requestIngestion("firms")} disabled={busy !== null}>
            {busy === "firms" ? "Requesting…" : "Fetch fire data"}
          </Button>
        </div>
        {jobError && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {jobError}
          </p>
        )}
        {job && (
          <div className="animate-fade-up mt-4 rounded-md border border-border bg-card px-4 py-3">
            <p className="text-sm">
              Job <span className="font-mono text-xs">{job.id}</span>{" "}
              <Badge variant={job.status === "succeeded" ? "default" : "secondary"}>
                {job.status}
              </Badge>
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {job.provider} · attempts {job.attempt_count}/{job.max_attempts} · started{" "}
              {formatUtc(job.started_at)}
            </p>
          </div>
        )}
      </section>

      <section aria-label="Observations">
        <h2 className="mb-3 font-display text-xl tracking-tight">Observations</h2>
        {observations.resource.kind === "loading" && <TableSkeleton rows={5} />}
        {observations.resource.kind === "ready" &&
          observations.resource.data.items.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Nothing recorded for this field yet. Request weather above, then reload.
            </p>
          )}
        {observations.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {observations.resource.message}
          </p>
        )}
        {observations.resource.kind === "ready" && (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="py-2 pr-4 font-normal">Variable</th>
                <th className="py-2 pr-8 text-right font-normal">Value</th>
                <th className="py-2 font-normal">Observed</th>
              </tr>
            </thead>
            <tbody>
              {observations.resource.data.items.map((row: ObservationResponse) => (
                <tr key={row.id} className="border-b border-border/60">
                  <td className="py-2 pr-4">{row.variable}</td>
                  <td className="py-2 pr-8 text-right tabular-nums">
                    {formatNumber(row.value, 1)}
                    {row.unit ? ` ${row.unit}` : ""}
                  </td>
                  <td className="py-2 text-muted-foreground">{formatUtc(row.observed_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {field.resource.kind === "ready" && (
          <Link
            href={`/farms/${field.resource.data.farm_id}`}
            className="mt-6 inline-block text-sm text-muted-foreground underline-offset-4 hover:underline"
          >
            Back to the farm
          </Link>
        )}
      </section>
    </div>
  );
}
