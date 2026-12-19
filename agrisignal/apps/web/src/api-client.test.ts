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

  it("sends the bearer token when one is configured", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(200, { items: [], total: 0, limit: 50, offset: 0 }));
    const client = new ApiClient({
      baseUrl: "http://api.test",
      fetchImpl,
      getToken: () => "token-abc",
    });

    await client.listFarms({ limit: 50 });
    const init = fetchImpl.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers.authorization).toBe("Bearer token-abc");
  });

  it("omits the authorization header when no token is configured", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(200, { items: [], total: 0, limit: 50, offset: 0 }));
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    await client.listFarms();
    const init = fetchImpl.mock.calls[0][1] as RequestInit;
    expect(init.headers).toBeUndefined();
  });

  it("builds list paths and pagination queries", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(200, { items: [], total: 0, limit: 10, offset: 20 }));
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    await client.listFireAlerts({ status: "active", limit: 10, offset: 20 });
    expect(fetchImpl.mock.calls[0][0]).toBe(
      "http://api.test/api/v1/fire-alerts?status=active&limit=10&offset=20",
    );
  });

  it("expands a fire bounding box into query parameters", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(200, { items: [], total: 0, limit: 50, offset: 0 }));
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    await client.listFires({ bbox: [77.0, 19.0, 78.0, 20.0], min_confidence: "high" });
    expect(fetchImpl.mock.calls[0][0]).toBe(
      "http://api.test/api/v1/fires?min_confidence=high&west=77&south=19&east=78&north=20",
    );
  });

  it("posts ingestion requests to the right endpoints", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(202, { id: "job-1", status: "queued" }));
    const client = new ApiClient({ baseUrl: "http://api.test", fetchImpl });

    await client.requestFirmsIngestion({
      field_id: "f-1",
      start_date: "2026-12-13",
      end_date: "2026-12-13",
    });
    const [url, init] = fetchImpl.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://api.test/api/v1/ingestion/firms");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toMatchObject({ field_id: "f-1" });
  });
});
