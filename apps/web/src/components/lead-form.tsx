"use client";

import { useMemo, type FormEvent, type ReactNode } from "react";

import type { ApiError, Lead } from "@/lib/api";
import { countryOptions } from "@/lib/countries";

import { FormError } from "./ui/feedback";
import { SelectField, TextField } from "./ui/field";

export const LEAD_FIELDS = [
  "name",
  "website_url",
  "phone",
  "category",
  "address",
  "locality",
  "region",
  "postcode",
  "country_code",
] as const;
export type LeadInput = Record<(typeof LEAD_FIELDS)[number], string | null>;

/** The details of a business, shared by adding and editing. */
export function LeadForm({
  lead,
  error,
  disabled,
  onSubmit,
  children,
}: {
  lead?: Lead;
  error: ApiError | null;
  disabled?: boolean;
  onSubmit: (values: LeadInput) => void;
  children: ReactNode;
}) {
  const countries = useMemo(() => countryOptions(), []);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    onSubmit(
      Object.fromEntries(LEAD_FIELDS.map((name) => [name, String(form.get(name) ?? "").trim() || null])) as LeadInput,
    );
  }
  const field = (name: (typeof LEAD_FIELDS)[number]) => ({
    name,
    defaultValue: lead?.[name] ?? "",
    error: error?.fields[name],
  });
  return (
    <form onSubmit={submit}>
      <fieldset disabled={disabled} className="space-y-4">
        <TextField label="Business name" required maxLength={200} {...field("name")} />
        <TextField label="Website" placeholder="example.com" maxLength={500} {...field("website_url")} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Phone" maxLength={50} {...field("phone")} />
          <TextField label="Category" maxLength={200} {...field("category")} />
        </div>
        <TextField label="Street address" maxLength={300} {...field("address")} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="City" maxLength={120} {...field("locality")} />
          <TextField label="State or region" maxLength={120} {...field("region")} />
          <TextField label="Postcode" maxLength={20} {...field("postcode")} />
          <SelectField label="Country" {...field("country_code")}>
            <option value="">Not set</option>
            {countries.map((country) => (
              <option key={country.code} value={country.code}>
                {country.name}
              </option>
            ))}
          </SelectField>
        </div>
        <FormError error={error} />
        {children}
      </fieldset>
    </form>
  );
}
