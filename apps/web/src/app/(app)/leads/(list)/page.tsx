"use client";

import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { LeadForm, type LeadInput } from "@/components/lead-form";
import { Button, ButtonLink } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, LoadError, Notice, Panel, Skeleton } from "@/components/ui/feedback";
import { api, type Lead, type LeadStatus, type ResearchStarted } from "@/lib/api";
import { LEAD_STATUSES, formatDate, leadStatusLabel } from "@/lib/format";
import { useCan, useSave } from "@/lib/hooks";

interface Page {
  items: Lead[];
  next_cursor: string | null;
}

const CONTROL = "rounded-control border border-line-strong bg-surface px-3 py-1.5 text-sm text-ink";

export default function LeadsPage() {
  const canWrite = useCan("leads:write");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<LeadStatus | "">("");
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [adding, setAdding] = useState(false);
  const term = useDeferredValue(search.trim());
  const leads = useInfiniteQuery({
    queryKey: ["leads", term, status],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams();
      if (term) query.set("q", term);
      if (status) query.set("status", status);
      if (pageParam) query.set("cursor", pageParam);
      return api<Page>(`/leads?${query}`);
    },
    getNextPageParam: (page) => page.next_cursor,
    placeholderData: keepPreviousData,
  });
  const items = leads.data?.pages.flatMap((page) => page.items) ?? [];
  // Only what is on screen can be changed, so a filter never hides part of a selection.
  const chosen = items.filter((lead) => selected.has(lead.id)).map((lead) => lead.id);
  const filtered = Boolean(term || status);

  function toggle(id: string) {
    const next = new Set(selected);
    if (!next.delete(id)) next.add(id);
    setSelected(next);
  }

  return (
    <Panel>
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3.5">
        <input
          type="search"
          aria-label="Search leads"
          placeholder="Search name, website, city or category"
          value={search}
          maxLength={200}
          onChange={(event) => setSearch(event.target.value)}
          className={`${CONTROL} min-w-0 flex-1 basis-60 placeholder:text-muted`}
        />
        <select
          aria-label="Status"
          value={status}
          onChange={(event) => setStatus(event.target.value as LeadStatus | "")}
          className={CONTROL}
        >
          <option value="">All statuses</option>
          {LEAD_STATUSES.map((item) => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
        {canWrite && (
          <Button onClick={() => setAdding(true)}>
            <Plus size={16} aria-hidden /> Add lead
          </Button>
        )}
      </div>
      {chosen.length > 0 && <BulkBar ids={chosen} onDone={() => setSelected(new Set())} />}
      {leads.isPending ? (
        <Skeleton rows={8} />
      ) : leads.isError ? (
        <LoadError error={leads.error} onRetry={() => leads.refetch()} />
      ) : items.length === 0 ? (
        filtered ? (
          <p className="px-5 py-8 text-muted">No leads match this search.</p>
        ) : (
          <Empty canWrite={canWrite} />
        )
      ) : (
        <>
          <ul className="divide-y divide-line">
            {items.map((lead) => (
              <li key={lead.id} className="flex items-center gap-3 px-5 py-3 hover:bg-canvas">
                {canWrite && (
                  <input
                    type="checkbox"
                    aria-label={`Select ${lead.name}`}
                    checked={selected.has(lead.id)}
                    onChange={() => toggle(lead.id)}
                    className="size-4 shrink-0 accent-accent"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <Link
                    href={`/leads/${lead.id}`}
                    className="block truncate font-semibold text-ink underline-offset-4 hover:underline"
                  >
                    {lead.name}
                  </Link>
                  <p className="truncate text-sm text-muted">
                    {[lead.domain ?? (lead.website_url ? "Social or shared page" : "No website"), lead.category, lead.locality]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
                <StatusBadge status={lead.status} />
                <time dateTime={lead.created_at} className="w-28 text-right text-sm text-muted tabular-nums max-sm:hidden">
                  {formatDate(lead.created_at)}
                </time>
              </li>
            ))}
          </ul>
          {leads.hasNextPage && (
            <div className="border-t border-line p-4">
              <Button variant="secondary" busy={leads.isFetchingNextPage} onClick={() => leads.fetchNextPage()}>
                Show more leads
              </Button>
            </div>
          )}
        </>
      )}
      {adding && <AddDialog onClose={() => setAdding(false)} />}
    </Panel>
  );
}

function StatusBadge({ status }: { status: LeadStatus }) {
  return <Badge tone={status === "qualified" ? "success" : "neutral"}>{leadStatusLabel(status)}</Badge>;
}

function Empty({ canWrite }: { canWrite: boolean }) {
  return (
    <div className="px-5 py-10">
      <h2 className="text-base">No leads yet</h2>
      {canWrite ? (
        <>
          <p className="mt-1 mb-4 max-w-prose text-muted">
            Search the business directory for a type of business in a city, or bring in a list you already have.
          </p>
          <div className="flex flex-wrap gap-2">
            <ButtonLink href="/leads/discover">Find businesses</ButtonLink>
            <ButtonLink href="/leads/import" variant="secondary">
              Import CSV
            </ButtonLink>
          </div>
        </>
      ) : (
        <p className="mt-1 text-muted">Your teammates have not added any businesses.</p>
      )}
    </div>
  );
}

const MAX_RESEARCH = 25;

function BulkBar({ ids, onDone }: { ids: string[]; onDone: () => void }) {
  const change = useSave(
    async (status: LeadStatus) => {
      for (let i = 0; i < ids.length; i += 100) {
        await api("/leads/status", { method: "POST", body: { lead_ids: ids.slice(i, i + 100), status } });
      }
    },
    ["leads", "lead", "overview", "audit-logs"],
  );
  const router = useRouter();
  const research = useSave(
    () => api<ResearchStarted>("/research", { method: "POST", body: { lead_ids: ids } }),
    ["jobs", "audit-logs"],
  );
  const error = change.error ?? research.error;
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line bg-accent-soft px-5 py-2.5 text-sm">
      <p className="mr-2 font-semibold text-accent-strong">{ids.length} selected</p>
      {LEAD_STATUSES.map((status) => (
        <Button
          key={status.value}
          variant="secondary"
          disabled={change.isPending}
          onClick={() => change.mutate(status.value, { onSuccess: onDone })}
        >
          Mark as {status.label.toLowerCase()}
        </Button>
      ))}
      <Button
        variant="secondary"
        busy={research.isPending}
        disabled={ids.length > MAX_RESEARCH}
        title={ids.length > MAX_RESEARCH ? `Up to ${MAX_RESEARCH} at a time` : undefined}
        onClick={() => research.mutate(undefined, { onSuccess: () => router.push("/leads/jobs") })}
      >
        Research websites
      </Button>
      <Button variant="quiet" onClick={onDone}>
        Clear
      </Button>
      {ids.length > MAX_RESEARCH && <p className="text-muted">Research up to {MAX_RESEARCH} websites at a time.</p>}
      {error && <Notice tone="danger">{error.message}</Notice>}
    </div>
  );
}

function AddDialog({ onClose }: { onClose: () => void }) {
  const add = useSave(
    (body: LeadInput) => api<Lead>("/leads", { method: "POST", body }),
    ["leads", "overview", "audit-logs"],
  );
  return (
    <Dialog title="Add a lead" onClose={onClose}>
      <LeadForm error={add.error} onSubmit={(values) => add.mutate(values, { onSuccess: onClose })}>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={add.isPending}>
            Add lead
          </Button>
        </div>
      </LeadForm>
    </Dialog>
  );
}
