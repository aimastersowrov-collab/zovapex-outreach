import type { AuditEntry, Job, JobStatus, LeadStatus, ResearchFinding, ResearchSummary, Role } from "./api";

export const ROLES: { value: Role; label: string; description: string }[] = [
  { value: "owner", label: "Owner", description: "Everything, including other owners" },
  { value: "admin", label: "Admin", description: "Workspace settings, team and activity log" },
  { value: "manager", label: "Manager", description: "Services, leads, and later campaigns and approvals" },
  { value: "member", label: "Member", description: "Finds, imports and edits leads" },
  { value: "viewer", label: "Viewer", description: "Read only" },
];

export function roleLabel(role: Role) {
  return ROLES.find((item) => item.value === role)?.label ?? role;
}

/** Roles that `actor` may grant. The server enforces the same rule. */
export function grantableRoles(actor: Role | null) {
  return ROLES.slice(actor ? ROLES.findIndex((item) => item.value === actor) : ROLES.length);
}

export function formatDateTime(iso: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    new Date(iso),
  );
}

export function formatDate(iso: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(iso));
}

/** A calendar date such as 2026-12-01, which must not shift with the reader's time zone. */
export function formatDay(day: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(day));
}

export function formatNumber(value: number) {
  return new Intl.NumberFormat("en").format(value);
}

export const LEAD_STATUSES: { value: LeadStatus; label: string }[] = [
  { value: "new", label: "New" },
  { value: "qualified", label: "Qualified" },
  { value: "not_a_fit", label: "Not a fit" },
];

export function leadStatusLabel(status: string) {
  return LEAD_STATUSES.find((item) => item.value === status)?.label ?? status;
}

export const JOB_STATUSES: Record<JobStatus, { label: string; tone: "success" | "warning" | "danger" | "neutral" }> = {
  queued: { label: "Waiting", tone: "neutral" },
  running: { label: "Running", tone: "neutral" },
  paused: { label: "Paused", tone: "warning" },
  succeeded: { label: "Finished", tone: "success" },
  failed: { label: "Stopped", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

/** What a job has done so far, leaving out anything that did not happen. */
export function describeJob({ kind, result }: Job) {
  if (kind === "website_research") {
    const parts = [`${formatNumber(result.complete ?? 0)} researched`];
    if (result.unreadable) parts.push(`${formatNumber(result.unreadable)} could not be read`);
    if (result.skipped) parts.push(`${formatNumber(result.skipped)} deleted meanwhile`);
    return parts.join(", ");
  }
  const parts = [`${formatNumber(result.created ?? 0)} added`];
  if (result.duplicate) parts.push(`${formatNumber(result.duplicate)} already in your leads`);
  if (result.removed_before) parts.push(`${formatNumber(result.removed_before)} deleted earlier, so not added`);
  if (result.skipped) parts.push(`${formatNumber(result.skipped)} without a name`);
  return parts.join(", ");
}

export const REPORT_STATUSES: Record<
  ResearchSummary["status"],
  { label: string; tone: "success" | "warning" | "neutral" }
> = {
  collecting: { label: "Researching", tone: "neutral" },
  paused: { label: "Paused", tone: "warning" },
  complete: { label: "Complete", tone: "success" },
  unreadable: { label: "Could not be read", tone: "warning" },
  stopped: { label: "Stopped", tone: "neutral" },
};

export const FINDING_CATEGORIES: Record<ResearchFinding["category"], string> = {
  speed: "Speed",
  mobile: "Mobile",
  links: "Links",
  seo: "Search",
  usability: "Usability",
  security: "Security",
  enquiries: "Enquiries",
};

/** "https://www.example.com/about/" as "example.com/about". */
export function shortUrl(url: string) {
  const short = url.replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "");
  return short.length > 70 ? `${short.slice(0, 67)}…` : short;
}

const FIELD_NAMES: Record<string, string> = {
  name: "name",
  country_code: "country",
  timezone: "time zone",
  website_url: "website",
  postal_address: "postal address",
  phone: "phone",
  address: "address",
  locality: "city",
  region: "state",
  postcode: "postcode",
  category: "category",
  status: "status",
  notes: "notes",
};

/** What happened, phrased to follow the actor's email address. */
export function describeActivity({ action, details }: AuditEntry): string {
  const text = (key: string) => String(details[key] ?? "");
  switch (action) {
    case "organization.created":
      return `created the workspace ${text("name")}`;
    case "organization.updated": {
      const fields = Array.isArray(details.fields) ? details.fields.map(String) : [];
      return `changed the workspace ${fields.map((f) => FIELD_NAMES[f] ?? f).join(", ")}`;
    }
    case "invitation.created":
      return `invited ${text("email")} as ${text("role")}`;
    case "invitation.revoked":
      return `revoked the invitation for ${text("email")}`;
    case "invitation.accepted":
      return `joined as ${text("role")}`;
    case "member.role_changed":
      return `changed a role from ${text("from")} to ${text("to")}`;
    case "member.removed":
      return `removed a ${text("role")}`;
    case "member.left":
      return "left the workspace";
    case "auth.signed_in":
      return "signed in";
    case "auth.password_changed":
      return "changed their password";
    case "auth.password_reset":
      return "reset their password";
    case "service.created":
    case "service.updated":
    case "service.archived":
    case "service.restored":
      return `${action.slice("service.".length)} the service ${text("name")}`;
    case "lead.created":
      return `added the lead ${text("name")}`;
    case "lead.updated": {
      const fields = Array.isArray(details.fields) ? details.fields.map(String) : [];
      return `changed ${text("name")}: ${fields.map((f) => FIELD_NAMES[f] ?? f).join(", ")}`;
    }
    case "lead.deleted":
      return `deleted the lead ${text("name")}`;
    case "lead.status_changed":
      return `marked ${text("count")} ${details.count === 1 ? "lead" : "leads"} as ${leadStatusLabel(text("to")).toLowerCase()}`;
    case "job.created":
      return `started: ${text("title")}`;
    case "job.paused":
    case "job.resumed":
    case "job.cancelled":
      return `${action.slice("job.".length)}: ${text("title")}`;
    case "job.succeeded":
      return `finished: ${text("title")}`;
    case "job.failed":
      return `stopped with a problem: ${text("title")}`;
    default:
      return action;
  }
}

/** Only same-site paths. Anything else could send a freshly signed-in user elsewhere. */
export function safeNextPath(value: string | null): string {
  if (!value || !/^\/(?![/\\])/.test(value) || /[\u0000-\u001f\\]/.test(value)) return "/dashboard";
  return value;
}

export function describeDevice(userAgent: string | null) {
  if (!userAgent) return "Unknown device";
  const browser =
    [
      ["Edg/", "Edge"],
      ["OPR/", "Opera"],
      ["Firefox/", "Firefox"],
      ["Chrome/", "Chrome"],
      ["Safari/", "Safari"],
    ].find(([token]) => userAgent.includes(token!))?.[1] ?? "Browser";
  const system = [
    ["iPhone", "iPhone"],
    ["iPad", "iPad"],
    ["Android", "Android"],
    ["Windows", "Windows"],
    ["Mac OS X", "Mac"],
    ["Linux", "Linux"],
  ].find(([token]) => userAgent.includes(token!))?.[1];
  return system ? `${browser} on ${system}` : browser;
}
