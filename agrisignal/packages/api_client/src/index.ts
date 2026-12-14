/**
 * @agrisignal/api-client — typed HTTP client for the AgriSignal API.
 *
 * Milestone 1 ships a small hand-written client covering the endpoints that
 * exist today (`/api/v1/health/*`). As the API surface grows this package
 * will be generated from the backend OpenAPI schema; see docs/API.md.
 *
 * Conventions (docs/API.md): JSON bodies, snake_case keys, ISO-8601 UTC
 * timestamps, and error responses shaped as
 * `{ error: { code, message, details?, request_id? } }`.
 */

export interface ApiClientOptions {
  /** API origin, e.g. "http://localhost:8000". Trailing slashes are trimmed. */
  baseUrl?: string;
  /** Injectable fetch implementation (tests, server runtimes). */
  fetchImpl?: typeof fetch;
}

/** Error raised for any non-2xx API response or network failure. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export interface HealthResponse {
  status: "ok";
  app: string;
  version: string;
  /** ISO-8601 UTC timestamp. */
  time: string;
}

export interface ReadinessComponent {
  status: "ok" | "degraded" | "not_configured";
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ok" | "degraded";
  version: string;
  components: Record<string, ReadinessComponent>;
}

function defaultBaseUrl(): string {
  if (
    typeof process !== "undefined" &&
    typeof process.env?.NEXT_PUBLIC_API_BASE_URL === "string" &&
    process.env.NEXT_PUBLIC_API_BASE_URL.length > 0
  ) {
    return process.env.NEXT_PUBLIC_API_BASE_URL;
  }
  return "http://localhost:8000";
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? defaultBaseUrl()).replace(/\/+$/, "");
    this.fetchImpl = options.fetchImpl ?? fetch.bind(globalThis);
  }

  async health(): Promise<HealthResponse> {
    return this.get<HealthResponse>("/api/v1/health/live");
  }

  async readiness(): Promise<ReadinessResponse> {
    return this.get<ReadinessResponse>("/api/v1/health/ready");
  }

  async get<T>(path: string): Promise<T> {
    return this.request<T>("GET", path);
  }

  async post<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>("POST", path, body);
  }

  private async request<T>(method: string, path: string, body?: unknown): Promise<T> {
    let response: Response;
    try {
      response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers: body === undefined ? undefined : { "content-type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (cause) {
      throw new ApiError(0, "network_error", `Request to ${path} failed: network unreachable`, {
        cause: String(cause),
      });
    }

    if (!response.ok) {
      const message = await this.errorMessage(response);
      throw new ApiError(response.status, `http_${response.status}`, message);
    }
    return (await response.json()) as T;
  }

  private async errorMessage(response: Response): Promise<string> {
    try {
      const payload = (await response.json()) as { error?: { message?: string } };
      if (typeof payload?.error?.message === "string") {
        return payload.error.message;
      }
    } catch {
      // Fall through to the generic message.
    }
    return `Request failed with status ${response.status}`;
  }
}
