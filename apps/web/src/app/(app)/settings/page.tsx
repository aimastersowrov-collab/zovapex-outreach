"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { FormError, LoadError, Notice, Panel, Skeleton } from "@/components/ui/feedback";
import { SelectField, TextArea, TextField } from "@/components/ui/field";
import { api, type Organization } from "@/lib/api";
import { countryOptions } from "@/lib/countries";
import { useCan, useSave } from "@/lib/hooks";

export default function WorkspaceSettingsPage() {
  const organization = useQuery({
    queryKey: ["organization"],
    queryFn: () => api<Organization>("/organizations/current"),
  });
  return (
    <Panel title="Workspace details" description="Used to identify you as the sender in every outreach email.">
      {organization.isPending ? (
        <Skeleton rows={6} />
      ) : organization.isError ? (
        <LoadError error={organization.error} onRetry={() => organization.refetch()} />
      ) : (
        <DetailsForm organization={organization.data} />
      )}
    </Panel>
  );
}

function DetailsForm({ organization }: { organization: Organization }) {
  const canUpdate = useCan("organization:update");
  const countries = useMemo(() => countryOptions(), []);
  const timezones = useMemo(
    () => [...new Set([organization.timezone, "UTC", ...Intl.supportedValuesOf("timeZone")])].sort(),
    [organization.timezone],
  );
  const save = useSave(
    (body: Record<string, string | null>) => api("/organizations/current", { method: "PATCH", body }),
    ["organization", "me", "overview", "audit-logs"],
  );
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const optional = (name: string) => String(form.get(name) ?? "").trim() || null;
    save.mutate({
      name: String(form.get("name")),
      timezone: String(form.get("timezone")),
      country_code: optional("country_code"),
      website_url: optional("website_url"),
      postal_address: optional("postal_address"),
    });
  }
  const errors = save.error?.fields ?? {};
  return (
    <form onSubmit={submit} onChange={() => save.isSuccess && save.reset()} className="max-w-xl p-5">
      <fieldset disabled={!canUpdate} className="space-y-5">
        <TextField
          label="Workspace name"
          name="name"
          required
          maxLength={120}
          defaultValue={organization.name}
          error={errors.name}
        />
        <TextField
          label="Website"
          name="website_url"
          type="url"
          placeholder="https://"
          defaultValue={organization.website_url ?? ""}
          error={errors.website_url}
        />
        <div className="grid gap-5 sm:grid-cols-2">
          <SelectField
            label="Country"
            name="country_code"
            defaultValue={organization.country_code ?? ""}
            error={errors.country_code}
          >
            <option value="">Not set</option>
            {countries.map((country) => (
              <option key={country.code} value={country.code}>
                {country.name}
              </option>
            ))}
          </SelectField>
          <SelectField label="Time zone" name="timezone" defaultValue={organization.timezone} error={errors.timezone}>
            {timezones.map((zone) => (
              <option key={zone} value={zone}>
                {zone.replaceAll("_", " ")}
              </option>
            ))}
          </SelectField>
        </div>
        <TextArea
          label="Postal address"
          name="postal_address"
          maxLength={500}
          defaultValue={organization.postal_address ?? ""}
          hint="A real address where you receive mail. It is shown in the footer of outreach emails."
          error={errors.postal_address}
        />
        <FormError error={save.error} />
        {save.isSuccess && <Notice tone="success">Changes saved.</Notice>}
        {canUpdate ? (
          <Button type="submit" busy={save.isPending}>
            Save changes
          </Button>
        ) : (
          <p className="text-sm text-muted">Only owners and admins can change these details.</p>
        )}
      </fieldset>
    </form>
  );
}
