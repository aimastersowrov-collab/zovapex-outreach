import { afterEach, expect, it, vi } from "vitest";

import { api, setActiveOrganization } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
  setActiveOrganization(null);
});

function respond(status: number, body: string) {
  const fetch = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(
    async () => new Response(status === 204 ? null : body, { status }),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

it("sends the CSRF header and the workspace this tab shows", async () => {
  const fetch = respond(204, "");
  setActiveOrganization("org-1");
  await expect(api("/me", { method: "PATCH", body: { a: 1 } })).resolves.toBeUndefined();
  expect(fetch.mock.calls[0]![1].headers).toMatchObject({
    "X-Zovapex-Client": "web",
    "X-Organization-Id": "org-1",
  });
});

it("exposes the server's error code and fields", async () => {
  respond(422, JSON.stringify({ error: { code: "weak_password", message: "No", fields: { password: "No" } } }));
  await expect(api("/x")).rejects.toMatchObject({ code: "weak_password", fields: { password: "No" } });
});

it("explains gateway errors that are not JSON", async () => {
  respond(502, "<html>Bad gateway</html>");
  await expect(api("/x")).rejects.toMatchObject({ status: 502, code: "unavailable" });
});

it("explains network failures", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("failed")));
  await expect(api("/x")).rejects.toMatchObject({ code: "network_error" });
});
