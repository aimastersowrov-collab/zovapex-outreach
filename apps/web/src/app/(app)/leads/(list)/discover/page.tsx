"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { ConfidenceBadge } from "@/components/confidence";
import { Button, ButtonLink } from "@/components/ui/button";
import { Badge, FormError, LoadError, Panel, PermissionDenied, Skeleton } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { api, type DiscoveryPreview, type DiscoveryProvider, type Job, type Organization } from "@/lib/api";
import { countryOptions } from "@/lib/countries";
import { formatDay, formatNumber } from "@/lib/format";
import { useCan, useSave } from "@/lib/hooks";

interface Search {
  provider: string;
  country_code: string;
  keyword: string;
  locality: string | null;
  region: string | null;
  website_required: boolean;
}

export default function DiscoverPage() {
  const allowed = useCan("leads:write");
  const providers = useQuery({
    queryKey: ["discovery-providers"],
    queryFn: () => api<DiscoveryProvider[]>("/discovery/providers"),
    enabled: allowed,
  });
  const organization = useQuery({
    queryKey: ["organization"],
    queryFn: () => api<Organization>("/organizations/current"),
  });
  if (!allowed) return <PermissionDenied need="Finding businesses is for people who work on leads." />;
  if (providers.isPending || providers.isError || organization.isPending) {
    return (
      <Panel>
        {providers.isError ? (
          <LoadError error={providers.error} onRetry={() => providers.refetch()} />
        ) : (
          <Skeleton rows={5} />
        )}
      </Panel>
    );
  }
  const provider = providers.data.find((item) => item.coverage.length > 0);
  return provider ? <Finder provider={provider} home={organization.data?.country_code ?? null} /> : <NotLoaded />;
}

// Only hints for the form. Every loaded country can be searched, listed here or not.
const EXAMPLES: Record<string, { locality: string; region: string }> = {
  AU: { locality: "Parramatta", region: "NSW" },
  US: { locality: "Austin", region: "TX" },
  CA: { locality: "Toronto", region: "ON" },
};

function NotLoaded() {
  return (
    <Panel>
      <div className="px-5 py-10">
        <h2 className="text-base">The business directory is not loaded yet</h2>
        <p className="mt-1 mb-4 max-w-prose text-muted">
          Searches use a copy of an open business directory. Whoever runs this Zovapex installation has to load at least
          one country first. Until then, you can import a list.
        </p>
        <ButtonLink href="/leads/import">Import CSV</ButtonLink>
      </div>
    </Panel>
  );
}

/** `home` is the workspace's own country, the most likely place to look first. */
function Finder({ provider, home }: { provider: DiscoveryProvider; home: string | null }) {
  const [country, setCountry] = useState(
    (provider.coverage.find((item) => item.country_code === home) ?? provider.coverage[0]!).country_code,
  );
  const example = EXAMPLES[country];
  const [search, setSearch] = useState<Search | null>(null);
  const coverage = provider.coverage.find((item) => item.country_code === country)!;
  const names = new Map(countryOptions().map((item) => [item.code, item.name]));
  const preview = useSave((body: Search) => api<DiscoveryPreview>("/discovery/preview", { method: "POST", body }));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const optional = (name: string) => String(form.get(name) ?? "").trim() || null;
    const next = {
      provider: provider.name,
      country_code: country,
      keyword: String(form.get("keyword")),
      locality: optional("locality"),
      region: optional("region"),
      website_required: form.get("website_required") === "on",
    };
    preview.mutate(next, { onSuccess: () => setSearch(next) });
  }
  // An error about the whole request, such as a missing place, has no field of its own.
  const general = preview.error?.fields.body;
  return (
    <div className="space-y-6">
      <Panel title="Who are you looking for?">
        {/* Results always belong to the search shown in the form. */}
        <form onSubmit={submit} onChange={() => setSearch(null)} className="space-y-4 p-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField
              label="Type of business"
              name="keyword"
              required
              minLength={2}
              maxLength={80}
              placeholder="dentist"
              hint="Matches the category or the name. One word works best."
              error={preview.error?.fields.keyword}
            />
            <SelectField label="Country" value={country} onChange={(event) => setCountry(event.target.value)}>
              {provider.coverage.map((item) => (
                <option key={item.country_code} value={item.country_code}>
                  {names.get(item.country_code) ?? item.country_code}
                </option>
              ))}
            </SelectField>
            <TextField
              label="City or suburb"
              name="locality"
              maxLength={120}
              placeholder={example?.locality}
              hint="Must match the listing exactly. To cover a whole city with its suburbs, search by state."
              error={general}
            />
            <TextField
              label="State or region"
              name="region"
              maxLength={120}
              placeholder={example?.region}
              hint={example ? `Use the short form, such as ${example.region}.` : undefined}
            />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="website_required" defaultChecked className="size-4 accent-accent" />
            Only businesses with their own website
          </label>
          <FormError error={preview.error} />
          <Button type="submit" busy={preview.isPending}>
            Search
          </Button>
        </form>
      </Panel>
      {search && preview.data && <Results search={search} preview={preview.data} />}
      <p className="text-sm text-muted">
        {provider.label}: {formatNumber(coverage.business_count)} businesses in {names.get(country) ?? country}, as of{" "}
        {formatDay(coverage.as_of)}. {provider.licence} Some listings will be out of date.
      </p>
    </div>
  );
}

function Results({ search, preview }: { search: Search; preview: DiscoveryPreview }) {
  const router = useRouter();
  const [limit, setLimit] = useState("50");
  const start = useSave(
    () => api<Job>("/discovery/jobs", { method: "POST", body: { ...search, max_leads: Number(limit) } }),
    ["jobs", "audit-logs"],
  );
  if (preview.count === 0) {
    return (
      <Panel>
        <p className="px-5 py-8 text-muted">
          Nothing matches. Try a broader word, check the spelling of the city, or include businesses without a website.
        </p>
      </Panel>
    );
  }
  return (
    <Panel
      title={`${formatNumber(preview.count)}${preview.more ? "+" : ""} ${preview.count === 1 ? "business" : "businesses"} found`}
      description={preview.count > preview.sample.length ? `Showing the first ${preview.sample.length}.` : undefined}
      action={
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-2 text-sm">
            Add up to
            <select
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              className="rounded-control border border-line-strong bg-surface px-2 py-1.5 text-sm text-ink"
            >
              {["10", "50", "100", "250", "500"].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          </label>
          <Button
            busy={start.isPending}
            onClick={() => start.mutate(undefined, { onSuccess: () => router.push("/leads/jobs") })}
          >
            Add to leads
          </Button>
        </div>
      }
    >
      {start.error && (
        <div className="p-5 pb-0">
          <FormError error={start.error} />
        </div>
      )}
      <ul className="divide-y divide-line">
        {preview.sample.map((match, index) => (
          <li key={match.source_url ?? index} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-5 py-3">
            <div className="min-w-0 flex-1 basis-60">
              <p className="truncate font-semibold text-ink">{match.name}</p>
              <p className="truncate text-sm text-muted">
                {[match.website_url?.replace(/^https?:\/\/(www\.)?|\/$/g, "") ?? "No website", match.category, match.locality]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            </div>
            {match.existing_lead_id && (
              <Link href={`/leads/${match.existing_lead_id}`}>
                <Badge>In your leads</Badge>
              </Link>
            )}
            {match.confidence && (
              <span title={match.confidence_reasons.join(". ")}>
                <ConfidenceBadge level={match.confidence} />
              </span>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}
