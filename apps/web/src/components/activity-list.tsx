import type { AuditEntry } from "@/lib/api";
import { describeActivity, formatDateTime } from "@/lib/format";

export function ActivityList({ entries, showAddress }: { entries: AuditEntry[]; showAddress?: boolean }) {
  return (
    <ul className="divide-y divide-line">
      {entries.map((entry) => (
        <li key={entry.id} className="flex flex-wrap justify-between gap-x-6 gap-y-0.5 px-5 py-3 text-sm">
          <p className="min-w-0 break-words">
            <span className="font-semibold text-ink">{entry.actor_email ?? "System"}</span>{" "}
            {describeActivity(entry)}
          </p>
          <p className="text-muted tabular-nums">
            {showAddress && entry.ip_address && <span className="mr-4">{entry.ip_address}</span>}
            <time dateTime={entry.created_at}>{formatDateTime(entry.created_at)}</time>
          </p>
        </li>
      ))}
    </ul>
  );
}
