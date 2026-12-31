"use client";

import { Button, ButtonLink } from "@/components/ui/button";
import { FormError, Notice } from "@/components/ui/feedback";
import { api } from "@/lib/api";
import { useHashToken, useSave } from "@/lib/hooks";

export default function VerifyEmailPage() {
  const token = useHashToken();
  // A click rather than an automatic request: mail scanners open links and would use it up.
  const verify = useSave(() => api("/auth/verify-email", { method: "POST", body: { token } }));
  if (verify.isSuccess) {
    return (
      <>
        <h1 className="mb-2 text-2xl">Email verified</h1>
        <p className="mb-6">You can now invite your team.</p>
        <ButtonLink href="/dashboard">Open dashboard</ButtonLink>
      </>
    );
  }
  return (
    <>
      <h1 className="mb-6 text-2xl">Verify your email</h1>
      {token === null || verify.error?.code === "token_invalid" ? (
        <div className="space-y-5">
          <Notice tone="danger">
            This link has expired or was already used. Sign in to check your account or get a new link.
          </Notice>
          <ButtonLink href="/dashboard">Continue</ButtonLink>
        </div>
      ) : (
        <div className="space-y-4">
          <FormError error={verify.error} />
          <Button className="w-full" busy={verify.isPending} disabled={!token} onClick={() => verify.mutate()}>
            Verify email address
          </Button>
        </div>
      )}
    </>
  );
}
