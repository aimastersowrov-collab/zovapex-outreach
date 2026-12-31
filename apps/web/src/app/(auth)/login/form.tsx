"use client";

import Link from "next/link";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/feedback";
import { TextField } from "@/components/ui/field";
import { api } from "@/lib/api";
import { useEnterWorkspace, useSave } from "@/lib/hooks";

export function LoginForm({ next }: { next: string }) {
  const enter = useEnterWorkspace();
  const signIn = useSave((body: object) => api("/auth/login", { method: "POST", body }));
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    signIn.mutate(Object.fromEntries(new FormData(event.currentTarget)), { onSuccess: () => enter(next) });
  }
  return (
    <>
      <h1 className="mb-6 text-2xl">Sign in</h1>
      <form method="post" onSubmit={submit} className="space-y-4">
        <TextField
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          required
          error={signIn.error?.fields.email}
        />
        <TextField label="Password" name="password" type="password" autoComplete="current-password" required />
        <FormError error={signIn.error} />
        <Button type="submit" className="w-full" busy={signIn.isPending || signIn.isSuccess}>
          Sign in
        </Button>
      </form>
      <p className="mt-6 flex justify-between text-sm">
        <Link href="/register" className="font-semibold text-accent hover:underline">
          Create an account
        </Link>
        <Link href="/forgot-password" className="text-body hover:underline">
          Forgot your password?
        </Link>
      </p>
    </>
  );
}
