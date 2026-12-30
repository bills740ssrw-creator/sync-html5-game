"use client";

/**
 * Fire-proximity alerts. The wording here carries the project's integrity
 * rules: an alert says a detection was near a field, nothing more.
 */
import { useState } from "react";

import type { FireAlertResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { confidenceLabel, formatDistance, formatUtc } from "@/lib/format";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";

type StatusFilter = "" | "active" | "expired" | "acknowledged";

export default function AlertsPage() {
  const [status, setStatus] = useState<StatusFilter>("");
  const { resource } = useApiResource(
    () => api.listFireAlerts({ limit: 50, status: status || undefined }),
    [status],
  );

  return (
    <div>
      <PageHeader
        title="Alerts"
        lede="An alert records that a satellite saw fire within 25 km of a field. It does not say the field is burning."
      />

      <div className="mb-6 flex items-center gap-2">
        {(["", "active", "expired", "acknowledged"] as const).map((value) => (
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
            {value === "" ? "All" : value}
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
        <p className="text-sm text-muted-foreground">
          No alerts under this filter. Alerts are created when ingested fire data falls within
          the threshold of one of your fields.
        </p>
      )}
      {resource.kind === "ready" &&
        resource.data.items.map((alert: FireAlertResponse, index) => (
          <article
            key={alert.id}
            className="animate-fade-up border-b border-border py-4"
            style={{ animationDelay: `${index * 50}ms` }}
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
                    <span className="font-display text-lg tabular-nums">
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
              {alert.detection_count} observation(s) in the window · nearest seen{" "}
              {formatUtc(alert.window_end)} · confidence{" "}
              {confidenceLabel(alert.confidence).toLowerCase()} · threshold{" "}
              {formatDistance(alert.threshold_m)}
            </p>
          </article>
        ))}
    </div>
  );
}
