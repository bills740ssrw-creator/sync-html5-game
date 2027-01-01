"use client";

/**
 * Get fresh data: ask NASA POWER for weather or NASA FIRMS for fire readings
 * for one field, then follow the background request in plain words.
 */
import { useEffect, useState } from "react";
import Link from "next/link";

import type { IngestionJobDetailResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import {
  attemptStatusLabel,
  formatDateTimePlain,
  jobStatusLabel,
  providerLabel,
} from "@/lib/plain-language";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const TERMINAL = new Set(["succeeded", "partial", "exhausted", "dead"]);

function isoDaysAgo(days: number): string {
  return new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);
}

export default function IngestionPage() {
  const farms = useApiResource(() => api.listFarms({ limit: 50 }), []);
  const [farmId, setFarmId] = useState("");
  const fields = useApiResource(
    () => (farmId ? api.listFields(farmId, { limit: 50 }) : Promise.resolve(null)),
    [farmId],
  );
  const [fieldId, setFieldId] = useState("");
  const [startDate, setStartDate] = useState(isoDaysAgo(7));
  const [endDate, setEndDate] = useState(isoDaysAgo(1));
  const [job, setJob] = useState<IngestionJobDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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

  async function submit(kind: "power" | "firms") {
    setError(null);
    if (!fieldId) {
      setError("Choose a field first.");
      return;
    }
    setBusy(true);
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
      setJob({ ...created, attempts: [] });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  const selectedFieldName =
    fields.resource.kind === "ready" && fields.resource.data
      ? (fields.resource.data.items.find((field) => field.id === fieldId)?.name ?? null)
      : null;

  return (
    <div>
      <PageHeader
        title="Get fresh data"
        lede="Ask NASA for weather or fire readings for one of your fields. It is free, and the request runs in the background."
      />

      <section className="max-w-xl">
        <div className="mb-4 flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="farm">Farm</Label>
            <select
              id="farm"
              value={farmId}
              onChange={(event) => {
                setFarmId(event.target.value);
                setFieldId("");
              }}
              className="h-9 rounded-md border border-input bg-card px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
            >
              <option value="">Choose a farm…</option>
              {farms.resource.kind === "ready" &&
                farms.resource.data.items.map((farm) => (
                  <option key={farm.id} value={farm.id}>
                    {farm.name}
                  </option>
                ))}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="field">Field</Label>
            <select
              id="field"
              value={fieldId}
              onChange={(event) => setFieldId(event.target.value)}
              disabled={!farmId}
              className="h-9 rounded-md border border-input bg-card px-3 text-sm disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
            >
              <option value="">Choose a field…</option>
              {fields.resource.kind === "ready" &&
                fields.resource.data &&
                fields.resource.data.items.map((field) => (
                  <option key={field.id} value={field.id}>
                    {field.name}
                  </option>
                ))}
            </select>
          </div>
          <div className="flex gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ingest-start">From date</Label>
              <Input
                id="ingest-start"
                type="date"
                value={startDate}
                max={endDate}
                onChange={(event) => setStartDate(event.target.value)}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ingest-end">To date</Label>
              <Input
                id="ingest-end"
                type="date"
                value={endDate}
                min={startDate}
                onChange={(event) => setEndDate(event.target.value)}
              />
            </div>
          </div>
        </div>

        <div className="flex flex-wrap gap-3">
          <Button onClick={() => submit("power")} disabled={busy}>
            {busy ? "Asking NASA…" : "Get weather"}
          </Button>
          <Button variant="outline" onClick={() => submit("firms")} disabled={busy}>
            {busy ? "Asking NASA…" : "Get fire data"}
          </Button>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Weather is usually ready 2 to 3 days after the date. Fire data is usually ready within a
          few hours.
        </p>
        {error && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        )}
      </section>

      {job && (
        <section aria-label="Request status" className="animate-fade-up mt-10 max-w-xl">
          <h2 className="mb-2 font-display text-xl tracking-tight">Your request</h2>
          <div className="rounded-md border border-border bg-card px-4 py-3">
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
                The request runs in the background. You can come back to the field page later to
                see the result.
              </p>
            )}
            {job.status === "succeeded" && selectedFieldName && fieldId && (
              <Link
                href={`/fields/${fieldId}`}
                className="mt-2 inline-block text-xs text-primary underline-offset-4 hover:underline"
              >
                Open {selectedFieldName}
              </Link>
            )}
          </div>

          {job.attempts.length > 0 && (
            <dl className="mt-4 text-sm">
              {job.attempts.map((attempt) => (
                <div
                  key={attempt.id}
                  className="flex items-baseline justify-between gap-4 border-b border-border/60 py-2"
                >
                  <dt className="text-muted-foreground">
                    Try {attempt.attempt_number} · {formatDateTimePlain(attempt.started_at)}
                  </dt>
                  <dd className="text-right tabular-nums">
                    {attempt.status === "succeeded"
                      ? `${attemptStatusLabel(attempt.status)} · ${attempt.records_written} reading(s) saved`
                      : attemptStatusLabel(attempt.status)}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {job.status === "failed" && job.error_detail && (
            <details className="mt-4 text-xs">
              <summary className="cursor-pointer text-muted-foreground">
                Technical details of the failed try
              </summary>
              <pre className="mt-2 overflow-x-auto rounded-md border border-border bg-card p-4 font-mono text-xs">
                {JSON.stringify(job.error_detail, null, 2)}
              </pre>
            </details>
          )}
        </section>
      )}
    </div>
  );
}
