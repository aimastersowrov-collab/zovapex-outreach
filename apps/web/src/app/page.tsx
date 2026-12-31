import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";
import { ButtonLink } from "@/components/ui/button";

export default function LandingPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 sm:px-8">
      <header className="flex items-center justify-between py-6">
        <Logo />
        <nav aria-label="Account" className="flex items-center gap-2">
          <ButtonLink href="/login" variant="quiet">
            Sign in
          </ButtonLink>
          <ButtonLink href="/register">Create account</ButtonLink>
        </nav>
      </header>

      <main>
        <section className="grid items-center gap-12 pt-12 pb-20 lg:grid-cols-[1fr_1.1fr] lg:gap-16 lg:pt-20">
          <div>
            <h1 className="text-4xl leading-[1.1] sm:text-5xl">
              Cold email that starts with <Mark>something true</Mark>.
            </h1>
            <p className="mt-5 max-w-lg text-lg">
              Zovapex reads a prospect&apos;s website, finds a problem you can fix, and drafts an email that points to
              the proof. You approve every message before it goes out.
            </p>
            <div className="mt-8">
              <ButtonLink href="/register" className="min-h-11 px-5 text-base">
                Create your workspace
              </ButtonLink>
            </div>
          </div>
          <Example />
        </section>

        <section aria-labelledby="rules" className="border-t border-line py-16">
          <h2 id="rules" className="max-w-xl text-2xl sm:text-3xl">
            Rules the software keeps, whatever the AI suggests
          </h2>
          <dl className="mt-10 grid gap-x-12 gap-y-9 sm:grid-cols-2">
            <Rule title="No evidence, no claim">
              Each statement about a prospect must match text or a measurement saved from their own site. If it does
              not, it is cut from the draft.
            </Rule>
            <Rule title="Eligibility is not a guess">
              Country rules, consent records and your suppression list decide who may be contacted. When the answer is
              uncertain, nothing is sent.
            </Rule>
            <Rule title="Edits cancel approval">
              An approval covers one exact version of an email. Change a word and it needs approving again.
            </Rule>
            <Rule title="A no is final">
              Anyone who unsubscribes, complains or asks you to stop leaves every campaign at once and stays out.
            </Rule>
          </dl>
        </section>

        <section aria-labelledby="status" className="border-t border-line py-16">
          <div className="max-w-2xl">
            <h2 id="status" className="text-2xl">
              Early access
            </h2>
            <p className="mt-3">
              Workspaces, team roles and the activity log work today. Lead discovery, website research, drafting and
              sending are being built in that order, and each appears in your workspace when it is ready.
            </p>
          </div>
        </section>
      </main>

      <footer className="flex flex-wrap justify-between gap-4 border-t border-line py-8 text-sm text-muted">
        <p>Zovapex Outreach AI</p>
        <Link href="/login" className="hover:text-ink">
          Sign in
        </Link>
      </footer>
    </div>
  );
}

function Mark({ children }: { children: ReactNode }) {
  return <mark className="bg-evidence box-decoration-clone px-1 text-ink">{children}</mark>;
}

function Example() {
  return (
    <figure>
      <div className="overflow-hidden rounded-panel border border-line bg-surface shadow-raised">
        <div className="border-b border-line bg-sunken px-5 py-4 text-sm sm:px-6">
          <p className="font-semibold text-ink">Found on the website</p>
          <p className="mt-1.5">
            <Mark>“To book, call reception between 9 and 5.”</Mark>
          </p>
          <p className="mt-1.5 text-muted">Contact page. No booking form on the 6 pages checked.</p>
        </div>
        <div className="space-y-3 px-5 py-5 sm:px-6">
          <p className="font-semibold text-ink">Booking outside reception hours</p>
          <p>Hi there,</p>
          <p>
            I was looking at your site and noticed that <Mark>booking is by phone, between 9 and 5</Mark>. People who
            look for a treatment in the evening may have no way to reserve a time.
          </p>
          <p>
            We build simple booking pages for clinics. Would it be useful if I sent a short outline of how one could
            work on your site?
          </p>
        </div>
      </div>
      <figcaption className="mt-3 text-sm text-muted">Illustration with a made-up clinic, not a customer result.</figcaption>
    </figure>
  );
}

function Rule({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-lg font-semibold text-ink">{title}</dt>
      <dd className="mt-1.5 max-w-md">{children}</dd>
    </div>
  );
}
