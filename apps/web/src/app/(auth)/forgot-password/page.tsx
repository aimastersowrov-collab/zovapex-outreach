"use client";

import Link from "next/link";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { FormError, Notice } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api } from "@/lib/api";
import { useSave } from "@/lib/hooks";

export default function ForgotPasswordPage() {
  const request = useSave((email: string) => api("/auth/forgot-password", { method: "POST", body: { email } }));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    request.mutate(String(new FormData(event.currentTarget).get("email")));
  }
  return (
    <>
      <h1 className="mb-2 text-2xl">Reset your password</h1>
      <p className="mb-6">Enter your email address and we will send you a link that works for one hour.</p>
      {request.isSuccess ? (
        <Notice tone="success">If {request.variables} has an account, a reset link is on its way.</Notice>
      ) : (
        <form method="post" onSubmit={submit} className="space-y-4">
          <TextField
            label="Email"
            name="email"
            type="email"
            autoComplete="email"
            required
            error={request.error?.fields.email}
          />
          <FormError error={request.error} />
          <Button type="submit" className="w-full" busy={request.isPending}>
            Send reset link
          </Button>
        </form>
      )}
      <p className="mt-6 text-sm">
        <Link href="/login" className="font-semibold text-accent hover:underline">
          Back to sign in
        </Link>
      </p>
    </>
  );
}
