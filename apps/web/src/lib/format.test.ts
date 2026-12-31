import { describe, expect, it } from "vitest";

import type { AuditEntry, Job } from "./api";
import { describeActivity, describeDevice, describeJob, formatDay, grantableRoles, safeNextPath } from "./format";

describe("safeNextPath", () => {
  it.each(["/team", "/invite#token=abc", "/activity?x=1"])("keeps %s", (path) => {
    expect(safeNextPath(path)).toBe(path);
  });
  it.each([null, "", "https://evil.example", "//evil.example", "/\\evil.example", "/\t/evil.example", "javascript:alert(1)"])(
    "replaces %j",
    (path) => {
      expect(safeNextPath(path)).toBe("/dashboard");
    },
  );
});

describe("grantableRoles", () => {
  it("never offers a role above the actor's own", () => {
    expect(grantableRoles("owner")).toHaveLength(5);
    expect(grantableRoles("admin").map((role) => role.value)).not.toContain("owner");
    expect(grantableRoles(null)).toEqual([]);
  });
});

describe("describeActivity", () => {
  const entry = (action: string, details = {}): AuditEntry => ({
    id: "1",
    actor_email: null,
    action,
    target_type: null,
    target_id: null,
    details,
    ip_address: null,
    created_at: "",
  });
  it("names changed fields in plain words", () => {
    expect(describeActivity(entry("organization.updated", { fields: ["postal_address", "country_code"] }))).toBe(
      "changed the workspace postal address, country",
    );
  });
  it("falls back to the raw action", () => {
    expect(describeActivity(entry("future.action"))).toBe("future.action");
  });
});

it("says what a job did and leaves out what did not happen", () => {
  const job = (result: Job["result"]) => describeJob({ result } as Job);
  expect(job({})).toBe("0 added");
  expect(job({ created: 1200, duplicate: 3, removed_before: 0, skipped: 1 })).toBe(
    "1,200 added, 3 already in your leads, 1 without a name",
  );
});

it("keeps calendar dates on their own day in every time zone", () => {
  expect(formatDay("2026-12-01")).toContain("1");
  expect(formatDay("2026-12-01")).not.toContain("30");
});

it("tells Edge from Chrome", () => {
  expect(describeDevice("Mozilla/5.0 (Windows NT 10.0) Chrome/140 Safari/537 Edg/140")).toBe("Edge on Windows");
});
