"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { ConfidenceBadge } from "@/components/confidence";
import { LEAD_FIELDS, LeadForm } from "@/components/lead-form";
import { Research } from "@/components/research";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { FormError, LoadError, Notice, PageHeader, Panel, Skeleton } from "@/components/ui/feedback";
import { TextArea } from "@/components/ui/field";
import { api, type LeadDetail, type LeadSource, type LeadStatus } from "@/lib/api";
import { LEAD_STATUSES, formatDateTime, formatDay } from "@/lib/format";
import { useCan, useSave } from "@/lib/hooks";

const REFRESH = ["lead", "leads", "overview", "audit-logs"];

export default function LeadPage() {
  const { id } = useParams<{ id: string }>();
  const lead = useQuery({ queryKey: ["lead", id], queryFn: () => api<LeadDetail>(`/leads/${encodeURIComponent(id)}`) });
  return (
    <>
      <Link href="/leads" className="mb-4 inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-ink">
        <ArrowLeft size={15} aria-hidden /> All leads
      </Link>
      {lead.isPending ? (
        <Panel>
          <Skeleton rows={8} />
        </Panel>
      ) : lead.isError ? (
        <Panel>
          <LoadError error={lead.error} onRetry={() => lead.refetch()} />
        </Panel>
      ) : (
        <Content lead={lead.data} />
      )}
    </>
  );
}

function Content({ lead }: { lead: LeadDetail }) {
  const canWrite = useCan("leads:write");
  const [deleting, setDeleting] = useState(false);
  const save = useSave(
    (body: Record<string, string | null>) => api(`/leads/${lead.id}`, { method: "PATCH", body }),
    REFRESH,
  );
  return (
    <>
      <PageHeader
        title={lead.name}
        action={
          lead.website_url && (
            <a
              href={lead.website_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-accent underline-offset-4 hover:underline"
            >
              {lead.domain ?? "Open page"} <ExternalLink size={14} aria-hidden />
            </a>
          )
        }
      />
      <div className="mb-6">
        <Research key={lead.domain} lead={lead} />
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Panel title="Details">
          <div className="p-5" onChange={() => save.isSuccess && save.reset()}>
            {/* Remounted when the details change, not when a decision is saved: that would lose edits. */}
            <LeadForm
              key={JSON.stringify(LEAD_FIELDS.map((name) => lead[name]))}
              lead={lead}
              error={save.error}
              disabled={!canWrite}
              onSubmit={save.mutate}
            >
              {save.isSuccess && <Notice tone="success">Changes saved.</Notice>}
              {canWrite && (
                <div className="flex justify-between gap-2">
                  <Button type="submit" busy={save.isPending}>
                    Save changes
                  </Button>
                  <Button variant="quiet" onClick={() => setDeleting(true)}>
                    Delete lead
                  </Button>
                </div>
              )}
            </LeadForm>
          </div>
        </Panel>
        <div className="space-y-6">
          <Triage lead={lead} canWrite={canWrite} />
          <Panel title="Where this came from" description="What each source said when Zovapex read it.">
            <ul className="divide-y divide-line">
              {lead.sources.map((source) => (
                <Source key={`${source.provider} ${source.reference}`} source={source} />
              ))}
            </ul>
          </Panel>
        </div>
      </div>
      {deleting && <DeleteDialog lead={lead} onClose={() => setDeleting(false)} />}
    </>
  );
}

function Triage({ lead, canWrite }: { lead: LeadDetail; canWrite: boolean }) {
  const save = useSave(
    (body: { status?: LeadStatus; notes?: string | null }) => api(`/leads/${lead.id}`, { method: "PATCH", body }),
    REFRESH,
  );
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate({ notes: String(new FormData(event.currentTarget).get("notes")).trim() || null });
  }
  return (
    <Panel title="Your decision">
      <form onSubmit={submit} className="space-y-4 p-5">
        <fieldset disabled={!canWrite || save.isPending} className="space-y-4">
          <div role="radiogroup" aria-label="Status" className="grid grid-cols-3 rounded-control bg-sunken p-1">
            {LEAD_STATUSES.map((status) => (
              <label
                key={status.value}
                className="cursor-pointer rounded px-2 py-1.5 text-center text-sm font-semibold text-muted has-checked:bg-surface has-checked:text-ink has-checked:shadow-raised has-focus-visible:outline-2 has-focus-visible:outline-accent"
              >
                <input
                  type="radio"
                  name="status"
                  value={status.value}
                  checked={lead.status === status.value}
                  onChange={() => save.mutate({ status: status.value })}
                  className="sr-only"
                />
                {status.label}
              </label>
            ))}
          </div>
          <TextArea label="Notes" name="notes" maxLength={5000} defaultValue={lead.notes ?? ""} error={save.error?.fields.notes} />
          <FormError error={save.error} />
          {canWrite && (
            <Button type="submit" variant="secondary">
              Save notes
            </Button>
          )}
        </fieldset>
      </form>
    </Panel>
  );
}

const PROVIDERS: Record<string, string> = {
  manual: "Added by hand",
  csv_import: "CSV import",
  foursquare_os: "Foursquare Open Source Places",
};

function Source({ source }: { source: LeadSource }) {
  return (
    <li className="px-5 py-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold text-ink">{PROVIDERS[source.provider] ?? source.provider}</p>
        {source.confidence && <ConfidenceBadge level={source.confidence} />}
      </div>
      <p className="mt-0.5 break-words text-muted">
        {source.source_url ? (
          <a href={source.source_url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
            View listing
          </a>
        ) : (
          source.reference
        )}
        {" · "}
        {formatDateTime(source.collected_at)}
      </p>
      {source.source_date && <p className="text-muted">Listing last confirmed {formatDay(source.source_date)}</p>}
      {source.confidence_reasons.length > 0 && (
        <ul className="mt-2 list-disc pl-4 text-muted">
          {source.confidence_reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
      <details className="mt-2">
        <summary className="cursor-pointer text-muted">Original record</summary>
        <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1">
          {Object.entries(source.record).map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted">{name.replaceAll("_", " ")}</dt>
              <dd className="break-words text-ink">{value}</dd>
            </div>
          ))}
        </dl>
      </details>
    </li>
  );
}

function DeleteDialog({ lead, onClose }: { lead: LeadDetail; onClose: () => void }) {
  const router = useRouter();
  const remove = useSave(() => api(`/leads/${lead.id}`, { method: "DELETE" }), ["leads", "overview", "audit-logs"]);
  return (
    <Dialog title={`Delete ${lead.name}?`} onClose={onClose}>
      <p className="mb-5">
        It disappears from your leads. Imports and searches will not add it again, but you can still add it by hand.
      </p>
      <FormError error={remove.error} />
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button
          variant="danger"
          busy={remove.isPending}
          onClick={() => remove.mutate(undefined, { onSuccess: () => router.push("/leads") })}
        >
          Delete
        </Button>
      </div>
    </Dialog>
  );
}
