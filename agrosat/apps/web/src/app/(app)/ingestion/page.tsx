"use client";

/**
 * Data intake: request NASA POWER weather or FIRMS fire data for any field,
 * then follow the background job's attempts until it settles.
 */
import { useEffect, useState } from "react";

import type { IngestionJobDetailResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { formatUtc } from "@/lib/format";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const TERMINAL = new Set(["succeeded", "failed", "exhausted", "dead"]);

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

  // Poll the job while it is still moving; stop when it settles.
  useEffect(() => {
    if (!job || TERMINAL.has(job.status)) return;
    const timer = setInterval(async () => {
      try {
        setJob(await api.getIngestionJob(job.id));
      } catch {
        // A lost poll is not a lost job; the next tick retries.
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
          ? await api.requestPowerIngestion({ field_id: fieldId, start_date: startDate, end_date: endDate })
          : await api.requestFirmsIngestion({ field_id: fieldId, start_date: startDate, end_date: endDate });
      setJob({ ...created, attempts: [] });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The request failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Data intake"
        lede="Two free NASA services, one queue. Weather for the water ledger, fire pixels for the watch."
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
              {fields.resource.kind === "ready" && fields.resource.data &&
                fields.resource.data.items.map((field) => (
                  <option key={field.id} value={field.id}>
                    {field.name}
                  </option>
                ))}
            </select>
          </div>
          <div className="flex gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ingest-start">From</Label>
              <Input
                id="ingest-start"
                type="date"
                value={startDate}
                max={endDate}
                onChange={(event) => setStartDate(event.target.value)}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ingest-end">To</Label>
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

        <div className="flex gap-3">
          <Button onClick={() => submit("power")} disabled={busy}>
            {busy ? "Requesting…" : "Fetch weather (POWER)"}
          </Button>
          <Button variant="outline" onClick={() => submit("firms")} disabled={busy}>
            {busy ? "Requesting…" : "Fetch fire data (FIRMS)"}
          </Button>
        </div>
        {error && (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        )}
      </section>

      {job && (
        <section aria-label="Job status" className="animate-fade-up mt-10 max-w-xl">
          <h2 className="mb-2 font-display text-xl tracking-tight">Job</h2>
          <p className="text-sm">
            <span className="font-mono text-xs">{job.id}</span>{" "}
            <Badge variant={job.status === "succeeded" ? "default" : "secondary"}>
              {job.status}
            </Badge>
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {job.provider} · {job.job_type} · attempts {job.attempt_count}/{job.max_attempts} ·
            started {formatUtc(job.started_at)}
          </p>
          {!TERMINAL.has(job.status) && (
            <p className="mt-1 text-xs text-muted-foreground">Waiting for the worker…</p>
          )}
          {job.attempts.length > 0 && (
            <dl className="mt-4 text-sm">
              {job.attempts.map((attempt) => (
                <div
                  key={attempt.id}
                  className="flex items-baseline justify-between border-b border-border/60 py-2"
                >
                  <dt className="text-muted-foreground">
                    Attempt {attempt.attempt_number} at {formatUtc(attempt.started_at)}
                  </dt>
                  <dd className="tabular-nums">
                    {attempt.error_message ?? `${attempt.records_written} record(s)`}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {job.status === "failed" && job.error_detail && (
            <pre className="mt-4 overflow-x-auto rounded-md border border-border bg-card p-4 font-mono text-xs">
              {JSON.stringify(job.error_detail, null, 2)}
            </pre>
          )}
        </section>
      )}
    </div>
  );
}
