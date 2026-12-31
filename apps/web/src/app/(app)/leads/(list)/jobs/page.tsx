"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { Badge, LoadError, Notice, Panel, Skeleton } from "@/components/ui/feedback";
import { api, type Job } from "@/lib/api";
import { JOB_STATUSES, describeJob, formatDateTime, formatNumber } from "@/lib/format";
import { useCan, useSave } from "@/lib/hooks";

const isActive = (job: Job) => job.status === "queued" || job.status === "running";

export default function JobsPage() {
  const client = useQueryClient();
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api<Job[]>("/jobs"),
    refetchInterval: (query) => (query.state.data?.some(isActive) ? 1500 : false),
  });
  // Leads on other pages are out of date once a job that was running here has ended.
  const active = jobs.data?.filter(isActive).length ?? 0;
  const before = useRef(0);
  useEffect(() => {
    if (active < before.current) {
      for (const key of ["leads", "overview", "audit-logs", "research"]) void client.invalidateQueries({ queryKey: [key] });
    }
    before.current = active;
  }, [active, client]);

  return (
    <Panel>
      {jobs.isPending ? (
        <Skeleton rows={5} />
      ) : jobs.isError ? (
        <LoadError error={jobs.error} onRetry={() => jobs.refetch()} />
      ) : jobs.data.length === 0 ? (
        <p className="px-5 py-8 text-muted">Imports, searches and website research you start appear here, with their progress and results.</p>
      ) : (
        <ul className="divide-y divide-line">
          {jobs.data.map((job) => (
            <JobRow key={job.id} job={job} />
          ))}
        </ul>
      )}
    </Panel>
  );
}

const COMMANDS = [
  { command: "pause", label: "Pause", when: ["queued", "running"] },
  { command: "resume", label: "Resume", when: ["paused"] },
  { command: "resume", label: "Try again", when: ["failed"] },
  { command: "cancel", label: "Cancel", when: ["queued", "running", "paused"] },
];

function JobRow({ job }: { job: Job }) {
  const canWrite = useCan("leads:write");
  const control = useSave((command: string) => api(`/jobs/${job.id}/${command}`, { method: "POST" }), ["jobs"]);
  const status = JOB_STATUSES[job.status];
  const problems = job.result.problems ?? [];
  const count = job.result.problem_count ?? 0;
  const progress =
    job.kind === "lead_import"
      ? `${formatNumber(job.done)} of ${formatNumber(job.total)} rows`
      : job.kind === "website_research"
        ? `${formatNumber(job.done)} of ${formatNumber(job.total)} ${job.total === 1 ? "website" : "websites"}`
        : `Up to ${formatNumber(job.total)} new leads`;
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-64">
          <p className="font-semibold break-words text-ink">
            {job.title} <Badge tone={status.tone}>{status.label}</Badge>
          </p>
          <p className="text-sm text-muted">
            {progress} · {formatDateTime(job.created_at)}
          </p>
        </div>
        {canWrite && (
          <div className="flex gap-1">
            {COMMANDS.filter((item) => item.when.includes(job.status)).map((item) => (
              <Button
                key={item.label}
                variant="quiet"
                aria-label={`${item.label} ${job.title}`}
                disabled={control.isPending}
                onClick={() => control.mutate(item.command)}
              >
                {item.label}
              </Button>
            ))}
          </div>
        )}
      </div>
      {(isActive(job) || job.status === "paused") && (
        <progress
          aria-label={`Progress of ${job.title}`}
          value={job.done}
          max={job.total}
          className="mt-3 h-1.5 w-full appearance-none overflow-hidden rounded-full bg-sunken [&::-moz-progress-bar]:bg-accent [&::-webkit-progress-bar]:bg-sunken [&::-webkit-progress-value]:bg-accent"
        />
      )}
      {job.status !== "queued" && <p className="mt-2 text-sm">{describeJob(job)}</p>}
      {job.error && (
        <div className="mt-2">
          <Notice tone="danger">{job.error}</Notice>
        </div>
      )}
      {control.error && (
        <div className="mt-2">
          <Notice tone="danger">{control.error.message}</Notice>
        </div>
      )}
      {count > 0 && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-muted">
            {formatNumber(count)} {count === 1 ? "row needs" : "rows need"} a look
          </summary>
          <ul className="mt-2 space-y-1">
            {problems.map((problem, index) => (
              <li key={index}>
                <span className="font-semibold text-ink tabular-nums">Row {problem.row}:</span> {problem.message}
              </li>
            ))}
          </ul>
          {count > problems.length && (
            <p className="mt-2 text-muted">Only the first {problems.length} are listed.</p>
          )}
        </details>
      )}
    </li>
  );
}
