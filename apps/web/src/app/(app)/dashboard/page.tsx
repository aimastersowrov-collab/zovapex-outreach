"use client";

import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import Link from "next/link";

import { ActivityList } from "@/components/activity-list";
import { LoadError, PageHeader, Panel, Skeleton } from "@/components/ui/feedback";
import { api, type Overview } from "@/lib/api";
import { LEAD_STATUSES, formatNumber } from "@/lib/format";
import { useCan, useMe } from "@/lib/hooks";

export default function DashboardPage() {
  const me = useMe().data!;
  const overview = useQuery({ queryKey: ["overview"], queryFn: () => api<Overview>("/overview") });
  const workspace = me.organizations.find((o) => o.organization_id === me.active_organization_id);
  return (
    <>
      <PageHeader title={workspace?.name ?? "Dashboard"} />
      {overview.isPending ? (
        <Panel>
          <Skeleton rows={6} />
        </Panel>
      ) : overview.isError ? (
        <Panel>
          <LoadError error={overview.error} onRetry={() => overview.refetch()} />
        </Panel>
      ) : (
        <Content data={overview.data} />
      )}
    </>
  );
}

function Content({ data }: { data: Overview }) {
  const canUpdate = useCan("organization:update");
  const canManage = useCan("members:manage");
  const canServe = useCan("services:manage");
  const canLead = useCan("leads:write");
  const steps = [
    {
      done: data.setup.email_verified,
      title: "Verify your email address",
      detail: "Use the link we sent when you registered.",
    },
    {
      done: data.setup.sender_details_complete,
      title: "Add your country and postal address",
      detail: "Commercial email must identify its sender. These details go in every message.",
      href: canUpdate ? "/settings" : undefined,
      action: "Add details",
    },
    {
      done: data.setup.team_invited,
      title: "Invite a teammate",
      detail: "A second person can review emails before they are sent.",
      href: canManage ? "/team" : undefined,
      action: "Invite",
    },
    {
      done: data.setup.service_added,
      title: "Describe a service you sell",
      detail: "Zovapex only ever suggests services you have listed.",
      href: canServe ? "/services" : undefined,
      action: "Add a service",
    },
    {
      done: data.setup.lead_added,
      title: "Add your first leads",
      detail: "Import a CSV file, search the business directory, or add one by hand.",
      href: canLead ? "/leads" : undefined,
      action: "Add leads",
    },
  ];
  const remaining = steps.filter((step) => !step.done).length;
  return (
    <div className="space-y-6">
      <Panel
        title="Set up your workspace"
        description={
          remaining === 0
            ? "Everything is ready. Website research is the next part of Zovapex to arrive."
            : `${remaining} of ${steps.length} steps left`
        }
      >
        <ol className="divide-y divide-line">
          {steps.map((step) => (
            <li key={step.title} className="flex items-center gap-4 px-5 py-4">
              <span
                className={`grid size-6 shrink-0 place-items-center rounded-full border ${
                  step.done ? "border-accent bg-accent text-white" : "border-line-strong"
                }`}
              >
                {step.done && <Check size={14} strokeWidth={3} aria-hidden />}
                <span className="sr-only">{step.done ? "Done" : "Not done"}</span>
              </span>
              <div className="min-w-0 flex-1">
                <p className={`font-semibold ${step.done ? "text-muted" : "text-ink"}`}>{step.title}</p>
                {!step.done && <p className="text-sm text-muted">{step.detail}</p>}
              </div>
              {!step.done && step.href && (
                <Link href={step.href} className="text-sm font-semibold text-accent underline-offset-4 hover:underline">
                  {step.action}
                </Link>
              )}
            </li>
          ))}
        </ol>
      </Panel>
      <Panel
        title="Leads"
        action={
          <Link href="/leads" className="text-sm font-semibold text-accent underline-offset-4 hover:underline">
            Open leads
          </Link>
        }
      >
        <dl className="grid grid-cols-3 divide-x divide-line">
          {LEAD_STATUSES.map((status) => (
            <Figure key={status.value} label={status.label} value={data.leads[status.value]} />
          ))}
        </dl>
      </Panel>
      <Panel title="Team">
        <dl className="grid grid-cols-2 divide-x divide-line">
          <Figure label="Members" value={data.member_count} />
          <Figure label="Pending invitations" value={data.pending_invitation_count} />
        </dl>
      </Panel>
      {data.recent_activity && (
        <Panel
          title="Recent activity"
          action={
            <Link href="/activity" className="text-sm font-semibold text-accent underline-offset-4 hover:underline">
              View all
            </Link>
          }
        >
          <ActivityList entries={data.recent_activity} />
        </Panel>
      )}
    </div>
  );
}

function Figure({ label, value }: { label: string; value: number }) {
  return (
    <div className="px-5 py-4">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="mt-0.5 text-2xl font-semibold text-ink tabular-nums">{formatNumber(value)}</dd>
    </div>
  );
}
