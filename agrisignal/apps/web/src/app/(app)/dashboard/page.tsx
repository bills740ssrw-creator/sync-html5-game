"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";

import type { FireAlertResponse, FireDetectionResponse } from "@agrisignal/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { confidenceClasses, confidenceLabel, formatDistance, formatUtc } from "@/lib/format";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

function StatRow({ label, value, href }: { label: string; value: string; href: string }) {
  return (
    <Link
      href={href}
      className="flex items-baseline justify-between border-b border-border py-3 transition-colors hover:text-primary"
    >
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="font-display text-2xl tabular-nums">{value}</span>
    </Link>
  );
}

export default function DashboardPage() {
  const farms = useApiResource(() => api.listFarms({ limit: 1 }), []);
  const alerts = useApiResource(() => api.listFireAlerts({ limit: 5 }), []);
  const fires = useApiResource(() => api.listFires({ limit: 5 }), []);

  return (
    <div>
      <PageHeader
        title="Overview"
        lede="What the satellites saw, and what it means for the fields in your ledger."
      />

      <section aria-label="Ledger" className="mb-10">
        {farms.resource.kind === "ready" && (
          <StatRow
            label="Farms"
            value={String(farms.resource.data.total)}
            href="/farms"
          />
        )}
        {alerts.resource.kind === "ready" && (
          <StatRow
            label="Active fire-proximity alerts"
            value={String(
              alerts.resource.data.items.filter((alert) => alert.status === "active").length,
            )}
            href="/alerts"
          />
        )}
        {fires.resource.kind === "ready" && (
          <StatRow
            label="Fire pixels in the latest ingestions"
            value={String(fires.resource.data.total)}
            href="/fires"
          />
        )}
        {(farms.resource.kind === "error" ||
          alerts.resource.kind === "error" ||
          fires.resource.kind === "error") && (
          <p role="alert" className="text-sm text-destructive">
            The API could not be reached. Start the backend, then reload.
          </p>
        )}
      </section>

      <section aria-label="Latest alerts" className="mb-10">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-medium">Latest alerts</h2>
          <Button asChild variant="ghost" size="sm">
            <Link href="/alerts">
              All alerts <ArrowRight aria-hidden className="size-4" />
            </Link>
          </Button>
        </div>
        {alerts.resource.kind === "ready" && alerts.resource.data.items.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Nothing yet. Alerts appear after fire data is ingested near one of your fields.
          </p>
        )}
        {alerts.resource.kind === "ready" &&
          alerts.resource.data.items.slice(0, 3).map((alert: FireAlertResponse) => (
            <div key={alert.id} className="border-b border-border py-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-sm">
                  Fire pixel{" "}
                  <span className="font-medium tabular-nums">
                    {formatDistance(alert.distance_m)}
                  </span>{" "}
                  from a field
                </p>
                <Badge variant={alert.status === "active" ? "default" : "secondary"}>
                  {alert.status}
                </Badge>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {alert.detection_count} observation(s) · seen {formatUtc(alert.window_end)} ·
                confidence {confidenceLabel(alert.confidence).toLowerCase()}
              </p>
            </div>
          ))}
      </section>

      <section aria-label="Latest detections">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-medium">Latest fire pixels</h2>
          <Button asChild variant="ghost" size="sm">
            <Link href="/fires">
              Fire watch <ArrowRight aria-hidden className="size-4" />
            </Link>
          </Button>
        </div>
        {fires.resource.kind === "ready" && fires.resource.data.items.length === 0 && (
          <p className="text-sm text-muted-foreground">
            No detections stored yet. Request an ingestion from a field page or Data intake.
          </p>
        )}
        {fires.resource.kind === "ready" &&
          fires.resource.data.items.slice(0, 4).map((detection: FireDetectionResponse) => (
            <div key={detection.id} className="border-b border-border py-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="font-mono text-sm tabular-nums">
                  {detection.latitude.toFixed(4)}, {detection.longitude.toFixed(4)}
                </p>
                <span
                  className={`rounded-full px-2 py-0.5 text-xs ${confidenceClasses(detection.confidence)}`}
                >
                  {confidenceLabel(detection.confidence)}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {detection.satellite} · {detection.product_code} · seen{" "}
                {formatUtc(detection.acquired_at)}
              </p>
            </div>
          ))}
        <p className="mt-4 text-xs text-muted-foreground">
          A detection is a satellite pixel classified as fire. It is not a verified fire on
          the ground.
        </p>
      </section>
    </div>
  );
}
