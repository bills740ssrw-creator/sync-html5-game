"use client";

import { useEffect, useState } from "react";

import { ApiClient, ApiError, type ReadinessResponse } from "@agrisignal/api-client";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

type Status =
  | { kind: "loading" }
  | { kind: "reachable"; readiness: ReadinessResponse }
  | { kind: "unreachable"; message: string };

/**
 * Live readiness probe for the AgriSignal API.
 *
 * Shows honest state — including "unreachable" — because a foundation page
 * that fakes connectivity would violate the project's integrity rules.
 */
export function ApiStatus() {
  const [status, setStatus] = useState<Status>({ kind: "loading" });

  useEffect(() => {
    const client = new ApiClient();
    let cancelled = false;

    client
      .readiness()
      .then((readiness) => {
        if (!cancelled) setStatus({ kind: "reachable", readiness });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        const message =
          error instanceof ApiError
            ? `API responded with ${error.status}`
            : "API is not reachable";
        setStatus({ kind: "unreachable", message });
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          API readiness
          {status.kind === "loading" && <Badge variant="secondary">checking…</Badge>}
          {status.kind === "reachable" && (
            <Badge
              variant={status.readiness.status === "ok" ? "default" : "secondary"}
            >
              {status.readiness.status}
            </Badge>
          )}
          {status.kind === "unreachable" && <Badge variant="outline">offline</Badge>}
        </CardTitle>
        <CardDescription>
          Endpoint: <code className="font-mono text-xs">/api/v1/health/ready</code>
          {" — "}
          start the API with <code className="font-mono text-xs">uvicorn app.main:app</code>.
        </CardDescription>
      </CardHeader>
      <CardContent className="text-sm">
        {status.kind === "loading" && <p className="text-muted-foreground">Checking…</p>}
        {status.kind === "reachable" && (
          <ul className="space-y-1">
            <li>
              API version: <span className="font-mono">{status.readiness.version}</span>
            </li>
            {Object.entries(status.readiness.components).map(([name, component]) => (
              <li key={name}>
                {name}: <span className="font-mono">{component.status}</span>
                {component.detail ? ` — ${component.detail}` : ""}
              </li>
            ))}
          </ul>
        )}
        {status.kind === "unreachable" && (
          <p className="text-muted-foreground">
            {status.message}. This is expected until the backend is started and
            does not indicate a broken frontend.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
