"use client";

import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/feedback";
import { Tabs } from "@/components/ui/tabs";
import { useCan } from "@/lib/hooks";

export default function LeadsLayout({ children }: { children: ReactNode }) {
  const canWrite = useCan("leads:write");
  const tabs = [
    { href: "/leads", label: "All leads" },
    ...(canWrite
      ? [
          { href: "/leads/discover", label: "Find businesses" },
          { href: "/leads/import", label: "Import CSV" },
        ]
      : []),
    { href: "/leads/jobs", label: "Imports and searches" },
  ];
  return (
    <>
      <PageHeader title="Leads" description="Businesses you may want to work with, and where each one came from." />
      <Tabs label="Leads" tabs={tabs} />
      {children}
    </>
  );
}
