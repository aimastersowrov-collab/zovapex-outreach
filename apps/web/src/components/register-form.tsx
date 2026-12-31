"use client";

import type { FormEvent } from "react";

import { api } from "@/lib/api";
import { useEnterWorkspace, useSave } from "@/lib/hooks";

import { Button } from "./ui/button";
import { FormError } from "./ui/feedback";
import { TextField } from "./ui/field";

/** Used for a new workspace, and for joining one when `invitation` is given. */
export function RegisterForm({ invitation }: { invitation?: { token: string; email: string } }) {
  const enter = useEnterWorkspace();
  const register = useSave((body: object) => api("/auth/register", { method: "POST", body }));
  const errors = register.error?.fields ?? {};
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    register.mutate(invitation ? { ...values, invitation_token: invitation.token } : values, {
      onSuccess: () => enter(),
    });
  }
  return (
    <form method="post" onSubmit={submit} className="space-y-4">
      <TextField
        label="Your name"
        name="full_name"
        autoComplete="name"
        required
        maxLength={120}
        error={errors.full_name}
      />
      <TextField
        label="Work email"
        name="email"
        type="email"
        autoComplete="email"
        required
        defaultValue={invitation?.email}
        readOnly={Boolean(invitation)}
        error={errors.email}
      />
      {!invitation && (
        <TextField
          label="Workspace name"
          name="organization_name"
          autoComplete="organization"
          required
          maxLength={120}
          hint="Usually your company. You can change it later."
          error={errors.organization_name}
        />
      )}
      <TextField
        label="Password"
        name="password"
        type="password"
        autoComplete="new-password"
        required
        minLength={12}
        maxLength={128}
        hint="At least 12 characters. A few unrelated words work well."
        error={errors.password}
      />
      <FormError error={register.error} />
      <Button type="submit" className="w-full" busy={register.isPending || register.isSuccess}>
        {invitation ? "Create account and join" : "Create account"}
      </Button>
    </form>
  );
}
