"use client";

import { useEffect, useState } from "react";

import { ApiClient } from "@agrosat/api-client";

type Status =
  | { kind: "loading" }
  | { kind: "online"; version: string }
  | { kind: "degraded"; detail: string }
  | { kind: "offline" };

const POLL_INTERVAL_MS = 60_000;

/**
 * Live readiness probe for the AgroSat API, rendered as a compact status
 * pill. It reports honest state — including "offline" and "degraded" —
 * because a foundation page that fakes connectivity would violate the
 * project's integrity rules.
 */
export function ApiStatus() {
  const [status, setStatus] = useState<Status>({ kind: "loading" });

  useEffect(() => {
    const client = new ApiClient();
    let cancelled = false;

    async function probe() {
      try {
        const readiness = await client.readiness();
        if (cancelled) return;
        if (readiness.status === "ok") {
          setStatus({ kind: "online", version: readiness.version });
        } else {
          const parts = Object.entries(readiness.components)
            .filter(([, component]) => component.status !== "ok")
            .map(([name, component]) => `${name}: ${component.status}`);
          setStatus({ kind: "degraded", detail: parts.join(", ") || "degraded" });
        }
      } catch {
        if (!cancelled) setStatus({ kind: "offline" });
      }
    }

    void probe();
    const timer = setInterval(probe, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  const tone =
    status.kind === "online"
      ? "bg-primary"
      : status.kind === "degraded"
        ? "bg-chart-2"
        : "bg-destructive";

  const label =
    status.kind === "loading"
      ? "Checking API"
      : status.kind === "online"
        ? "API online"
        : status.kind === "degraded"
          ? "API degraded"
          : "API offline";

  const title =
    status.kind === "online"
      ? `API v${status.version}, database ok`
      : status.kind === "degraded"
        ? status.detail
        : status.kind === "offline"
          ? "The API is not reachable right now."
          : "Checking the API…";

  return (
    <span
      title={title}
      className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-xs text-muted-foreground"
    >
      <span className="relative flex size-1.5" aria-hidden="true">
        {status.kind === "online" && (
          <span className={`absolute inline-flex size-full animate-ping rounded-full ${tone} opacity-60`} />
        )}
        <span
          className={`relative inline-flex size-1.5 rounded-full ${tone} ${
            status.kind === "loading" ? "animate-soft-pulse" : ""
          }`}
        />
      </span>
      <span>{label}</span>
    </span>
  );
}
