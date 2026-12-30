"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";

import type { FireAlertResponse, FireDetectionResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { confidenceClasses, confidenceLabel, formatDistance, formatUtc } from "@/lib/format";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

function StatTile({
  label,
  value,
  href,
  delay,
}: {
  label: string;
  value: string;
  href: string;
  delay: number;
}) {
  return (
    <Link
      href={href}
      className="animate-fade-up group flex flex-col gap-1 border-b border-border py-4 transition-colors hover:border-primary/60"
      style={{ animationDelay: `${delay}ms` }}
    >
      <span className="text-xs tracking-wide text-muted-foreground uppercase">{label}</span>
      <span className="font-display text-4xl tabular-nums tracking-tight transition-colors group-hover:text-primary">
        {value}
      </span>
    </Link>
  );
}

function EmptyNote({ children }: { children: React.ReactNode }) {
  return <p className="border-b border-border/60 py-4 text-sm text-muted-foreground">{children}</p>;
}

export default function DashboardPage() {
  const farms = useApiResource(() => api.listFarms({ limit: 1 }), []);
  const alerts = useApiResource(() => api.listFireAlerts({ limit: 5 }), []);
  const fires = useApiResource(() => api.listFires({ limit: 5 }), []);

  const anyError =
    farms.resource.kind === "error" ||
    alerts.resource.kind === "error" ||
    fires.resource.kind === "error";

  return (
    <div>
      <PageHeader title="Overview" lede="What the satellites saw, and what it means for your fields." />

      <section aria-label="Ledger" className="mb-12">
        {anyError && (
          <p role="alert" className="mb-4 text-sm text-destructive">
            The API could not be reached. Try again in a moment.
          </p>
        )}
        <div className="grid gap-x-8 sm:grid-cols-3">
          {farms.resource.kind === "ready" ? (
            <StatTile label="Farms" value={String(farms.resource.data.total)} href="/farms" delay={0} />
          ) : farms.resource.kind === "loading" ? (
            <div className="py-4">
              <Skeleton className="h-3 w-16" />
              <Skeleton className="mt-3 h-9 w-12" />
            </div>
          ) : null}
          {alerts.resource.kind === "ready" ? (
            <StatTile
              label="Active alerts"
              value={String(
                alerts.resource.data.items.filter((alert) => alert.status === "active").length,
              )}
              href="/alerts"
              delay={70}
            />
          ) : alerts.resource.kind === "loading" ? (
            <div className="py-4">
              <Skeleton className="h-3 w-20" />
              <Skeleton className="mt-3 h-9 w-12" />
            </div>
          ) : null}
          {fires.resource.kind === "ready" ? (
            <StatTile
              label="Fire pixels stored"
              value={String(fires.resource.data.total)}
              href="/fires"
              delay={140}
            />
          ) : fires.resource.kind === "loading" ? (
            <div className="py-4">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="mt-3 h-9 w-12" />
            </div>
          ) : null}
        </div>
      </section>

      <div className="grid gap-10 lg:grid-cols-2">
        <section aria-label="Latest alerts">
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-display text-xl tracking-tight">Latest alerts</h2>
            <Button asChild variant="ghost" size="sm">
              <Link href="/alerts">
                All alerts <ArrowRight aria-hidden="true" className="size-4" />
              </Link>
            </Button>
          </div>
          {alerts.resource.kind === "loading" && <ListSkeleton rows={3} />}
          {alerts.resource.kind === "ready" && alerts.resource.data.items.length === 0 && (
            <EmptyNote>
              Nothing yet. Alerts appear after fire data is ingested near one of your fields.
            </EmptyNote>
          )}
          {alerts.resource.kind === "ready" &&
            alerts.resource.data.items.slice(0, 3).map((alert: FireAlertResponse, index) => (
              <div
                key={alert.id}
                className="animate-fade-up border-b border-border py-3"
                style={{ animationDelay: `${index * 60}ms` }}
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="text-sm">
                    {alert.distance_m < 1 ? (
                      <>
                        Fire pixel <span className="font-medium">inside a field</span>
                      </>
                    ) : (
                      <>
                        Fire pixel{" "}
                        <span className="font-medium tabular-nums">
                          {formatDistance(alert.distance_m)}
                        </span>{" "}
                        from a field
                      </>
                    )}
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
          <div className="mb-2 flex items-center justify-between">
            <h2 className="font-display text-xl tracking-tight">Latest fire pixels</h2>
            <Button asChild variant="ghost" size="sm">
              <Link href="/fires">
                Fire watch <ArrowRight aria-hidden="true" className="size-4" />
              </Link>
            </Button>
          </div>
          {fires.resource.kind === "loading" && <ListSkeleton rows={4} />}
          {fires.resource.kind === "ready" && fires.resource.data.items.length === 0 && (
            <EmptyNote>
              No detections stored yet. Request an ingestion from a field page or Data intake.
            </EmptyNote>
          )}
          {fires.resource.kind === "ready" &&
            fires.resource.data.items
              .slice(0, 4)
              .map((detection: FireDetectionResponse, index) => (
                <div
                  key={detection.id}
                  className="animate-fade-up border-b border-border py-3"
                  style={{ animationDelay: `${index * 60}ms` }}
                >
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
        </section>
      </div>

      <p className="mt-10 text-xs text-muted-foreground">
        A detection is a satellite pixel classified as fire. It is not a verified fire on the ground.
      </p>
    </div>
  );
}
