"use client";

import { useEffect, type FormEvent } from "react";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { FormError, LoadError, Panel, Skeleton } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api, ApiError } from "@/lib/api";
import { roleLabel } from "@/lib/format";
import { useEnterWorkspace, useMe, useSave } from "@/lib/hooks";

export default function NewWorkspacePage() {
  const me = useMe();
  const enter = useEnterWorkspace();
  const signedOut = me.error instanceof ApiError && me.error.status === 401;
  useEffect(() => {
    if (signedOut) window.location.replace("/login?next=/workspaces/new");
  }, [signedOut]);
  const open = useSave((id: string) =>
    api("/organizations/switch", { method: "POST", body: { organization_id: id } }),
  );
  const create = useSave((name: string) => api("/organizations", { method: "POST", body: { name } }));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    create.mutate(String(new FormData(event.currentTarget).get("name")), { onSuccess: () => enter() });
  }
  return (
    <main className="mx-auto max-w-md space-y-6 px-5 py-10 sm:py-20">
      <Logo />
      {me.isError && !signedOut ? (
        <LoadError error={me.error} onRetry={() => me.refetch()} />
      ) : !me.data ? (
        <Skeleton />
      ) : (
        <>
          {me.data.organizations.length > 0 && (
            <Panel title="Your workspaces">
              <ul className="divide-y divide-line">
                {me.data.organizations.map((organization) => (
                  <li key={organization.organization_id} className="flex items-center justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-ink">{organization.name}</p>
                      <p className="text-sm text-muted">{roleLabel(organization.role)}</p>
                    </div>
                    <Button
                      variant="secondary"
                      busy={open.isPending}
                      onClick={() => open.mutate(organization.organization_id, { onSuccess: () => enter() })}
                    >
                      Open
                    </Button>
                  </li>
                ))}
              </ul>
              <FormError error={open.error} />
            </Panel>
          )}
          <Panel title="Create a workspace" description="Leads, campaigns and team are separate in each workspace.">
            <form method="post" onSubmit={submit} className="space-y-4 p-5">
              <TextField
                label="Workspace name"
                name="name"
                required
                maxLength={120}
                error={create.error?.fields.name}
              />
              <FormError error={create.error} />
              <Button type="submit" busy={create.isPending || create.isSuccess}>
                Create workspace
              </Button>
            </form>
          </Panel>
        </>
      )}
    </main>
  );
}
