export type DocumentStatus =
  | "queued"
  | "processing"
  | "ready"
  | "needs_review"
  | "approved"
  | "failed";

export type FlagSeverity = "blocking" | "warning" | "info";

export interface User {
  id: string;
  name: string;
  email: string;
  role: string;
  initials: string;
}

export interface Workspace {
  id: string;
  name: string;
  slug: string;
}

export interface Session {
  user: User;
  workspace: Workspace;
  demo: boolean;
}

export interface Health {
  status: string;
  extractor: string;
  model: string;
  fallback_model: string;
  database: string;
  version: string;
}

export interface FieldValue {
  value: string | number | null;
  confidence: number;
  page: number | null;
  quote: string | null;
  edited?: boolean;
}

export interface Flag {
  code: string;
  severity: FlagSeverity;
  field: string | null;
  title: string;
  detail: string;
  expected?: string | null;
  actual?: string | null;
  source?: string | null;
}

export interface DocumentListItem {
  id: string;
  filename: string;
  load_number: string | null;
  carrier_name: string | null;
  pickup: string | null;
  delivery: string | null;
  total_usd: number | null;
  status: DocumentStatus;
  flag_count: number;
  blocking_count: number;
  top_flag: string | null;
  created_at: string;
  updated_at: string;
  approved_at: string | null;
  human_edits: number;
  source: string;
}

export interface DocumentCounts {
  all: number;
  needs_review: number;
  ready: number;
  approved: number;
  processing: number;
  failed: number;
}

export interface LoadRecord {
  load_number: string;
  broker_name?: string | null;
  carrier_name: string | null;
  equipment: string | null;
  pickup_date: string | null;
  delivery_date: string | null;
  total_usd: number | null;
  reference_number?: string | null;
}

export interface ExportInfo {
  id: string;
  tms_reference: string;
  created_at: string;
  payload?: Record<string, unknown>;
}

export interface ExtractorInfo {
  provider: string;
  model: string;
  prompt_version: string;
  fallback_used?: boolean;
  note?: string | null;
}

export interface TimelineStep {
  step: string;
  label: string;
  detail: string;
  at: string | null;
  state: "done" | "active" | "failed" | "pending";
}

export interface DocumentDetail {
  id: string;
  filename: string;
  source: string;
  status: DocumentStatus;
  created_at: string;
  updated_at: string;
  extraction_completed_at?: string | null;
  approved_at: string | null;
  reviewer_name: string | null;
  human_edits: number;
  processing_ms: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  error: string | null;
  extractor: ExtractorInfo;
  fields: Record<string, FieldValue>;
  flags: Flag[];
  validation: {
    blocking: number;
    warnings: number;
    passed_rules: number;
    total_rules: number;
  };
  load_record: LoadRecord | null;
  export: ExportInfo | null;
  timeline: TimelineStep[];
  can_edit: boolean;
  can_approve: boolean;
  source_text: string | null;
}

export interface DashboardStats {
  needs_review: number;
  ready_to_approve: number;
  approved_this_week: number;
  median_touch_seconds: number | null;
  straight_through_rate: number | null;
  blocked_flags: number;
}

export interface ProviderInfo {
  extractor: string;
  model: string;
  fallback_model: string;
}

export interface DashboardData {
  stats: DashboardStats;
  provider: ProviderInfo;
  generated_at: string;
}

export interface EvalMetrics {
  field_accuracy: number | null;
  critical_field_recall: number | null;
  flag_precision: number | null;
  flag_recall: number | null;
  decision_accuracy: number | null;
  clean_pass_rate?: number | null;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  total_tokens: number | null;
  failed_cases: number;
}

export interface EvalSlice {
  name: string;
  total: number;
  field_accuracy: number | null;
  critical_field_recall: number | null;
  flag_recall: number | null;
  decision_accuracy: number | null;
}

export interface EvalFailure {
  case_id: string;
  title: string;
  tags: string[];
  expected: string;
  actual: string;
  detail: string;
}

export interface EvalRun {
  id: string;
  name: string;
  model: string;
  extractor: string;
  dataset_version: string;
  split: string;
  total_cases: number;
  created_at: string;
  metrics: EvalMetrics;
  slices: EvalSlice[];
  failures: EvalFailure[];
  notes: string | null;
}

export interface EvalRunSummary {
  id: string;
  name: string;
  model: string;
  extractor: string;
  split: string;
  total_cases: number;
  created_at: string;
  metrics: EvalMetrics;
}

export interface EvalsLatestResponse {
  run: EvalRun | null;
  runs: EvalRunSummary[];
}

export interface OperationsEvent {
  id: string;
  type: string;
  label: string;
  detail: string;
  actor: string;
  document_id: string | null;
  load_number: string | null;
  at: string;
}

export interface OperationsData {
  metrics: {
    approved_total: number;
    approved_7d: number;
    median_touch_seconds: number | null;
    straight_through_rate: number | null;
    human_edits_total: number;
    blocked_flags_current: number;
    average_processing_ms: number | null;
  };
  model_usage: {
    model: string;
    documents: number;
    avg_processing_ms: number | null;
    tokens_in: number;
    tokens_out: number;
  }[];
  exports: {
    id: string;
    document_id: string;
    load_number: string;
    tms_reference: string;
    created_at: string;
    approved_by: string;
  }[];
  events: OperationsEvent[];
  routing_policy: {
    primary: string;
    fallback: string;
    review_gate: string;
    escalation: string;
  };
  jobs: {
    queued: number;
    processing: number;
    failed_24h: number;
  };
}

export interface SampleInfo {
  id: string;
  file: string;
  title: string;
  description: string;
  tag: string;
}

export interface SampleManifest {
  samples: SampleInfo[];
}

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, message: string, data: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

function extractDetail(data: unknown, fallback: string): string {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail?: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) return detail;
    if (Array.isArray(detail)) {
      const pieces = detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg?: unknown }).msg ?? "");
          }
          return "";
        })
        .filter(Boolean);
      if (pieces.length) return pieces.join(". ");
    }
  }
  return fallback;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

export function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers,
      credentials: "include",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      0,
      "Cannot reach the Relay API. Check that the backend is running on port 8000.",
      null,
    );
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(
      response.status,
      extractDetail(data, `Request failed (${response.status})`),
      data,
    );
  }

  return data as T;
}

export function getMe(): Promise<Session> {
  return request<Session>("/api/auth/me");
}

export function loginDemo(): Promise<Session> {
  return request<Session>("/api/auth/demo", { method: "POST" });
}

export function logout(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
}

export function getHealth(): Promise<Health> {
  return request<Health>("/health");
}

export function getDashboard(): Promise<DashboardData> {
  return request<DashboardData>("/api/dashboard");
}

export function listDocuments(params?: {
  status?: DocumentStatus | "all" | "processing";
  q?: string;
}): Promise<{ items: DocumentListItem[]; counts: DocumentCounts }> {
  const search = new URLSearchParams();
  if (params?.status) search.set("status", params.status);
  if (params?.q) search.set("q", params.q);
  const qs = search.toString();
  return request<{ items: DocumentListItem[]; counts: DocumentCounts }>(
    qs ? `/api/documents?${qs}` : "/api/documents",
  );
}

export function getDocument(id: string): Promise<DocumentDetail> {
  return request<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}`);
}

export function uploadDocument(file: File): Promise<DocumentDetail> {
  const form = new FormData();
  form.append("file", file);
  return request<DocumentDetail>("/api/documents", { method: "POST", body: form });
}

export function updateDocument(
  id: string,
  fields: Record<string, string | number | null>,
  note?: string,
): Promise<DocumentDetail> {
  const body: { fields: Record<string, string | number | null>; note?: string } = { fields };
  if (note && note.trim()) body.note = note.trim();
  return request<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function approveDocument(
  id: string,
  reviewerName?: string,
): Promise<DocumentDetail> {
  return request<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}/approve`, {
    method: "POST",
    body: JSON.stringify(reviewerName ? { reviewer_name: reviewerName } : {}),
  });
}

export function reprocessDocument(id: string): Promise<DocumentDetail> {
  return request<DocumentDetail>(`/api/documents/${encodeURIComponent(id)}/reprocess`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function documentFileUrl(id: string): string {
  return `/api/documents/${encodeURIComponent(id)}/file`;
}

export function documentPreviewUrl(id: string): string {
  return `/api/documents/${encodeURIComponent(id)}/preview.png`;
}

export function getEvalsLatest(): Promise<EvalsLatestResponse> {
  return request<EvalsLatestResponse>("/api/evals/latest");
}

export function getOperations(): Promise<OperationsData> {
  return request<OperationsData>("/api/operations");
}
