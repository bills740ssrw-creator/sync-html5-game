"use client";

/**
 * Fire-proximity alerts, written for a person: which field, how close, how
 * old, how sure. The honesty rule stays: an alert says a heat spot was seen
 * near a field, nothing more.
 */
import { useState } from "react";

import type { FireAlertResponse } from "@agrosat/api-client";

import { api, loadFieldDirectory } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import {
  alertStatusLabel,
  confidenceSentence,
  describeDistanceTo,
  formatDayNumber,
} from "@/lib/plain-language";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";

type StatusFilter = "" | "active" | "expired" | "acknowledged";

const STATUS_FILTERS: ReadonlyArray<{ value: StatusFilter; label: string }> = [
  { value: "", label: "All" },
  { value: "active", label: "Active" },
  { value: "expired", label: "Expired" },
  { value: "acknowledged", label: "Acknowledged" },
];

export default function AlertsPage() {
  const [status, setStatus] = useState<StatusFilter>("");
  const { resource } = useApiResource(
    () => api.listFireAlerts({ limit: 50, status: status || undefined }),
    [status],
  );
  const directory = useApiResource(loadFieldDirectory, []);
  const fieldNames = directory.resource.kind === "ready" ? directory.resource.data : null;

  return (
    <div>
      <PageHeader
        title="Alerts"
        lede="A warning appears when a satellite sees a heat spot close to one of your fields. A heat spot is not a confirmed fire, so check before you act."
      />

      <div className="mb-6 flex flex-wrap items-center gap-2">
        {STATUS_FILTERS.map(({ value, label }) => (
          <button
            key={value || "all"}
            type="button"
            onClick={() => setStatus(value)}
            className={`rounded-full border px-3 py-1 text-sm transition-colors ${
              status === value
                ? "border-foreground bg-secondary font-medium"
                : "border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {resource.kind === "loading" && <ListSkeleton rows={4} />}
      {resource.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {resource.message}
        </p>
      )}
      {resource.kind === "ready" && resource.data.items.length === 0 && (
        <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
          No alerts here. When a satellite sees a heat spot close to one of your fields, it will
          appear here.
        </p>
      )}
      {resource.kind === "ready" &&
        resource.data.items.map((alert: FireAlertResponse, index) => {
          const place = fieldNames?.get(alert.field_id);
          const target = place?.fieldName ?? "your field";
          return (
            <article
              key={alert.id}
              className="animate-fade-up border-b border-border py-4"
              style={{ animationDelay: `${index * 50}ms` }}
            >
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-sm font-medium">
                  Heat spot {describeDistanceTo(alert.distance_m, target)}
                </p>
                <Badge variant={alert.status === "active" ? "default" : "secondary"}>
                  {alertStatusLabel(alert.status)}
                </Badge>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Seen around {formatDayNumber(alert.window_start.slice(0, 10))} ·{" "}
                {alert.detection_count} satellite reading(s) ·{" "}
                {confidenceSentence(alert.confidence)}
                {place ? ` · Farm: ${place.farmName}` : ""}
              </p>
            </article>
          );
        })}
    </div>
  );
}
