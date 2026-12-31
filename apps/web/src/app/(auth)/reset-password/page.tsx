"use client";

import type { FormEvent } from "react";

import { Button, ButtonLink } from "@/components/ui/button";
import { FormError, Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api } from "@/lib/api";
import { useHashToken, useSave } from "@/lib/hooks";

export default function ResetPasswordPage() {
  const token = useHashToken();
  const reset = useSave((password: string) => api("/auth/reset-password", { method: "POST", body: { token, password } }));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    reset.mutate(String(new FormData(event.currentTarget).get("password")));
  }
  if (reset.isSuccess) {
    return (
      <>
        <h1 className="mb-2 text-2xl">Password changed</h1>
        <p className="mb-6">You have been signed out everywhere. Sign in with your new password.</p>
        <ButtonLink href="/login">Sign in</ButtonLink>
      </>
    );
  }
  return (
    <>
      <h1 className="mb-6 text-2xl">Choose a new password</h1>
      {token === null || reset.error?.code === "token_invalid" ? (
        <div className="space-y-5">
          <Notice tone="danger">This link has expired or was already used.</Notice>
          <ButtonLink href="/forgot-password">Request a new link</ButtonLink>
        </div>
      ) : (
        <form method="post" onSubmit={submit} className="space-y-4">
          <TextField
            label="New password"
            name="password"
            type="password"
            autoComplete="new-password"
            required
            minLength={12}
            maxLength={128}
            hint="At least 12 characters."
            error={reset.error?.fields.password}
          />
          <FormError error={reset.error} />
          <Button type="submit" className="w-full" busy={reset.isPending}>
            Change password
          </Button>
        </form>
      )}
    </>
  );
}
