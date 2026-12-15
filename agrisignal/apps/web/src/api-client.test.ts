/**
 * Tests for @agrisignal/api-client (workspace package).
 *
 * The package is consumed as TypeScript source by the web app, so its tests
 * run inside the web Vitest project — no separate build or test deps needed.
 * All HTTP behaviour is exercised through an injected `fetchImpl`.
 */
import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiError } from "@agrisignal/api-client";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("ApiClient", () => {
  it("returns parsed JSON for successful responses", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse(200, { status: "ok", app: "AgriSignal API", version: "0.1.0", time: "t" })
    );
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    await expect(client.health()).resolves.toMatchObject({ status: "ok" });
    expect(fetchImpl).toHaveBeenCalledWith(
      "http://api.test/api/v1/health/live",
      expect.objectContaining({ method: "GET" })
    );
  });

  it("passes a timeout signal to the underlying fetch", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(200, { status: "ok" }));
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl, timeoutMs: 1234 });

    await client.health();
    const init = fetchImpl.mock.calls[0][1] as RequestInit;
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("maps server error envelopes to ApiError.code and details", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      jsonResponse(404, {
        error: {
          code: "parcel_not_found",
          message: "No parcel with id 'x'.",
          details: { parcel_id: "x" },
        },
      })
    );
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    const error = await client.readiness().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(404);
    expect(apiError.code).toBe("parcel_not_found");
    expect(apiError.message).toBe("No parcel with id 'x'.");
    expect(apiError.details).toEqual({ parcel_id: "x" });
  });

  it("falls back to http_<status> codes for non-envelope errors", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      new Response("<html>gateway error</html>", { status: 502 })
    );
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    const error = (await client.health().catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("http_502");
    expect(error.message).toContain("502");
  });

  it("maps network failures to network_error with status 0", async () => {
    const fetchImpl = vi.fn().mockRejectedValue(new TypeError("fetch failed"));
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    const error = (await client.health().catch((e: unknown) => e)) as ApiError;
    expect(error.status).toBe(0);
    expect(error.code).toBe("network_error");
  });

  it("maps timeout rejections to the timeout code", async () => {
    const timeoutLike = Object.assign(new Error("aborted"), { name: "TimeoutError" });
    const fetchImpl = vi.fn().mockRejectedValue(timeoutLike);
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    const error = (await client.health().catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("timeout");
    expect(error.status).toBe(0);
  });
});
