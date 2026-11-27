/** Typed client for the RuleTrace applicant and administrator APIs. */

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "") + "/api/v1";

export interface Paginated<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly requestId?: string;

  constructor(status: number, code: string, detail: string, requestId?: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.requestId = requestId;
  }
}

type QueryValue = string | number | boolean | null | undefined;

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  token?: string | null;
  signal?: AbortSignal;
  query?: Record<string, QueryValue>;
}

function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.token) headers.Authorization = `Bearer ${options.token}`;

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}${buildQuery(options.query)}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(
      0,
      "network_error",
      "The RuleTrace service could not be reached. Check that the API is running.",
    );
  }

  if (!response.ok) {
    let code = "request_failed";
    let detail = `The request failed with HTTP ${response.status}.`;
    let requestId: string | undefined;
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("json")) {
      try {
        const problem = (await response.json()) as Record<string, unknown>;
        if (typeof problem.code === "string") code = problem.code;
        if (typeof problem.detail === "string") detail = problem.detail;
        if (typeof problem.title === "string" && !problem.detail) detail = problem.title;
        if (typeof problem.request_id === "string") requestId = problem.request_id;
      } catch {
        // Keep the fallback message when the body is not valid JSON.
      }
    }
    if (response.status === 401) {
      window.dispatchEvent(new CustomEvent("ruletrace:unauthorized"));
    }
    throw new ApiError(response.status, code, detail, requestId);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

// --- shared domain types ---------------------------------------------------

export type VerificationStatus =
  | "verified"
  | "needs_review"
  | "candidate"
  | "under_review"
  | "rejected"
  | "superseded";

export type Direction = "tightened" | "relaxed" | "neutral" | "unknown";
export type Severity = "info" | "low" | "medium" | "high" | "critical";
export type SchemeLevel = "central" | "state" | "ut" | "institution";
export type SchemeStatus = "active" | "discontinued" | "unknown";

export interface User {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
}

export interface SchemeSummary {
  id: string;
  scheme_key: string;
  name: string;
  administering_body: string;
  level: string;
  state_code: string | null;
  status: string;
  is_fictional: boolean;
  saved: boolean;
}

export interface SchemeSourceRef {
  id: string;
  slug: string;
  name: string;
  base_url: string;
  trust_tier: string;
  approved_at: string | null;
}

export interface SchemeDetail extends SchemeSummary {
  source_count: number;
  document_count: number;
  sources: SchemeSourceRef[];
}

export interface SavedScheme {
  id: string;
  scheme_id: string;
  scheme_key: string;
  name: string;
  created_at: string;
}

export interface SourceSummary {
  id: string;
  slug: string;
  name: string;
  issuing_authority: string;
  jurisdiction_level: string;
  trust_tier: string;
  source_type: string;
  base_url: string;
  monitoring_status: string;
  approved_at: string | null;
  is_fictional: boolean;
}

export interface SourceDetail extends SourceSummary {
  schemes: Array<{ id: string; scheme_key: string; name: string }>;
}

export interface VersionSummary {
  id: string;
  version_no: number;
  status: string;
  content_sha256: string;
  retrieved_at: string;
  published_at: string | null;
  page_count: number;
  ocr_page_count: number;
  is_current: boolean;
}

export interface VersionRead extends VersionSummary {
  document_id: string;
  final_url: string;
  content_type: string;
  content_length: number;
  pipeline_version: string;
}

export interface DocumentSummary {
  id: string;
  title: string;
  doc_type: string;
  scheme_key: string | null;
  canonical_url: string;
  is_fictional: boolean;
  version_count: number;
  source_id: string | null;
  source_name: string;
  source_url: string;
  current_version: VersionSummary | null;
}

export interface DocumentDetail extends DocumentSummary {
  versions: VersionSummary[];
}

export interface Evidence {
  id: string;
  rule_id: string;
  version_id: string;
  page_no: number;
  char_start: number;
  char_end: number;
  quote: string;
  quote_sha256: string;
  evidence_quality: string;
  validation_state: string;
}

export interface RuleSummary {
  id: string;
  version_id: string;
  document_id: string;
  scheme_key: string | null;
  category: string;
  concept_key: string;
  subject: string;
  modality: string;
  temporal: Record<string, unknown>;
  verification_status: string;
  extraction_confidence: number;
  created_at: string;
  document_title: string;
  document_url: string;
  source_name: string;
  source_base_url: string;
  version_no: number;
}

export interface RuleDetail extends RuleSummary {
  logic: Record<string, unknown>;
  scope: Record<string, unknown>;
  exceptions: unknown[];
  ambiguity_flags: string[];
  evidence: Evidence[];
}

export interface RuleChange {
  id: string;
  change_set_id: string;
  change_type: string;
  dimension: string;
  concept_key: string;
  category: string;
  direction: Direction;
  document_id: string | null;
  document_title: string;
  document_url: string;
  source_name: string;
  source_base_url: string;
  from_version_no: number;
  to_version_no: number;
  old_value: unknown;
  new_value: unknown;
  before_quote: string | null;
  after_quote: string | null;
  before_page_no: number | null;
  after_page_no: number | null;
  effective_date: string | null;
  confidence: number;
  verification_status: string;
  substantive: boolean;
  severity: Severity;
  created_at: string;
}

export interface Profile {
  id: string;
  facts: Record<string, unknown>;
  facts_schema_version: string;
  as_of: string | null;
  consent_version: string;
  consented_at: string;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ImpactFactor {
  id: string;
  rule_change_id: string | null;
  fact_key: string | null;
  evaluation_before: string;
  evaluation_after: string;
  contribution: string;
  detail: string;
}

export interface ImpactAssessment {
  id: string;
  change_set_id: string;
  profile_id: string | null;
  saved_scholarship_id: string | null;
  outcome_class: string;
  outcome: string;
  requires_review: boolean;
  outcome_label: string;
  outcome_reason: string;
  methodology_version: string;
  profile_snapshot_hash: string;
  input_hash: string;
  facts_used: string[];
  affected_rule_change_ids: string[];
  affected_changes: Array<Record<string, unknown>>;
  unknowns: Array<Record<string, unknown>>;
  unchanged_context: Array<Record<string, unknown>>;
  next_steps: string[];
  scope_note: string;
  official_source_url: string | null;
  disclaimer: Record<string, unknown>;
  explanation: string;
  explanation_provider: string;
  rules_evaluated: number;
  rules_unknown: number;
  created_at: string;
  factors: ImpactFactor[];
}

export interface AppNotification {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationList extends Paginated<AppNotification> {
  unread_count: number;
}

// --- administrator types ---------------------------------------------------

export interface AdminSource extends SourceDetail {
  state_code: string | null;
  allowed_domains: string[];
  discovery_mode: string;
  monitoring_interval_minutes: number;
  max_concurrency: number;
  allowed_content_types: string[];
  robots_policy_reviewed_at: string | null;
  terms_review_notes: string | null;
  approved_by_ref: string | null;
  last_successful_check_at: string | null;
  last_observed_document_sha256: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminScheme {
  id: string;
  scheme_key: string;
  name: string;
  administering_body: string;
  level: string;
  state_code: string | null;
  status: string;
  is_fictional: boolean;
  review_status: string;
  previous_review_status: string | null;
  review_note: string | null;
  reviewed_by_ref: string | null;
  reviewed_at: string | null;
}

export interface SchemeReviewDecision {
  id: number;
  occurred_at: string;
  actor_type: string;
  actor_ref: string;
  action: string;
  reason: string | null;
  changes: Record<string, unknown>;
}

export interface SchemeReviewHistory {
  scheme_id: string;
  review_status: string;
  items: SchemeReviewDecision[];
}

export interface SchemeReviewResult {
  scheme: AdminScheme;
  decision: "approve" | "overturn";
  audit_event_id: number;
}

export interface AdminRule extends RuleSummary {
  extraction_run_id: string;
  candidate_fingerprint: string;
  rule_schema_version: string;
  logic: Record<string, unknown>;
  scope: Record<string, unknown>;
  exceptions: unknown[];
  ambiguity_flags: string[];
  evidence_quality: string;
  extraction_method: string;
  supersedes_rule_id: string | null;
  revision_no: number;
  rule_fingerprint: string;
  verified_at: string | null;
  verified_by_ref: string | null;
  review_note: string | null;
  is_fictional: boolean;
  updated_at: string;
  evidence: Evidence[];
}

export interface AdminChange {
  id: string;
  change_set_id: string;
  change_key: string;
  change_type: string;
  dimension: string;
  concept_key: string;
  category: string;
  before_rule_id: string | null;
  after_rule_id: string | null;
  before_snapshot: Record<string, unknown> | null;
  after_snapshot: Record<string, unknown> | null;
  old_value: unknown;
  new_value: unknown;
  old_evidence: unknown[];
  new_evidence: unknown[];
  before_quote: string | null;
  after_quote: string | null;
  before_page_no: number | null;
  after_page_no: number | null;
  effective_date: string | null;
  effective_date_status: string;
  confidence: number;
  verification_status: string;
  direction: Direction;
  direction_basis: string | null;
  severity: Severity;
  substantive: boolean;
  ambiguity_flags: string[];
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface ChangeSetSummary {
  id: string;
  document_id: string;
  from_version_id: string;
  to_version_id: string;
  scheme_key: string | null;
  status: string;
  alignment_method: string;
  counts: Record<string, unknown>;
  has_substantive_change: boolean;
  requires_review: boolean;
  blocked_reason: string | null;
  created_at: string;
}

export interface ChangeSetDetail extends ChangeSetSummary {
  document_title?: string;
  changes: AdminChange[];
}

export interface AuditEvent {
  id: number;
  occurred_at: string;
  actor_type: string;
  actor_ref: string;
  action: string;
  target_type: string;
  target_id: string | null;
  source_id: string | null;
  changes: Record<string, unknown>;
  reason: string | null;
  request_id: string | null;
  prev_hash: string | null;
  event_hash: string;
}

// --- endpoints -------------------------------------------------------------

export const authApi = {
  register: (body: {
    email: string;
    password: string;
    display_name?: string;
    terms_of_service_version: string;
    privacy_policy_version: string;
  }) =>
    request<AuthResponse>("/auth/register", { method: "POST", body }),
  login: (body: { email: string; password: string }) =>
    request<AuthResponse>("/auth/login", { method: "POST", body }),
  me: (token: string, signal?: AbortSignal) =>
    request<User>("/auth/me", { token, signal }),
  logout: (token: string) => request<void>("/auth/logout", { method: "POST", token }),
};

export const schemesApi = {
  list: (
    token: string,
    params: {
      q?: string;
      level?: string;
      status?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) => request<Paginated<SchemeSummary>>("/portal/schemes", { token, query: params, signal }),
  get: (token: string, id: string, signal?: AbortSignal) =>
    request<SchemeDetail>(`/portal/schemes/${id}`, { token, signal }),
  save: (token: string, id: string) =>
    request<SchemeSummary>(`/portal/schemes/${id}/save`, { method: "POST", token }),
  unsave: (token: string, id: string) =>
    request<void>(`/portal/schemes/${id}/save`, { method: "DELETE", token }),
  saved: (token: string, signal?: AbortSignal) =>
    request<SavedScheme[]>("/portal/saved-schemes", { token, signal }),
};

export const catalogApi = {
  sources: (
    token: string,
    params: { q?: string; trust_tier?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<SourceSummary>>("/portal/sources", { token, query: params, signal }),
  source: (token: string, id: string, signal?: AbortSignal) =>
    request<SourceDetail>(`/portal/sources/${id}`, { token, signal }),
  documents: (
    token: string,
    params: { q?: string; scheme_key?: string; source_id?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<DocumentSummary>>("/portal/documents", { token, query: params, signal }),
  document: (token: string, id: string, signal?: AbortSignal) =>
    request<DocumentDetail>(`/portal/documents/${id}`, { token, signal }),
  versions: (token: string, documentId: string, signal?: AbortSignal) =>
    request<VersionSummary[]>(`/portal/documents/${documentId}/versions`, { token, signal }),
  version: (token: string, id: string, signal?: AbortSignal) =>
    request<VersionRead>(`/portal/document-versions/${id}`, { token, signal }),
  versionEvidence: (
    token: string,
    versionId: string,
    params: { rule_id?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) =>
    request<Evidence[]>(`/portal/document-versions/${versionId}/evidence`, {
      token,
      query: params,
      signal,
    }),
  rules: (
    token: string,
    params: {
      q?: string;
      scheme_key?: string;
      category?: string;
      concept_key?: string;
      document_id?: string;
      version_id?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) => request<Paginated<RuleSummary>>("/portal/rules", { token, query: params, signal }),
  rule: (token: string, id: string, signal?: AbortSignal) =>
    request<RuleDetail>(`/portal/rules/${id}`, { token, signal }),
  changes: (
    token: string,
    params: {
      document_id?: string;
      scheme_key?: string;
      concept_key?: string;
      direction?: string;
      change_type?: string;
      limit?: number;
      offset?: number;
    },
    signal?: AbortSignal,
  ) => request<Paginated<RuleChange>>("/portal/rule-changes", { token, query: params, signal }),
  change: (token: string, id: string, signal?: AbortSignal) =>
    request<RuleChange>(`/portal/rule-changes/${id}`, { token, signal }),
};

export const impactApi = {
  profiles: (token: string, signal?: AbortSignal) =>
    request<Paginated<Profile>>("/portal/profiles", { token, signal }),
  createProfile: (
    token: string,
    body: {
      facts: Record<string, unknown>;
      as_of?: string;
      consent_version: string;
      declared: boolean;
      consent: boolean;
    },
  ) => request<Profile>("/portal/profiles", { method: "POST", token, body }),
  updateProfile: (
    token: string,
    id: string,
    body: { facts?: Record<string, unknown>; as_of?: string; note?: string },
  ) => request<Profile>(`/portal/profiles/${id}`, { method: "PATCH", token, body }),
  assessments: (token: string, signal?: AbortSignal) =>
    request<Paginated<ImpactAssessment>>("/portal/impact-assessments", { token, signal }),
  assessment: (token: string, id: string, signal?: AbortSignal) =>
    request<ImpactAssessment>(`/portal/impact-assessments/${id}`, { token, signal }),
  assess: (token: string, body: { profile_id: string; change_set_id: string }) =>
    request<ImpactAssessment>("/portal/impact-assessments", { method: "POST", token, body }),
};

export const notificationsApi = {
  list: (
    token: string,
    params: { unread_only?: boolean; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<NotificationList>("/notifications", { token, query: params, signal }),
  read: (token: string, id: string) =>
    request<AppNotification>(`/notifications/${id}/read`, { method: "POST", token }),
  readAll: (token: string) =>
    request<{ updated: number }>("/notifications/read-all", { method: "POST", token }),
};

export const adminApi = {
  sources: (
    token: string,
    params: { status?: string; q?: string; trust_tier?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<AdminSource>>("/sources", { token, query: params, signal }),
  approveSource: (
    token: string,
    id: string,
    body: { reason: string; robots_policy_reviewed_at?: string; terms_review_notes?: string },
  ) => request<AdminSource>(`/sources/${id}/approve`, { method: "POST", token, body }),
  setSourceStatus: (token: string, id: string, status: string, reason: string) =>
    request<AdminSource>(`/sources/${id}/status`, {
      method: "POST",
      token,
      body: { status, reason },
    }),
  rules: (
    token: string,
    params: { verification_status?: string; category?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<AdminRule>>("/rules", { token, query: params, signal }),
  decideRule: (token: string, id: string, decision: "verified" | "rejected", reason: string) =>
    request<AdminRule>(`/rules/${id}/verification`, {
      method: "POST",
      token,
      body: { decision, reason },
    }),
  changeSets: (
    token: string,
    params: { status?: string; document_id?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<ChangeSetSummary>>("/rule-comparisons", { token, query: params, signal }),
  changeSet: (token: string, id: string, signal?: AbortSignal) =>
    request<ChangeSetDetail>(`/rule-comparisons/${id}`, { token, signal }),
  reviewChange: (
    token: string,
    id: string,
    decision: "confirm" | "correct" | "reject",
    reason: string,
  ) =>
    request<AdminChange>(`/rule-changes/${id}`, {
      method: "PATCH",
      token,
      body: { decision, reason },
    }),
  audit: (
    token: string,
    params: { action?: string; actor_ref?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<AuditEvent>>("/admin/audit-events", { token, query: params, signal }),
  schemes: (
    token: string,
    params: { review_status?: string; limit?: number; offset?: number },
    signal?: AbortSignal,
  ) => request<Paginated<AdminScheme>>("/schemes", { token, query: params, signal }),
  reviewScheme: (
    token: string,
    id: string,
    body: {
      decision: "approve" | "overturn";
      reason: string;
      expected_review_status?: string;
    },
  ) =>
    request<SchemeReviewResult>(`/schemes/${id}/review`, {
      method: "POST",
      token,
      body,
    }),
  schemeReviews: (token: string, id: string, signal?: AbortSignal) =>
    request<SchemeReviewHistory>(`/schemes/${id}/reviews`, { token, signal }),
};

// --- legal, consent and data rights ----------------------------------------

export interface LegalDocumentInfo {
  document: string;
  version: string;
  path: string;
  last_updated: string;
}

export interface LegalDocumentsResponse {
  documents: LegalDocumentInfo[];
  terms_of_service_version: string;
  privacy_policy_version: string;
}

export interface LegalAcceptanceRecord {
  document: string;
  document_version: string;
  source: string;
  accepted_at: string;
}

export interface LegalAcceptanceStatus {
  up_to_date: boolean;
  current_versions: Record<string, string>;
  missing_documents: string[];
  accepted: LegalAcceptanceRecord[];
}

export interface DeletionResult {
  deleted: boolean;
  removed: Record<string, number>;
  retained: string[];
}

export interface LegalVersions {
  terms_of_service_version: string;
  privacy_policy_version: string;
}

export const legalApi = {
  documents: (signal?: AbortSignal) =>
    request<LegalDocumentsResponse>("/legal/documents", { signal }),
  acceptance: (token: string, signal?: AbortSignal) =>
    request<LegalAcceptanceStatus>("/legal/acceptance", { token, signal }),
  accept: (token: string, versions: LegalVersions) =>
    request<LegalAcceptanceStatus>("/legal/acceptance", {
      method: "POST",
      token,
      body: versions,
    }),
  exportData: async (token: string): Promise<{ filename: string; text: string }> => {
    const response = await fetch(`${API_BASE}/me/export`, {
      headers: { Accept: "application/json", Authorization: `Bearer ${token}` },
    });
    if (!response.ok) {
      let code = "export_failed";
      let detail = `The export failed with HTTP ${response.status}.`;
      try {
        const problem = (await response.json()) as Record<string, unknown>;
        if (typeof problem.code === "string") code = problem.code;
        if (typeof problem.detail === "string") detail = problem.detail;
      } catch {
        // Keep the fallback message.
      }
      throw new ApiError(response.status, code, detail);
    }
    return { filename: "ruletrace-data-export.json", text: await response.text() };
  },
  deleteAccount: (token: string, body: { password: string; confirm: "DELETE" }) =>
    request<DeletionResult>("/me/deletion", { method: "POST", token, body }),
};
