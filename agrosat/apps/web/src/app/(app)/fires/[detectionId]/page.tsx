"use client";

/**
 * One detection, with the provenance that makes it auditable: which request
 * produced it, when, from which product — with the MAP_KEY already redacted
 * by the backend before it was stored.
 */
import { useParams } from "next/navigation";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import {
  confidenceClasses,
  confidenceLabel,
  formatNumber,
  formatUtc,
} from "@/lib/format";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Skeleton } from "@/components/ui/skeleton";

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
  const facts: Array<[string, string]> = [
    ["Satellite", detection.satellite],
    ["Instrument", detection.instrument],
    ["Product", detection.product_code],
    ["Collection", detection.collection],
    ["Acquired", formatUtc(detection.acquired_at)],
    ["Ingested", formatUtc(detection.ingested_at)],
    ["Brightness", detection.brightness === null ? "—" : `${formatNumber(detection.brightness, 2)} K`],
    ["FRP", detection.frp === null ? "—" : `${formatNumber(detection.frp, 2)} MW`],
    ["Day / night", detection.day_night ?? "—"],
    ["Source id", detection.source_id],
  ];

  return (
    <div>
      <PageHeader
        title={`${detection.latitude.toFixed(4)}, ${detection.longitude.toFixed(4)}`}
        lede="One pixel classified as fire. Coordinates are the pixel centre in WGS84."
      />

      <section className="mb-10 max-w-xl">
        <span
          className={`mb-4 inline-block rounded-full px-2.5 py-1 text-xs ${confidenceClasses(detection.confidence)}`}
        >
          Confidence: {confidenceLabel(detection.confidence)}
          {detection.confidence_raw ? ` (raw “${detection.confidence_raw}”)` : ""}
        </span>
        <dl className="text-sm">
          {facts.map(([label, value]) => (
            <div
              key={label}
              className="flex items-baseline justify-between border-b border-border/60 py-2"
            >
              <dt className="text-muted-foreground">{label}</dt>
              <dd className={label === "Source id" ? "font-mono text-xs" : "tabular-nums"}>
                {value}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-label="Provenance" className="max-w-xl">
        <h2 className="mb-2 font-display text-xl tracking-tight">Provenance</h2>
        <pre className="overflow-x-auto rounded-md border border-border bg-card p-4 font-mono text-xs leading-relaxed">
          {JSON.stringify(detection.provenance, null, 2)}
        </pre>
      </section>
    </div>
  );
}
