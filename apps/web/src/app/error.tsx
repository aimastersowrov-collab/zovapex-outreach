"use client";

import { Button } from "@/components/ui/button";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="mx-auto max-w-md px-6 py-32">
      <h1 className="text-2xl">This page failed to load</h1>
      <p className="mt-2 mb-6">Nothing you saved was lost. Try loading it again.</p>
      <Button onClick={reset}>Try again</Button>
    </main>
  );
}
