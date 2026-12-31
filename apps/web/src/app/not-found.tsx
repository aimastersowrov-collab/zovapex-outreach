import { ButtonLink } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-md px-6 py-32">
      <h1 className="text-2xl">This page does not exist</h1>
      <p className="mt-2 mb-6">The link may be old, or the address may have a typo.</p>
      <ButtonLink href="/">Go to the start page</ButtonLink>
    </main>
  );
}
