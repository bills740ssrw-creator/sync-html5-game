"use client";

/**
 * One heat spot, explained in everyday words. The technical record stays
 * available under "Technical details" for auditability.
 */
import { useParams } from "next/navigation";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { formatNumber } from "@/lib/format";
import {
  confidenceSentence,
  describeSatellite,
  fireProductLabel,
  formatDateTimePlain,
  relativeDayLabel,
} from "@/lib/plain-language";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Skeleton } from "@/components/ui/skeleton";

function dayOrNight(value: string | null): string {
  if (value === "D") return "Daytime pass";
  if (value === "N") return "Night-time pass";
  return "Not reported";
}

export default function FireDetailPage() {
  const params = useParams<{ detectionId: string }>();
  const detectionId = params.detectionId;
  const { resource } = useApiResource(() => api.getFireDetection(detectionId), [detectionId]);

  if (resource.kind === "loading") {
    return (
      <div role="status" aria-live="polite">
        <span className="sr-only">Loading…</span>
        <Skeleton className="h-10 w-64" />
        <ListSkeleton rows={6} />
      </div>
    );
  }
  if (resource.kind === "error") {
    return (
      <p role="alert" className="text-sm text-destructive">
        {resource.message}
      </p>
    );
  }

  const detection = resource.data;
  const when = formatDateTimePlain(detection.acquired_at);
  const facts: Array<[string, string]> = [
    ["Where", `${detection.latitude.toFixed(4)}, ${detection.longitude.toFixed(4)}`],
    ["When", `${when} (${relativeDayLabel(detection.acquired_at)})`],
    ["How sure", confidenceSentence(detection.confidence)],
    ["Heat power", detection.frp === null ? "Not reported" : `${formatNumber(detection.frp, 1)} MW`],
    ["Seen by", `${describeSatellite(detection.satellite)} satellite`],
    ["Day or night", dayOrNight(detection.day_night)],
  ];

  const technical: Array<[string, string]> = [
    ["Satellite code", detection.satellite],
    ["Instrument", detection.instrument],
    ["Data product", `${fireProductLabel(detection.product_code)} (${detection.product_code})`],
    ["Collection", detection.collection],
    [
      "Brightness",
      detection.brightness === null ? "Not reported" : `${formatNumber(detection.brightness, 2)} K`,
    ],
    ["Recorded at", formatDateTimePlain(detection.ingested_at)],
    ["Source id", detection.source_id],
  ];

  return (
    <div>
      <PageHeader
        title="Heat spot"
        lede={`A satellite saw fire-like heat here on ${when} (${relativeDayLabel(detection.acquired_at)}).`}
      />

      <section className="mb-10 max-w-xl">
        <div className="rounded-md border border-border bg-card px-4 py-4 text-sm">
          <h2 className="font-medium">What this means</h2>
          <p className="mt-1 text-muted-foreground">
            This is one satellite picture element (a pixel) that looked like fire. It does not
            confirm a fire on the ground, and it does not mean any field is burning. Treat it as a
            reason to check.
          </p>
        </div>

        <dl className="mt-6 text-sm">
          {facts.map(([label, value]) => (
            <div
              key={label}
              className="flex items-baseline justify-between gap-6 border-b border-border/60 py-2"
            >
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="text-right tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-label="Technical details" className="max-w-xl">
        <details className="rounded-md border border-border bg-card px-4 py-3 text-sm">
          <summary className="cursor-pointer font-medium">Technical details (for records)</summary>
          <dl className="mt-3">
            {technical.map(([label, value]) => (
              <div
                key={label}
                className="flex items-baseline justify-between gap-6 border-b border-border/60 py-2 text-xs"
              >
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="break-all text-right font-mono">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-xs text-muted-foreground">Raw provenance record:</p>
          <pre className="mt-1 overflow-x-auto rounded-md border border-border bg-background p-3 font-mono text-[11px] leading-relaxed">
            {JSON.stringify(detection.provenance, null, 2)}
          </pre>
        </details>
      </section>
    </div>
  );
}
