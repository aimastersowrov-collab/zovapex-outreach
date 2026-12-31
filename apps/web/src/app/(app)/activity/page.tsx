"use client";

import { useInfiniteQuery } from "@tanstack/react-query";

import { ActivityList } from "@/components/activity-list";
import { Button } from "@/components/ui/button";
import { LoadError, PageHeader, Panel, PermissionDenied, Skeleton } from "@/components/ui/feedback";
import { api, type AuditEntry } from "@/lib/api";
import { useCan } from "@/lib/hooks";

interface Page {
  items: AuditEntry[];
  next_cursor: string | null;
}

export default function ActivityPage() {
  const allowed = useCan("audit:read");
  const log = useInfiniteQuery({
    queryKey: ["audit-logs"],
    enabled: allowed,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => api<Page>(`/audit-logs${pageParam ? `?cursor=${pageParam}` : ""}`),
    getNextPageParam: (page) => page.next_cursor,
  });
  return (
    <>
      <PageHeader title="Activity log" description="A permanent record of who changed what. Entries cannot be edited." />
      {!allowed ? (
        <PermissionDenied need="The activity log is for owners and admins." />
      ) : (
        <Panel>
          {log.isPending ? (
            <Skeleton rows={8} />
          ) : log.isError ? (
            <LoadError error={log.error} onRetry={() => log.refetch()} />
          ) : (
            <>
              <ActivityList entries={log.data.pages.flatMap((page) => page.items)} showAddress />
              {log.hasNextPage && (
                <div className="border-t border-line p-4">
                  <Button variant="secondary" busy={log.isFetchingNextPage} onClick={() => log.fetchNextPage()}>
                    Show older activity
                  </Button>
                </div>
              )}
            </>
          )}
        </Panel>
      )}
    </>
  );
}
