import type { ReactNode } from "react";

import { PageHeader } from "@/components/ui/feedback";
import { Tabs } from "@/components/ui/tabs";

const TABS = [
  { href: "/settings", label: "Workspace" },
  { href: "/settings/account", label: "Your account" },
];

export default function SettingsLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs label="Settings" tabs={TABS} />
      {children}
    </>
  );
}
