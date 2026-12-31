"use client";

import { useQuery } from "@tanstack/react-query";

import { RegisterForm } from "@/components/register-form";
import { Button, ButtonLink } from "@/components/ui/button";
import { FormError, LoadError, Notice, Skeleton } from "@/components/ui/feedback";
import { api, ApiError, type InvitationPreview, type Me } from "@/lib/api";
import { roleLabel } from "@/lib/format";
import { useEnterWorkspace, useHashToken, useSave } from "@/lib/hooks";

export default function InvitePage() {
  const token = useHashToken();
  const invitation = useQuery({
    queryKey: ["invitation", token],
    enabled: Boolean(token),
    queryFn: () => api<InvitationPreview>("/invitations/preview", { method: "POST", body: { token } }),
  });
  const unusable =
    token === null || (invitation.error instanceof ApiError && invitation.error.code === "invitation_invalid");
  if (unusable) {
    return (
      <>
        <h1 className="mb-6 text-2xl">Invitation</h1>
        <Notice tone="danger">
          This invitation has expired or was already used. Ask the person who invited you for a new one.
        </Notice>
      </>
    );
  }
  if (invitation.isError) return <LoadError error={invitation.error} onRetry={() => invitation.refetch()} />;
  if (!token || !invitation.data) return <Skeleton rows={4} />;

  const { organization_name, email, role, account_exists } = invitation.data;
  return (
    <>
      <h1 className="mb-2 text-2xl">Join {organization_name}</h1>
      <p className="mb-6">
        You are invited as {roleLabel(role)}, using <strong className="text-ink">{email}</strong>.
      </p>
      {account_exists ? <Accept token={token} email={email} /> : <RegisterForm invitation={{ token, email }} />}
    </>
  );
}

function Accept({ token, email }: { token: string; email: string }) {
  const enter = useEnterWorkspace();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/me") });
  const accept = useSave(() => api("/invitations/accept", { method: "POST", body: { token } }));
  if (me.isPending) return <Skeleton rows={1} />;
  if (me.data?.user.email === email) {
    return (
      <div className="space-y-4">
        <FormError error={accept.error} />
        <Button
          className="w-full"
          busy={accept.isPending || accept.isSuccess}
          onClick={() => accept.mutate(undefined, { onSuccess: () => enter() })}
        >
          Accept invitation
        </Button>
      </div>
    );
  }
  const next = encodeURIComponent(`/invite#token=${token}`);
  return (
    <div className="space-y-4">
      {me.data && <Notice tone="warning">You are signed in as {me.data.user.email}.</Notice>}
      <ButtonLink href={`/login?next=${next}`} className="w-full">
        Sign in as {email}
      </ButtonLink>
    </div>
  );
}
