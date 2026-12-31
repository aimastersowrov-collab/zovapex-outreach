import type { AuditEntry, Role } from "./api";

export const ROLES: { value: Role; label: string; description: string }[] = [
  { value: "owner", label: "Owner", description: "Everything, including other owners" },
  { value: "admin", label: "Admin", description: "Workspace settings, team and activity log" },
  { value: "manager", label: "Manager", description: "Will run campaigns and approve emails" },
  { value: "member", label: "Member", description: "Will work leads and edit drafts" },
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

const FIELD_NAMES: Record<string, string> = {
  name: "name",
  country_code: "country",
  timezone: "time zone",
  website_url: "website",
  postal_address: "postal address",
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
