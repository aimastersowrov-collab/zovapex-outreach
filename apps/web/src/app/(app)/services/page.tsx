"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Badge, FormError, LoadError, Notice, PageHeader, Panel, Skeleton } from "@/components/ui/feedback";
import { TextArea, TextField } from "@/components/ui/field";
import { api, type Service } from "@/lib/api";
import { useCan, useSave } from "@/lib/hooks";

const REFRESH = ["services", "overview", "audit-logs"];

export default function ServicesPage() {
  const canManage = useCan("services:manage");
  const services = useQuery({ queryKey: ["services"], queryFn: () => api<Service[]>("/services") });
  const [editing, setEditing] = useState<Service | "new" | null>(null);
  const archive = useSave(
    ({ id, archived }: { id: string; archived: boolean }) =>
      api(`/services/${id}/archive`, { method: "POST", body: { archived } }),
    REFRESH,
  );
  return (
    <>
      <PageHeader
        title="Services"
        description="What you sell and the problems it fixes. Zovapex will only suggest services listed here."
        action={
          canManage && (
            <Button onClick={() => setEditing("new")}>
              <Plus size={16} aria-hidden /> Add service
            </Button>
          )
        }
      />
      {archive.error && (
        <div className="mb-4">
          <Notice tone="danger">{archive.error.message}</Notice>
        </div>
      )}
      <Panel>
        {services.isPending ? (
          <Skeleton rows={5} />
        ) : services.isError ? (
          <LoadError error={services.error} onRetry={() => services.refetch()} />
        ) : services.data.length === 0 ? (
          <p className="px-5 py-8 text-muted">
            No services yet.{" "}
            {canManage ? "Start with the one you sell most." : "An owner, admin or manager can add them."}
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {services.data.map((service) => (
              <li key={service.id} className="flex flex-wrap items-start gap-x-4 gap-y-2 px-5 py-4">
                <div className="min-w-0 flex-1 basis-72">
                  <h2 className={`text-base break-words ${service.archived_at ? "text-muted" : ""}`}>
                    {service.name} {service.archived_at && <Badge>Archived</Badge>}
                  </h2>
                  <p className="mt-0.5 break-words">{service.description}</p>
                  <p className="mt-1.5 text-sm break-words text-muted">Fixes: {service.problems.join("; ")}</p>
                </div>
                {canManage && (
                  <div className="flex gap-1">
                    <Button variant="quiet" aria-label={`Edit ${service.name}`} onClick={() => setEditing(service)}>
                      Edit
                    </Button>
                    <Button
                      variant="quiet"
                      aria-label={`${service.archived_at ? "Restore" : "Archive"} ${service.name}`}
                      disabled={archive.isPending}
                      onClick={() => archive.mutate({ id: service.id, archived: !service.archived_at })}
                    >
                      {service.archived_at ? "Restore" : "Archive"}
                    </Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Panel>
      {editing && <ServiceDialog service={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function ServiceDialog({ service, onClose }: { service: Service | null; onClose: () => void }) {
  const save = useSave(
    (body: Omit<Service, "id" | "archived_at">) =>
      api(service ? `/services/${service.id}` : "/services", { method: service ? "PUT" : "POST", body }),
    REFRESH,
  );
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name)).trim();
    save.mutate(
      {
        name: text("name"),
        description: text("description"),
        problems: text("problems")
          .split("\n")
          .map((line) => line.trim())
          .filter(Boolean),
        ideal_customer: text("ideal_customer") || null,
        page_url: text("page_url") || null,
      },
      { onSuccess: onClose },
    );
  }
  const errors = save.error?.fields ?? {};
  // One line can be wrong on its own, for example "problems.2".
  const problemsError = Object.entries(errors).find(([name]) => name.startsWith("problems"))?.[1];
  return (
    <Dialog title={service ? `Edit ${service.name}` : "Add a service"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <TextField label="Name" name="name" required minLength={2} maxLength={120} defaultValue={service?.name} error={errors.name} />
        <TextArea
          label="What you do"
          name="description"
          required
          minLength={10}
          maxLength={2000}
          defaultValue={service?.description}
          hint="Plain facts. Emails may repeat what you write here."
          error={errors.description}
        />
        <TextArea
          label="Problems it fixes"
          name="problems"
          required
          defaultValue={service?.problems.join("\n")}
          placeholder={"Website is slow on phones\nNo online booking"}
          hint="One per line. Use problems someone could see from outside."
          error={problemsError}
        />
        <TextField
          label="Best suited to"
          name="ideal_customer"
          maxLength={500}
          defaultValue={service?.ideal_customer ?? ""}
          hint="Optional"
          error={errors.ideal_customer}
        />
        <TextField
          label="Page about this service"
          name="page_url"
          type="url"
          maxLength={500}
          placeholder="https://"
          defaultValue={service?.page_url ?? ""}
          hint="Optional"
          error={errors.page_url}
        />
        <FormError error={save.error} />
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={save.isPending}>
            {service ? "Save service" : "Add service"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
