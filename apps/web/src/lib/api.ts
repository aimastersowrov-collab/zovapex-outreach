export type Role = "owner" | "admin" | "manager" | "member" | "viewer";
export type Permission =
  | "organization:read"
  | "organization:update"
  | "members:read"
  | "members:manage"
  | "audit:read"
  | "services:read"
  | "services:manage"
  | "leads:read"
  | "leads:write";

export interface Me {
  user: { id: string; email: string; full_name: string; email_verified: boolean };
  organizations: { organization_id: string; name: string; role: Role }[];
  active_organization_id: string | null;
  role: Role | null;
  permissions: Permission[];
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  country_code: string | null;
  timezone: string;
  website_url: string | null;
  postal_address: string | null;
}

export interface Member {
  id: string;
  user_id: string;
  full_name: string;
  email: string;
  role: Role;
  joined_at: string;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  expired: boolean;
}

export interface InvitationPreview {
  organization_name: string;
  email: string;
  role: Role;
  account_exists: boolean;
}

export interface AuditEntry {
  id: string;
  actor_email: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface Overview {
  member_count: number;
  pending_invitation_count: number;
  leads: Record<LeadStatus, number>;
  setup: {
    email_verified: boolean;
    sender_details_complete: boolean;
    team_invited: boolean;
    service_added: boolean;
    lead_added: boolean;
  };
  recent_activity: AuditEntry[] | null;
}

export interface UserSession {
  id: string;
  current: boolean;
  ip_address: string | null;
  user_agent: string | null;
  created_at: string;
  last_seen_at: string;
}

export interface Service {
  id: string;
  name: string;
  description: string;
  problems: string[];
  ideal_customer: string | null;
  page_url: string | null;
  archived_at: string | null;
}

export type LeadStatus = "new" | "qualified" | "not_a_fit";

export interface Lead {
  id: string;
  name: string;
  website_url: string | null;
  domain: string | null;
  phone: string | null;
  address: string | null;
  locality: string | null;
  region: string | null;
  postcode: string | null;
  country_code: string | null;
  category: string | null;
  status: LeadStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export type Confidence = "high" | "medium" | "low";

export interface LeadSource {
  provider: string;
  reference: string;
  source_url: string | null;
  source_date: string | null;
  confidence: Confidence | null;
  confidence_reasons: string[];
  record: Record<string, string>;
  collected_at: string;
}

export interface LeadDetail extends Lead {
  sources: LeadSource[];
}

export type JobStatus = "queued" | "running" | "paused" | "succeeded" | "failed" | "cancelled";

export interface Job {
  id: string;
  kind: "lead_import" | "lead_discovery" | "website_research";
  status: JobStatus;
  title: string;
  done: number;
  total: number;
  result: {
    created?: number;
    duplicate?: number;
    removed_before?: number;
    skipped?: number;
    complete?: number;
    unreadable?: number;
    problem_count?: number;
    problems?: { row: number; message: string }[];
  };
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface ImportPreview {
  headers: string[];
  row_count: number;
  sample: string[][];
  mapping: Record<string, number>;
}

export interface DiscoveryProvider {
  name: string;
  label: string;
  licence: string;
  coverage: { country_code: string; as_of: string; business_count: number }[];
}

export interface DiscoveryPreview {
  count: number;
  more: boolean;
  sample: {
    name: string;
    website_url: string | null;
    locality: string | null;
    category: string | null;
    source_url: string | null;
    source_date: string | null;
    confidence: Confidence | null;
    confidence_reasons: string[];
    existing_lead_id: string | null;
  }[];
}

export interface ResearchStarted {
  job: Job;
  skipped: number;
}

export interface ResearchSummary {
  id: string;
  status: "collecting" | "paused" | "complete" | "unreadable" | "stopped";
  created_at: string;
  finished_at: string | null;
  problem_count: number;
}

export interface ResearchPage {
  id: string;
  kind: string;
  url: string;
  problem_message: string | null;
  visited_at: string;
  has_phone_image: boolean;
  has_desktop_image: boolean;
}

export interface ResearchFinding {
  code: string;
  category: "speed" | "mobile" | "links" | "seo" | "usability" | "security" | "enquiries";
  outcome: "problem" | "passed" | "not_tested";
  title: string;
  explanation: string;
  importance: 1 | 2 | 3;
  confidence: number | null;
  confidence_reason: string | null;
  evidence: { url: string; observed: string }[];
}

export interface ResearchReport extends ResearchSummary {
  lead_id: string;
  requested_url: string;
  final_url: string;
  problem_code: string | null;
  problem_message: string | null;
  site: {
    title: string | null;
    description: string | null;
    heading: string | null;
    language: string | null;
    social: Record<string, string>;
    redirects: string[];
  };
  pages: ResearchPage[];
  findings: ResearchFinding[];
  suggestions: {
    service_id: string;
    service_name: string;
    relevance: number;
    reasons: { finding_code: string; text: string }[];
  }[];
  has_services: boolean;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

let activeOrganizationId: string | null = null;

/** The workspace this tab is showing. The server rejects requests if it is no longer active. */
export function setActiveOrganization(id: string | null) {
  activeOrganizationId = id;
}

export async function api<T = void>(
  path: string,
  { method = "GET", body }: { method?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-Zovapex-Client": "web" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (activeOrganizationId) headers["X-Organization-Id"] = activeOrganizationId;

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network_error", "Could not reach Zovapex. Check your connection.");
  }
  if (response.ok) {
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }
  const error = await response
    .json()
    .then((data) => data?.error)
    .catch(() => null);
  throw new ApiError(
    response.status,
    error?.code ?? "unavailable",
    error?.message ?? "Zovapex is not responding. Try again in a moment.",
    error?.fields,
  );
}
