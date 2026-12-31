"use client";

import { useQuery } from "@tanstack/react-query";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Badge, FormError, LoadError, Notice, Panel, Skeleton } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api, type UserSession } from "@/lib/api";
import { describeDevice, formatDateTime } from "@/lib/format";
import { useMe, useSave } from "@/lib/hooks";

export default function AccountPage() {
  return (
    <div className="space-y-6">
      <Profile />
      <Password />
      <Sessions />
    </div>
  );
}

function Profile() {
  const { user } = useMe().data!;
  const save = useSave((full_name: string) => api("/me", { method: "PATCH", body: { full_name } }), ["me", "members"]);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(String(new FormData(event.currentTarget).get("full_name")));
  }
  return (
    <Panel title="Profile">
      <form onSubmit={submit} className="max-w-md space-y-4 p-5">
        <TextField
          label="Name"
          name="full_name"
          autoComplete="name"
          required
          maxLength={120}
          defaultValue={user.full_name}
          error={save.error?.fields.full_name}
        />
        <TextField label="Email" value={user.email} readOnly />
        <FormError error={save.error} />
        {save.isSuccess && <Notice tone="success">Name saved.</Notice>}
        <Button type="submit" busy={save.isPending}>
          Save name
        </Button>
      </form>
    </Panel>
  );
}

function Password() {
  const change = useSave(
    (body: { current_password: string; new_password: string }) => api("/me/password", { method: "POST", body }),
    ["sessions", "audit-logs"],
  );
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    change.mutate(
      { current_password: String(form.get("current")), new_password: String(form.get("new")) },
      { onSuccess: () => element.reset() },
    );
  }
  return (
    <Panel title="Password" description="Changing it signs you out everywhere else.">
      <form onSubmit={submit} className="max-w-md space-y-4 p-5">
        <TextField
          label="Current password"
          name="current"
          type="password"
          autoComplete="current-password"
          required
          error={change.error?.fields.current_password}
        />
        <TextField
          label="New password"
          name="new"
          type="password"
          autoComplete="new-password"
          required
          minLength={12}
          maxLength={128}
          hint="At least 12 characters."
          error={change.error?.fields.new_password}
        />
        <FormError error={change.error} />
        {change.isSuccess && <Notice tone="success">Password changed.</Notice>}
        <Button type="submit" busy={change.isPending}>
          Change password
        </Button>
      </form>
    </Panel>
  );
}

function Sessions() {
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api<UserSession[]>("/me/sessions") });
  const revoke = useSave((id: string) => api(`/me/sessions/${id}`, { method: "DELETE" }), ["sessions"]);
  return (
    <Panel title="Where you are signed in" description="Sign out any device you do not recognise.">
      {revoke.error && (
        <div className="p-4">
          <Notice tone="danger">{revoke.error.message}</Notice>
        </div>
      )}
      {sessions.isPending ? (
        <Skeleton rows={2} />
      ) : sessions.isError ? (
        <LoadError error={sessions.error} onRetry={() => sessions.refetch()} />
      ) : (
        <ul className="divide-y divide-line">
          {sessions.data.map((session) => (
            <li key={session.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5">
              <div>
                <p className="font-semibold text-ink">
                  {describeDevice(session.user_agent)} {session.current && <Badge tone="success">This device</Badge>}
                </p>
                <p className="text-sm text-muted">
                  {session.ip_address} · last active {formatDateTime(session.last_seen_at)}
                </p>
              </div>
              {!session.current && (
                <Button
                  variant="secondary"
                  busy={revoke.isPending && revoke.variables === session.id}
                  onClick={() => revoke.mutate(session.id)}
                >
                  Sign out
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
