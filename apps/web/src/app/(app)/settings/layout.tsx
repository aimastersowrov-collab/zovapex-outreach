"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/feedback";

const TABS = [
  { href: "/settings", label: "Workspace" },
  { href: "/settings/account", label: "Your account" },
];

export default function SettingsLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <>
      <PageHeader title="Settings" />
      <nav aria-label="Settings" className="mb-6 flex gap-5 border-b border-line">
        {TABS.map((tab) => (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={pathname === tab.href ? "page" : undefined}
            className="-mb-px border-b-2 border-transparent pb-2.5 text-sm font-semibold text-muted hover:text-ink aria-[current]:border-accent aria-[current]:text-ink"
          >
            {tab.label}
          </Link>
        ))}
      </nav>
      {children}
    </>
  );
}
