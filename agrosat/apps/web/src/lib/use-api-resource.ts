"use client";

/**
 * One small state machine for read-on-mount API resources, so pages stay
 * about content instead of fetching boilerplate. Errors surface verbatim:
 * the UI never pretends a failed request succeeded.
 */
import { useCallback, useEffect, useState } from "react";

export type Resource<T> =
  | { kind: "loading" }
  | { kind: "ready"; data: T }
  | { kind: "error"; message: string };

export function useApiResource<T>(fetcher: () => Promise<T>, deps: unknown[]): {
  resource: Resource<T>;
  reload: () => void;
} {
  const [resource, setResource] = useState<Resource<T>>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setResource({ kind: "loading" });
    fetcher().then(
      (data) => {
        if (!cancelled) setResource({ kind: "ready", data });
      },
      (error: unknown) => {
        if (!cancelled) {
          setResource({
            kind: "error",
            message: error instanceof Error ? error.message : "The request failed.",
          });
        }
      },
    );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);
  return { resource, reload };
}
