/**
 * @agrisignal/api-client — typed HTTP client for the AgriSignal API.
 *
 * Hand-written client covering the live `/api/v1` surface: auth, farms,
 * fields, observations, datasets, fire detections, fire alerts and
 * ingestion jobs. When the API surface stabilises this package will be
 * generated from the OpenAPI schema; see docs/API.md.
 *
 * Conventions (docs/API.md): JSON bodies, snake_case keys, ISO-8601 UTC
 * timestamps, paginated lists as `{ items, total, limit, offset }`, and
 * error responses shaped as `{ error: { code, message, details? } }`.
 */

export interface ApiClientOptions {
  /** API origin, e.g. "http://localhost:8000". Trailing slashes are trimmed. */
  baseUrl?: string;
  /** Injectable fetch implementation (tests, server runtimes). */
  fetchImpl?: typeof fetch;
  /** Per-request timeout in milliseconds (default: 15000). */
  timeoutMs?: number;
  /** Returns the bearer token to send, when the caller has one. */
  getToken?: () => string | undefined;
}

/** Error raised for any non-2xx API response, timeout or network failure. */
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

interface ErrorEnvelope {
  error?: { code?: string; message?: string; details?: unknown };
}

const DEFAULT_TIMEOUT_MS = 15_000;

function requestSignal(timeoutMs: number): AbortSignal | undefined {
  // AbortSignal.timeout is unavailable in some runtimes; degrade to no timeout.
  if (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function") {
    return AbortSignal.timeout(timeoutMs);
  }
  return undefined;
}

// --- shared shapes -----------------------------------------------------------

export interface GeoPoint {
  latitude: number;
  longitude: number;
}

/** GeoJSON Polygon with longitude-first WGS84 rings (ADR-009). */
export interface GeoJsonPolygon {
  type: "Polygon";
  coordinates: number[][][];
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ListOptions {
  limit?: number;
  offset?: number;
}

// --- auth --------------------------------------------------------------------

export interface UserResponse {
  id: string;
  email: string;
  display_name: string;
  preferred_language: string;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  user: UserResponse;
}

export interface RegisterRequest {
  email: string;
  password: string;
  display_name: string;
  preferred_language?: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

// --- farms and fields ----------------------------------------------------------

export interface FarmResponse {
  id: string;
  name: string;
  country_code: string;
  administrative_region: string | null;
  location: GeoPoint | null;
  created_at: string;
  updated_at: string;
}

export interface FarmCreateRequest {
  name: string;
  country_code: string;
  administrative_region?: string | null;
  location?: GeoPoint | null;
}

export interface FarmUpdateRequest {
  name?: string;
  country_code?: string;
  administrative_region?: string | null;
  location?: GeoPoint | null;
}

export interface FieldResponse {
  id: string;
  farm_id: string;
  name: string;
  boundary: GeoJsonPolygon;
  area: number;
  area_unit: string;
  centroid: GeoPoint;
  created_at: string;
  updated_at: string;
}

export interface FieldCreateRequest {
  name: string;
  boundary: GeoJsonPolygon;
  area: number;
  area_unit?: string;
}

// --- observations and datasets -------------------------------------------------

export interface ObservationResponse {
  id: string;
  dataset_id: string;
  field_id: string | null;
  variable: string;
  value: number | null;
  unit: string | null;
  observed_at: string;
  period_end: string | null;
  published_at: string | null;
  ingested_at: string;
  observation_type: string;
  spatial_resolution: number | null;
  quality_flags: Record<string, unknown> | null;
  provenance: Record<string, unknown>;
  missing_data_reason: string | null;
}

export interface DatasetResponse {
  id: string;
  provider: string;
  code: string;
  name: string;
  description: string | null;
  [key: string]: unknown;
}

// --- fire detections and alerts -------------------------------------------------

export interface FireDetectionResponse {
  id: string;
  dataset_id: string;
  provider: string;
  product_code: string;
  satellite: string;
  instrument: string;
  collection: string;
  latitude: number;
  longitude: number;
  acquired_at: string;
  ingested_at: string;
  confidence: string | null;
  confidence_raw: string | null;
  brightness: number | null;
  brightness_uncertainty: number | null;
  frp: number | null;
  version: string | null;
  day_night: string | null;
  source_id: string;
  units: Record<string, string> | null;
  quality_flags: Record<string, unknown> | null;
}

export interface FireDetectionDetailResponse extends FireDetectionResponse {
  provenance: Record<string, unknown>;
}

export interface NearbyDetectionResponse {
  detection: FireDetectionResponse;
  distance_m: number;
  distance_km: number;
  inside_field: boolean;
}

export interface FireAlertResponse {
  id: string;
  field_id: string;
  farm_id: string;
  nearest_detection_id: string;
  alert_type: string;
  distance_m: number;
  distance_km: number | null;
  threshold_m: number;
  confidence: string | null;
  detection_age_hours: number;
  detection_count: number;
  status: string;
  window_start: string;
  window_end: string;
  triggered_at: string;
  expires_at: string;
  evidence: Record<string, unknown>;
}

export interface FireListParams extends ListOptions {
  /** Bounding box west,south,east,north — at most 10 degrees per axis. */
  bbox?: [number, number, number, number];
  product?: string;
  min_confidence?: "low" | "nominal" | "high";
  start?: string;
  end?: string;
}

export interface AlertListOptions extends ListOptions {
  status?: "active" | "expired" | "acknowledged";
}

// --- ingestion ------------------------------------------------------------------

export interface IngestionJobResponse {
  id: string;
  provider: string;
  job_type: string;
  status: string;
  field_id: string | null;
  requested_start: string | null;
  requested_end: string | null;
  attempt_count: number;
  max_attempts: number;
  started_at: string | null;
  completed_at: string | null;
  error_detail: Record<string, unknown> | null;
  created_at: string | null;
}

export interface IngestionAttemptResponse {
  id: string;
  job_id: string;
  attempt_number: number;
  status: string;
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  error_type: string | null;
  error_message: string | null;
  http_status: number | null;
  records_written: number;
}

export interface IngestionJobDetailResponse extends IngestionJobResponse {
  attempts: IngestionAttemptResponse[];
}

export interface PowerIngestionRequest {
  field_id: string;
  start_date: string;
  end_date: string;
  parameters?: string[];
}

export interface FirmsIngestionRequest {
  field_id: string;
  start_date: string;
  end_date: string;
  product?: string;
  radius_km?: number;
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

type QueryValue = string | number | boolean | undefined | null;

function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;
  private readonly getToken: () => string | undefined;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? defaultBaseUrl()).replace(/\/+$/, "");
    this.fetchImpl = options.fetchImpl ?? fetch.bind(globalThis);
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.getToken = options.getToken ?? (() => undefined);
  }

  // --- plumbing ---------------------------------------------------------------

  private async request<T>(
    method: string,
    path: string,
    body?: unknown,
    query: Record<string, QueryValue> = {},
  ): Promise<T> {
    const token = this.getToken();
    const headers: Record<string, string> = {};
    if (body !== undefined) headers["content-type"] = "application/json";
    if (token) headers.authorization = `Bearer ${token}`;

    let response: Response;
    try {
      response = await this.fetchImpl(`${this.baseUrl}${path}${buildQuery(query)}`, {
        method,
        headers: Object.keys(headers).length > 0 ? headers : undefined,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: requestSignal(this.timeoutMs),
      });
    } catch (cause) {
      const name = (cause as { name?: string } | null)?.name;
      if (name === "TimeoutError" || name === "AbortError") {
        throw new ApiError(0, "timeout", `Request to ${path} timed out after ${this.timeoutMs}ms`);
      }
      throw new ApiError(0, "network_error", `Request to ${path} failed: network unreachable`, {
        cause: String(cause),
      });
    }

    if (!response.ok) {
      const envelope = await this.errorEnvelope(response);
      throw new ApiError(
        response.status,
        envelope.error?.code ?? `http_${response.status}`,
        envelope.error?.message ?? `Request failed with status ${response.status}`,
        envelope.error?.details,
      );
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  private async errorEnvelope(response: Response): Promise<ErrorEnvelope> {
    try {
      const payload = (await response.json()) as ErrorEnvelope;
      if (payload && typeof payload === "object" && "error" in payload) {
        return payload;
      }
    } catch {
      // Non-JSON error body — fall through to the generic message.
    }
    return {};
  }

  private get<T>(path: string, query: Record<string, QueryValue> = {}): Promise<T> {
    return this.request<T>("GET", path, undefined, query);
  }

  private post<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>("POST", path, body ?? {});
  }

  private patch<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>("PATCH", path, body);
  }

  private delete(path: string): Promise<void> {
    return this.request<void>("DELETE", path);
  }

  // --- health -----------------------------------------------------------------

  health(): Promise<HealthResponse> {
    return this.get<HealthResponse>("/api/v1/health/live");
  }

  readiness(): Promise<ReadinessResponse> {
    return this.get<ReadinessResponse>("/api/v1/health/ready");
  }

  // --- auth ---------------------------------------------------------------------

  register(body: RegisterRequest): Promise<TokenResponse> {
    return this.post<TokenResponse>("/api/v1/auth/register", body);
  }

  login(body: LoginRequest): Promise<TokenResponse> {
    return this.post<TokenResponse>("/api/v1/auth/login", body);
  }

  me(): Promise<UserResponse> {
    return this.get<UserResponse>("/api/v1/auth/me");
  }

  // --- farms ---------------------------------------------------------------------

  listFarms(options: ListOptions = {}): Promise<Page<FarmResponse>> {
    return this.get<Page<FarmResponse>>("/api/v1/farms", { ...options });
  }

  createFarm(body: FarmCreateRequest): Promise<FarmResponse> {
    return this.post<FarmResponse>("/api/v1/farms", body);
  }

  getFarm(farmId: string): Promise<FarmResponse> {
    return this.get<FarmResponse>(`/api/v1/farms/${farmId}`);
  }

  updateFarm(farmId: string, body: FarmUpdateRequest): Promise<FarmResponse> {
    return this.patch<FarmResponse>(`/api/v1/farms/${farmId}`, body);
  }

  deleteFarm(farmId: string): Promise<void> {
    return this.delete(`/api/v1/farms/${farmId}`);
  }

  // --- fields ---------------------------------------------------------------------

  listFields(farmId: string, options: ListOptions = {}): Promise<Page<FieldResponse>> {
    return this.get<Page<FieldResponse>>(`/api/v1/farms/${farmId}/fields`, { ...options });
  }

  createField(farmId: string, body: FieldCreateRequest): Promise<FieldResponse> {
    return this.post<FieldResponse>(`/api/v1/farms/${farmId}/fields`, body);
  }

  getField(fieldId: string): Promise<FieldResponse> {
    return this.get<FieldResponse>(`/api/v1/fields/${fieldId}`);
  }

  // --- observations and datasets ---------------------------------------------------

  listFieldObservations(fieldId: string, options: ListOptions = {}): Promise<Page<ObservationResponse>> {
    return this.get<Page<ObservationResponse>>(`/api/v1/fields/${fieldId}/observations`, {
      ...options,
    });
  }

  listDatasets(options: ListOptions = {}): Promise<Page<DatasetResponse>> {
    return this.get<Page<DatasetResponse>>("/api/v1/datasets", { ...options });
  }

  // --- fire detections ---------------------------------------------------------------

  listFires(params: FireListParams = {}): Promise<Page<FireDetectionResponse>> {
    const { bbox, ...rest } = params;
    const query: Record<string, QueryValue> = { ...rest };
    if (bbox) {
      [query.west, query.south, query.east, query.north] = bbox;
    }
    return this.get<Page<FireDetectionResponse>>("/api/v1/fires", query);
  }

  getFireDetection(detectionId: string): Promise<FireDetectionDetailResponse> {
    return this.get<FireDetectionDetailResponse>(`/api/v1/fires/${detectionId}`);
  }

  listFarmFires(
    farmId: string,
    params: { radiusKm?: number; start?: string; end?: string } & ListOptions = {},
  ): Promise<Page<NearbyDetectionResponse>> {
    return this.get<Page<NearbyDetectionResponse>>(`/api/v1/farms/${farmId}/fires`, {
      radius_km: params.radiusKm,
      start: params.start,
      end: params.end,
      limit: params.limit,
      offset: params.offset,
    });
  }

  // --- fire alerts ---------------------------------------------------------------------

  listFireAlerts(options: AlertListOptions = {}): Promise<Page<FireAlertResponse>> {
    return this.get<Page<FireAlertResponse>>("/api/v1/fire-alerts", { ...options });
  }

  listFarmFireAlerts(farmId: string, options: AlertListOptions = {}): Promise<Page<FireAlertResponse>> {
    return this.get<Page<FireAlertResponse>>(`/api/v1/farms/${farmId}/fire-alerts`, {
      ...options,
    });
  }

  // --- ingestion -----------------------------------------------------------------------

  requestPowerIngestion(body: PowerIngestionRequest): Promise<IngestionJobResponse> {
    return this.post<IngestionJobResponse>("/api/v1/ingestion/power", body);
  }

  requestFirmsIngestion(body: FirmsIngestionRequest): Promise<IngestionJobResponse> {
    return this.post<IngestionJobResponse>("/api/v1/ingestion/firms", body);
  }

  getIngestionJob(jobId: string): Promise<IngestionJobDetailResponse> {
    return this.get<IngestionJobDetailResponse>(`/api/v1/ingestion/jobs/${jobId}`);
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
