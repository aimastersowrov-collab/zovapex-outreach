"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Badge, FormError, LoadError, Notice, Panel, Skeleton } from "@/components/ui/feedback";
import {
  api,
  type Job,
  type LeadDetail,
  type ResearchFinding,
  type ResearchPage,
  type ResearchReport,
  type ResearchStarted,
  type ResearchSummary,
} from "@/lib/api";
import { FINDING_CATEGORIES, REPORT_STATUSES, formatDateTime, shortUrl } from "@/lib/format";
import { useCan, useSave } from "@/lib/hooks";

const isMoving = (report?: ResearchSummary) => report?.status === "collecting";

/** Research of one lead's website: start it, watch it, read it. */
export function Research({ lead }: { lead: LeadDetail }) {
  const canWrite = useCan("leads:write");
  const client = useQueryClient();
  const [chosen, setChosen] = useState<string | null>(null);
  // A job that has not opened the website yet, and the newest report from before it.
  const [waiting, setWaiting] = useState<{ job: string; previous?: string } | null>(null);
  const reports = useQuery({
    queryKey: ["research", lead.id],
    queryFn: () => api<ResearchSummary[]>(`/leads/${lead.id}/research`),
    refetchInterval: (query) => (waiting || isMoving(query.state.data?.[0]) ? 2000 : false),
  });
  const newest = reports.data?.[0];
  const job = useQuery({
    queryKey: ["job", waiting?.job],
    queryFn: () => api<Job>(`/jobs/${waiting!.job}`),
    enabled: waiting !== null,
    refetchInterval: 2000,
  });
  const start = useSave(
    () => api<ResearchStarted>("/research", { method: "POST", body: { lead_ids: [lead.id] } }),
    ["jobs", "audit-logs"],
  );
  const moving = isMoving(newest);
  const before = useRef(false);
  useEffect(() => {
    if (before.current && !moving) void client.invalidateQueries({ queryKey: ["report"] });
    before.current = moving;
  }, [moving, client]);

  if (waiting && newest && newest.id !== waiting.previous) setWaiting(null);
  const ended = waiting && job.data && !["queued", "running"].includes(job.data.status) ? job.data : null;
  const busy = (waiting && !ended) || moving;
  const shown = reports.data?.find((report) => report.id === chosen) ?? newest;

  const action = canWrite && lead.domain && (
    <Button
      variant={newest ? "secondary" : "primary"}
      busy={start.isPending}
      disabled={Boolean(busy)}
      onClick={() => {
        setChosen(null);
        start.mutate(undefined, { onSuccess: ({ job }) => setWaiting({ job: job.id, previous: newest?.id }) });
      }}
    >
      {newest ? "Research again" : "Research website"}
    </Button>
  );
  return (
    <Panel
      title="Website research"
      description="What Zovapex saw on the website, with the page each point comes from."
      action={action}
    >
      {start.error && (
        <div className="px-5 pt-5">
          <FormError error={start.error} />
        </div>
      )}
      {waiting && (
        <div className="px-5 pt-5">
          {ended ? (
            <Notice tone="warning">
              {ended.error ?? "This research did not start."} See <Jobs />.
            </Notice>
          ) : (
            <Notice>
              Waiting to start. You can follow it under <Jobs />.
            </Notice>
          )}
        </div>
      )}
      {reports.isPending ? (
        <Skeleton rows={4} />
      ) : reports.isError ? (
        <LoadError error={reports.error} onRetry={() => reports.refetch()} />
      ) : !shown ? (
        <p className="max-w-prose px-5 py-6 text-muted">
          {lead.domain
            ? "Not researched yet. Zovapex opens up to 6 pages the way a phone does, checks speed, layout, links and search basics, and saves the evidence. It takes a minute or two."
            : "This lead has no website of its own, so there is nothing to research. A page on a social network does not count."}
        </p>
      ) : (
        <>
          {reports.data.length > 1 && (
            <label className="flex flex-wrap items-center gap-2 border-b border-line px-5 py-3 text-sm">
              Report
              <select
                value={shown.id}
                onChange={(event) => setChosen(event.target.value)}
                className="rounded-control border border-line-strong bg-surface px-2 py-1.5 text-sm text-ink"
              >
                {reports.data.map((report) => (
                  <option key={report.id} value={report.id}>
                    {formatDateTime(report.created_at)}
                    {report.status === "complete" ? "" : ` (${REPORT_STATUSES[report.status].label.toLowerCase()})`}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Report key={shown.id} summary={shown} />
        </>
      )}
    </Panel>
  );
}

function Jobs() {
  return (
    <Link href="/leads/jobs" className="font-semibold underline underline-offset-2">
      Jobs
    </Link>
  );
}

function Report({ summary }: { summary: ResearchSummary }) {
  const report = useQuery({
    queryKey: ["report", summary.id, summary.status],
    queryFn: () => api<ResearchReport>(`/research/${summary.id}`),
    refetchInterval: isMoving(summary) ? 3000 : false,
  });
  if (report.isPending) return <Skeleton rows={6} />;
  if (report.isError) return <LoadError error={report.error} onRetry={() => report.refetch()} />;
  const data = report.data;
  const by = (outcome: ResearchFinding["outcome"]) => data.findings.filter((item) => item.outcome === outcome);
  const problems = by("problem");
  const passed = by("passed");
  const untested = by("not_tested");
  return (
    <div className="divide-y divide-line">
      <Outcome report={data} />
      {data.status === "complete" && <Overview report={data} />}
      {data.findings.length > 0 && (
        <Section title={problems.length ? `Problems found (${problems.length})` : "No problems found"}>
          {problems.length === 0 ? (
            <p className="text-muted">None of the checks below found a problem. This website may not need your help.</p>
          ) : (
            <ul className="space-y-5">
              {problems.map((item) => (
                <Finding key={item.code} item={item} />
              ))}
            </ul>
          )}
        </Section>
      )}
      {problems.length > 0 && <Suggestions report={data} />}
      {passed.length > 0 && (
        <Section title={`What works well (${passed.length})`}>
          <ul className="space-y-3">
            {passed.map((item) => (
              <li key={item.code}>
                <details>
                  <summary className="cursor-pointer text-ink">{item.title}</summary>
                  <div className="mt-2 pl-4">
                    <Evidence item={item} />
                  </div>
                </details>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {untested.length > 0 && (
        <Section title={`Not tested (${untested.length})`}>
          <ul className="space-y-2 text-sm">
            {untested.map((item) => (
              <li key={item.code}>
                <span className="font-semibold text-ink">{item.title}:</span> {item.explanation}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {data.pages.length > 0 && <Pages pages={data.pages} />}
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="px-5 py-5">
      <h3 className="mb-3 text-base font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

function Outcome({ report }: { report: ResearchReport }) {
  const status = REPORT_STATUSES[report.status];
  // Error pages are listed further down, but were not opened in any useful sense.
  const read = report.pages.filter((page) => !page.problem_message).length;
  return (
    <div className="space-y-3 px-5 py-4 text-sm">
      <p className="text-muted" role="status">
        <Badge tone={status.tone}>{status.label}</Badge>{" "}
        {report.finished_at ? `Checked ${formatDateTime(report.finished_at)}` : `Started ${formatDateTime(report.created_at)}`}
        {read > 0 && ` · ${read} ${read === 1 ? "page" : "pages"} read`}
      </p>
      {report.status === "unreadable" && (
        <Notice tone="warning">
          {report.problem_message} {UNREADABLE[report.problem_code ?? ""] ?? "You can try again later."}
        </Notice>
      )}
      {report.status === "paused" && (
        <Notice>
          This research is paused. Resume it under <Jobs />.
        </Notice>
      )}
      {report.status === "stopped" && <Notice>This research was stopped before it was finished, so it draws no conclusions.</Notice>}
      {report.site.redirects.length > 0 && (
        <Notice>
          {shortUrl(report.requested_url)} now leads to {shortUrl(report.final_url)}. Check that this is still the same business.
        </Notice>
      )}
    </div>
  );
}

const UNREADABLE: Record<string, string> = {
  refused: "Zovapex does not try to get around this. You can still open the website yourself.",
  robots: "Zovapex respects this. You can still open the website yourself.",
  address: "Check the website address of this lead.",
  platform: "Add the website address if the business has one of its own.",
  certificate: "Nothing beyond the warning was checked.",
};

function Overview({ report }: { report: ResearchReport }) {
  const { title, description, heading, language, social } = report.site;
  const rows = [
    ["Title", title],
    ["Description", description],
    ["Main heading", heading],
    ["Language", language],
  ].filter((row): row is [string, string] => Boolean(row[1]));
  const networks = Object.entries(social);
  const home = report.pages.find((page) => page.kind === "home");
  return (
    <Section title="In the website’s own words">
      <div className="flex flex-wrap items-start gap-6">
        <dl className="grid min-w-0 flex-1 basis-64 grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-muted">Address</dt>
          <dd className="break-words">
            <PageLink url={report.final_url} />
          </dd>
          {rows.map(([name, value]) => (
            <div key={name} className="contents">
              <dt className="text-muted">{name}</dt>
              <dd className="break-words text-ink">{value}</dd>
            </div>
          ))}
          {networks.length > 0 && (
            <>
              <dt className="text-muted">Profiles</dt>
              <dd className="flex flex-wrap gap-x-3">
                {networks.map(([name, url]) => (
                  <PageLink key={name} url={url} label={name} />
                ))}
              </dd>
            </>
          )}
        </dl>
        {home && (
          <div className="flex items-start gap-3">
            {home.has_phone_image && <Picture page={home} screen="phone" className="w-28" />}
            {home.has_desktop_image && <Picture page={home} screen="desktop" className="w-64 max-sm:hidden" />}
          </div>
        )}
      </div>
    </Section>
  );
}

function Picture({ page, screen, className }: { page: ResearchPage; screen: "phone" | "desktop"; className: string }) {
  const source = `/api/v1/research/pages/${page.id}/${screen}.jpg`;
  return (
    <a href={source} target="_blank" rel="noopener noreferrer" className={`block shrink-0 ${className}`}>
      {/* Served by our own API to signed-in people only, so the image optimizer cannot fetch it. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={source}
        alt={`${shortUrl(page.url)} on a ${screen === "phone" ? "phone" : "desktop screen"}`}
        loading="lazy"
        className="w-full rounded border border-line"
      />
    </a>
  );
}

function PageLink({ url, label }: { url: string; label?: string }) {
  // Addresses come from other people's websites. Anything but a web address is shown, not linked.
  if (!/^https?:\/\//i.test(url)) return <span className="break-all">{url}</span>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer nofollow"
      className="font-semibold break-all text-accent underline-offset-4 hover:underline"
    >
      {label ?? shortUrl(url)} <ExternalLink size={12} className="inline" aria-hidden />
    </a>
  );
}

const IMPORTANCE = {
  3: { label: "High impact", tone: "danger" },
  2: { label: "Medium impact", tone: "warning" },
  1: { label: "Low impact", tone: "neutral" },
} as const;

function Finding({ item }: { item: ResearchFinding }) {
  const importance = IMPORTANCE[item.importance];
  return (
    <li>
      <h4 className="font-semibold break-words text-ink">
        {item.title} <Badge tone={importance.tone}>{importance.label}</Badge> <Badge>{FINDING_CATEGORIES[item.category]}</Badge>
      </h4>
      <p className="mt-1 mb-2 max-w-prose">{item.explanation}</p>
      <Evidence item={item} />
    </li>
  );
}

const SHOWN = 3;

function Evidence({ item }: { item: ResearchFinding }) {
  const [all, setAll] = useState(false);
  const list = all ? item.evidence : item.evidence.slice(0, SHOWN);
  return (
    <div className="text-sm">
      <ul className="space-y-1.5 border-l-2 border-line pl-3">
        {list.map((evidence, index) => (
          <li key={index} className="break-words">
            {evidence.observed} <PageLink url={evidence.url} />
          </li>
        ))}
      </ul>
      {item.evidence.length > SHOWN && !all && (
        <Button variant="quiet" onClick={() => setAll(true)}>
          Show all {item.evidence.length}
        </Button>
      )}
      <p className="mt-2 text-muted">
        Confidence {item.confidence}/100. {item.confidence_reason}
      </p>
    </div>
  );
}

function Suggestions({ report }: { report: ResearchReport }) {
  return (
    <Section title="Services that fit">
      {report.suggestions.length === 0 ? (
        <p className="text-muted">
          {report.has_services
            ? "None of your services covers these problems. Zovapex compares them with the names, descriptions and problems in your services list."
            : "Add the services you sell, and Zovapex shows which of them fit these problems."}{" "}
          <Link href="/services" className="font-semibold text-accent underline-offset-4 hover:underline">
            Open services
          </Link>
        </p>
      ) : (
        <ul className="space-y-4">
          {report.suggestions.map((service) => (
            <li key={service.service_id}>
              <p className="font-semibold text-ink">
                {service.service_name} <Badge tone="success">Relevance {service.relevance}/100</Badge>
              </p>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                {service.reasons.map((reason) => (
                  <li key={reason.finding_code}>{reason.text}</li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function Pages({ pages }: { pages: ResearchPage[] }) {
  return (
    <Section title="Pages visited">
      <ul className="space-y-1.5 text-sm">
        {pages.map((page) => (
          <li key={page.id} className="break-words">
            <PageLink url={page.url} />{" "}
            <span className="text-muted">
              {formatDateTime(page.visited_at)}
              {page.problem_message && ` · ${page.problem_message}`}
              {page.has_phone_image && (
                <>
                  {" · "}
                  <a
                    href={`/api/v1/research/pages/${page.id}/phone.jpg`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline underline-offset-2"
                  >
                    Phone screenshot
                  </a>
                </>
              )}
            </span>
          </li>
        ))}
      </ul>
    </Section>
  );
}
