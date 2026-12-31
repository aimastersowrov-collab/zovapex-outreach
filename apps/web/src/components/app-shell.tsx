"use client";

import { Activity, Building2, LayoutDashboard, LogOut, Menu, Settings, Users, Wrench, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { api, ApiError, type Me, type Permission } from "@/lib/api";
import { useEnterWorkspace, useMe, useSave } from "@/lib/hooks";

import { Logo } from "./logo";
import { Button } from "./ui/button";
import { LoadError, Skeleton } from "./ui/feedback";

/** Only finished areas appear here. New modules are added when they work. */
const NAVIGATION: {
  href: string;
  label: string;
  icon: typeof Users;
  permission: Permission;
}[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, permission: "organization:read" },
  { href: "/leads", label: "Leads", icon: Building2, permission: "leads:read" },
  { href: "/services", label: "Services", icon: Wrench, permission: "services:read" },
  { href: "/team", label: "Team", icon: Users, permission: "members:read" },
  { href: "/activity", label: "Activity log", icon: Activity, permission: "audit:read" },
  { href: "/settings", label: "Settings", icon: Settings, permission: "organization:read" },
];

export function AppShell({ children }: { children: ReactNode }) {
  const me = useMe();
  const pathname = usePathname();
  const signedOut = me.error instanceof ApiError && me.error.status === 401;
  const needsWorkspace = me.data && !me.data.active_organization_id;

  useEffect(() => {
    if (signedOut) window.location.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (needsWorkspace) window.location.replace("/workspaces/new");
  }, [signedOut, needsWorkspace, pathname]);

  if (me.isError && !signedOut) {
    return (
      <main className="mx-auto max-w-lg px-4 py-24">
        <LoadError error={me.error} onRetry={() => me.refetch()} />
      </main>
    );
  }
  if (!me.data || needsWorkspace) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-24">
        <Skeleton rows={4} />
      </main>
    );
  }
  return <Frame me={me.data}>{children}</Frame>;
}

function Frame({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-20 focus:rounded-control focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <div className="flex items-center justify-between border-b border-line px-4 py-3 lg:hidden">
        <Logo />
        <Button
          variant="quiet"
          aria-expanded={open}
          aria-controls="sidebar"
          aria-label={open ? "Close menu" : "Open menu"}
          onClick={() => setOpen(!open)}
        >
          {open ? <X size={20} aria-hidden /> : <Menu size={20} aria-hidden />}
        </Button>
      </div>
      <div
        id="sidebar"
        className={`${open ? "flex" : "hidden"} flex-col gap-6 border-line px-3 py-5 max-lg:border-b lg:sticky lg:top-0 lg:flex lg:h-dvh lg:border-r`}
      >
        <div className="px-2.5 max-lg:hidden">
          <Logo />
        </div>
        <WorkspaceSwitcher me={me} />
        <nav aria-label="Main" className="flex-1">
          <ul className="space-y-0.5">
            {NAVIGATION.filter((item) => me.permissions.includes(item.permission)).map((item) => {
              const current = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={current ? "page" : undefined}
                    onClick={() => setOpen(false)}
                    className={`flex items-center gap-2.5 rounded-control px-2.5 py-2 text-sm font-medium ${
                      current ? "bg-surface text-ink shadow-raised" : "text-body hover:bg-sunken"
                    }`}
                  >
                    <item.icon size={17} aria-hidden className={current ? "text-accent" : "text-muted"} />
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        <AccountFooter me={me} />
      </div>
      <main id="content" className="min-w-0 px-4 py-7 sm:px-8 lg:px-10">
        <div className="mx-auto max-w-5xl">
          {!me.user.email_verified && <VerifyEmailBanner email={me.user.email} />}
          {children}
        </div>
      </main>
    </div>
  );
}

function WorkspaceSwitcher({ me }: { me: Me }) {
  const enter = useEnterWorkspace();
  const change = useSave((id: string) =>
    api("/organizations/switch", { method: "POST", body: { organization_id: id } }),
  );
  return (
    <div className="px-1">
      <label htmlFor="workspace" className="mb-1 block px-1.5 text-xs text-muted">
        Workspace
      </label>
      <select
        id="workspace"
        value={me.active_organization_id ?? ""}
        disabled={change.isPending}
        onChange={(event) => {
          if (event.target.value === "new") enter("/workspaces/new");
          else change.mutate(event.target.value, { onSuccess: () => enter() });
        }}
        className="w-full truncate rounded-control border border-line bg-surface px-2 py-1.5 text-sm font-semibold text-ink"
      >
        {me.organizations.map((organization) => (
          <option key={organization.organization_id} value={organization.organization_id}>
            {organization.name}
          </option>
        ))}
        <option value="new">New workspace…</option>
      </select>
      {change.error && (
        <p role="alert" className="mt-1 px-1.5 text-sm text-danger">
          {change.error.message}
        </p>
      )}
    </div>
  );
}

function AccountFooter({ me }: { me: Me }) {
  const enter = useEnterWorkspace();
  const signOut = useSave(() => api("/auth/logout", { method: "POST" }));
  return (
    <div className="border-t border-line px-2.5 pt-4">
      <p className="truncate text-sm font-semibold text-ink">{me.user.full_name}</p>
      <p className="truncate text-sm text-muted">{me.user.email}</p>
      <button
        type="button"
        disabled={signOut.isPending}
        onClick={() => signOut.mutate(undefined, { onSuccess: () => enter("/login") })}
        className="mt-2 inline-flex items-center gap-2 text-sm text-body hover:text-ink"
      >
        <LogOut size={15} aria-hidden /> Sign out
      </button>
      {signOut.error && (
        <p role="alert" className="mt-1 text-sm text-danger">
          {signOut.error.message}
        </p>
      )}
    </div>
  );
}

function VerifyEmailBanner({ email }: { email: string }) {
  const resend = useSave(() => api("/auth/resend-verification", { method: "POST" }));
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-panel bg-warning-soft px-4 py-3 text-sm text-warning">
      <p role="status">
        {resend.isSuccess
          ? `We sent a new link to ${email}.`
          : (resend.error?.message ?? `Verify ${email} to invite your team. Check your inbox for the link.`)}
      </p>
      {!resend.isSuccess && (
        <Button variant="secondary" busy={resend.isPending} onClick={() => resend.mutate()}>
          Send a new link
        </Button>
      )}
    </div>
  );
}
