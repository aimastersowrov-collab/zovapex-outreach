"use client";

import { useQuery } from "@tanstack/react-query";
import { UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, FormError, LoadError, Notice, PageHeader, Panel, Skeleton } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { api, type Invitation, type Member, type Role } from "@/lib/api";
import { formatDate, grantableRoles, roleLabel } from "@/lib/format";
import { useCan, useEnterWorkspace, useMe, useSave } from "@/lib/hooks";

export default function TeamPage() {
  const me = useMe().data!;
  const canManage = useCan("members:manage");
  const [inviting, setInviting] = useState(false);
  const [notice, setNotice] = useState<{ tone: "success" | "warning"; text: string } | null>(null);
  return (
    <>
      <PageHeader title="Team" description="People who can use this workspace, and what each of them can do." />
      <div className="space-y-6">
        {notice && <Notice tone={notice.tone}>{notice.text}</Notice>}
        <Members
          action={
            canManage && (
              <Button onClick={() => setInviting(true)} disabled={!me.user.email_verified}>
                <UserPlus size={16} aria-hidden /> Invite
              </Button>
            )
          }
        />
        {canManage && <Invitations />}
      </div>
      {inviting && (
        <InviteDialog
          onClose={() => setInviting(false)}
          onInvited={(invitation) => {
            setInviting(false);
            setNotice(
              invitation.email_queued
                ? { tone: "success", text: `Invitation on its way to ${invitation.email}.` }
                : {
                    tone: "warning",
                    text: `The invitation for ${invitation.email} is saved, but the email could not be sent. Invite them again in a few minutes.`,
                  },
            );
          }}
        />
      )}
    </>
  );
}

function Members({ action }: { action: React.ReactNode }) {
  const me = useMe().data!;
  const canManage = useCan("members:manage");
  const members = useQuery({ queryKey: ["members"], queryFn: () => api<Member[]>("/members") });
  const [removing, setRemoving] = useState<Member | null>(null);
  const changeRole = useSave(
    ({ id, role }: { id: string; role: Role }) => api(`/members/${id}`, { method: "PATCH", body: { role } }),
    ["members", "me", "overview", "audit-logs"],
  );
  const roles = grantableRoles(me.role);
  return (
    <Panel title="Members" action={action}>
      {changeRole.error && (
        <div className="p-4">
          <Notice tone="danger">{changeRole.error.message}</Notice>
        </div>
      )}
      {members.isPending ? (
        <Skeleton />
      ) : members.isError ? (
        <LoadError error={members.error} onRetry={() => members.refetch()} />
      ) : (
        <ul className="divide-y divide-line">
          {members.data.map((member) => {
            const self = member.user_id === me.user.id;
            const editable = canManage && roles.some((role) => role.value === member.role);
            return (
              <li key={member.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="truncate font-semibold text-ink">
                    {member.full_name} {self && <Badge>You</Badge>}
                  </p>
                  <p className="truncate text-sm text-muted">
                    {member.email} · joined {formatDate(member.joined_at)}
                  </p>
                </div>
                {editable ? (
                  <select
                    aria-label={`Role of ${member.full_name}`}
                    value={member.role}
                    disabled={changeRole.isPending}
                    onChange={(event) => changeRole.mutate({ id: member.id, role: event.target.value as Role })}
                    className="rounded-control border border-line-strong bg-surface px-2 py-1.5 text-sm text-ink"
                  >
                    {roles.map((role) => (
                      <option key={role.value} value={role.value}>
                        {role.label}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="text-sm">{roleLabel(member.role)}</span>
                )}
                {(editable || self) && (
                  <Button variant="quiet" onClick={() => setRemoving(member)}>
                    {self ? "Leave" : "Remove"}
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {removing && <RemoveDialog member={removing} onClose={() => setRemoving(null)} />}
    </Panel>
  );
}

function RemoveDialog({ member, onClose }: { member: Member; onClose: () => void }) {
  const self = useMe().data!.user.id === member.user_id;
  const enter = useEnterWorkspace();
  const remove = useSave(
    () => api(`/members/${member.id}`, { method: "DELETE" }),
    self ? [] : ["members", "overview", "audit-logs"],
  );
  return (
    <Dialog title={self ? "Leave this workspace?" : `Remove ${member.full_name}?`} onClose={onClose}>
      <p className="mb-5">
        {self ? "You lose access immediately." : `${member.email} loses access immediately.`} Their past activity stays
        in the log. Coming back needs a new invitation.
      </p>
      <FormError error={remove.error} />
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button
          variant="danger"
          busy={remove.isPending}
          onClick={() => remove.mutate(undefined, { onSuccess: () => (self ? enter("/workspaces/new") : onClose()) })}
        >
          {self ? "Leave workspace" : "Remove"}
        </Button>
      </div>
    </Dialog>
  );
}

function Invitations() {
  const invitations = useQuery({ queryKey: ["invitations"], queryFn: () => api<Invitation[]>("/invitations") });
  const revoke = useSave(
    (id: string) => api(`/invitations/${id}`, { method: "DELETE" }),
    ["invitations", "overview", "audit-logs"],
  );
  return (
    <Panel title="Pending invitations">
      {revoke.error && (
        <div className="p-4">
          <Notice tone="danger">{revoke.error.message}</Notice>
        </div>
      )}
      {invitations.isPending ? (
        <Skeleton rows={2} />
      ) : invitations.isError ? (
        <LoadError error={invitations.error} onRetry={() => invitations.refetch()} />
      ) : invitations.data.length === 0 ? (
        <p className="px-5 py-4 text-muted">Nobody is waiting to join.</p>
      ) : (
        <ul className="divide-y divide-line">
          {invitations.data.map((invitation) => (
            <li key={invitation.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
              <div className="min-w-0 flex-1 basis-56">
                <p className="truncate font-semibold text-ink">{invitation.email}</p>
                <p className="text-sm text-muted">
                  {roleLabel(invitation.role)} ·{" "}
                  {invitation.expired ? "expired" : `expires ${formatDate(invitation.expires_at)}`}
                </p>
              </div>
              {invitation.expired && <Badge tone="warning">Expired</Badge>}
              <Button
                variant="quiet"
                aria-label={`Revoke invitation for ${invitation.email}`}
                busy={revoke.isPending && revoke.variables === invitation.id}
                onClick={() => revoke.mutate(invitation.id)}
              >
                Revoke
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

type Invited = Invitation & { email_queued: boolean };

function InviteDialog({ onClose, onInvited }: { onClose: () => void; onInvited: (invitation: Invited) => void }) {
  const roles = grantableRoles(useMe().data!.role);
  const [role, setRole] = useState<Role>("member");
  const invite = useSave(
    (body: { email: string; role: Role }) => api<Invited>("/invitations", { method: "POST", body }),
    ["invitations", "overview", "audit-logs"],
  );
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = String(new FormData(event.currentTarget).get("email"));
    invite.mutate({ email, role }, { onSuccess: onInvited });
  }
  return (
    <Dialog title="Invite a teammate" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <TextField label="Email" name="email" type="email" required autoFocus error={invite.error?.fields.email} />
        <SelectField
          label="Role"
          value={role}
          onChange={(event) => setRole(event.target.value as Role)}
          hint={roles.find((item) => item.value === role)?.description}
        >
          {roles.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </SelectField>
        <FormError error={invite.error} />
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={invite.isPending}>
            Send invitation
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
