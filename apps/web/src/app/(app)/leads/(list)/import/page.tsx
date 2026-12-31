"use client";

import { useRouter } from "next/navigation";
import { useId, useMemo, useState, type ChangeEvent } from "react";

import { Button } from "@/components/ui/button";
import { FormError, Notice, Panel, PermissionDenied } from "@/components/ui/feedback";
import { SelectField } from "@/components/ui/field";
import { api, type ImportPreview, type Job } from "@/lib/api";
import { countryOptions } from "@/lib/countries";
import { MAX_CSV_BYTES, decodeCsv } from "@/lib/csv";
import { formatNumber } from "@/lib/format";
import { useCan, useSave } from "@/lib/hooks";

const FIELDS = [
  { name: "name", label: "Business name (required)" },
  { name: "website_url", label: "Website" },
  { name: "phone", label: "Phone" },
  { name: "category", label: "Category" },
  { name: "address", label: "Street address" },
  { name: "locality", label: "City" },
  { name: "region", label: "State or region" },
  { name: "postcode", label: "Postcode" },
  { name: "country_code", label: "Country" },
];

interface CsvFile {
  filename: string;
  content: string;
}

export default function ImportPage() {
  const allowed = useCan("leads:write");
  const [file, setFile] = useState<CsvFile | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const inputId = useId();
  const preview = useSave((body: CsvFile) => api<ImportPreview>("/leads/imports/preview", { method: "POST", body }));

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    preview.reset();
    setFile(null);
    setProblem(null);
    if (!chosen) return;
    if (chosen.size > MAX_CSV_BYTES) {
      setProblem("This file is larger than 4 MB. Split it into smaller files.");
      return;
    }
    const next = { filename: chosen.name.slice(0, 200), content: decodeCsv(await chosen.arrayBuffer()) };
    setFile(next);
    preview.mutate(next);
  }

  if (!allowed) return <PermissionDenied need="Importing is for people who work on leads." />;
  return (
    <div className="space-y-6">
      <Panel
        title="Choose a file"
        description="A CSV file with column names in the first row. Up to 10,000 rows and 4 MB."
      >
        <div className="space-y-4 p-5">
          <label htmlFor={inputId} className="sr-only">
            CSV file
          </label>
          <input
            id={inputId}
            type="file"
            accept=".csv,.tsv,.txt,text/csv"
            onChange={choose}
            className="block w-full text-sm file:mr-4 file:cursor-pointer file:rounded-control file:border file:border-solid file:border-line-strong file:bg-surface file:px-3.5 file:py-2 file:font-semibold file:text-ink hover:file:bg-sunken"
          />
          {problem && <Notice tone="danger">{problem}</Notice>}
          {preview.error && (
            <Notice tone="danger">{preview.error.fields.content ?? preview.error.message}</Notice>
          )}
          {preview.isPending && <p role="status">Reading the file…</p>}
        </div>
      </Panel>
      {file && preview.data && <Mapping key={file.content} file={file} preview={preview.data} />}
    </div>
  );
}

function Mapping({ file, preview }: { file: CsvFile; preview: ImportPreview }) {
  const router = useRouter();
  const countries = useMemo(() => countryOptions(), []);
  const [mapping, setMapping] = useState(preview.mapping);
  const [country, setCountry] = useState("");
  const start = useSave(
    () =>
      api<Job>("/leads/imports", {
        method: "POST",
        body: { ...file, mapping, default_country: country || null },
      }),
    ["jobs", "audit-logs"],
  );
  function assign(field: string, column: string) {
    const next = { ...mapping };
    if (column === "") delete next[field];
    else next[field] = Number(column);
    setMapping(next);
  }
  const used = new Set(Object.values(mapping));
  const ignored = preview.headers.filter((_, index) => !used.has(index));
  return (
    <Panel
      title="Match your columns"
      description={`${formatNumber(preview.row_count)} ${preview.row_count === 1 ? "row" : "rows"} in ${file.filename}`}
    >
      <div className="space-y-6 p-5">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FIELDS.map((field) => (
            <SelectField
              key={field.name}
              label={field.label}
              value={mapping[field.name] ?? ""}
              onChange={(event) => assign(field.name, event.target.value)}
            >
              <option value="">Not in this file</option>
              {preview.headers.map((header, index) => (
                <option key={index} value={index}>
                  {header}
                </option>
              ))}
            </SelectField>
          ))}
          <SelectField
            label="Country when a row has none"
            value={country}
            onChange={(event) => setCountry(event.target.value)}
          >
            <option value="">Leave empty</option>
            {countries.map((item) => (
              <option key={item.code} value={item.code}>
                {item.name}
              </option>
            ))}
          </SelectField>
        </div>
        <div>
          <h3 className="mb-2 text-sm">First rows, as they will be read</h3>
          <div className="overflow-x-auto rounded-control border border-line">
            <table className="w-full text-left text-sm">
              <thead className="bg-sunken">
                <tr>
                  {FIELDS.filter((field) => field.name in mapping).map((field) => (
                    <th key={field.name} scope="col" className="px-3 py-2 font-semibold whitespace-nowrap text-ink">
                      {field.label.replace(" (required)", "")}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {preview.sample.map((row, index) => (
                  <tr key={index}>
                    {FIELDS.filter((field) => field.name in mapping).map((field) => (
                      <td key={field.name} className="max-w-60 truncate px-3 py-2">
                        {row[mapping[field.name]!] || <span className="text-muted">Empty</span>}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        {ignored.length > 0 && <p className="text-sm text-muted">Not imported: {ignored.join(", ")}.</p>}
        <Notice>
          Email addresses are not imported yet. Zovapex first needs to record where each address came from and whether
          you may write to it. Keep your file for that step.
        </Notice>
        <p className="text-sm text-muted">
          Businesses you already have are kept as they are; the file only fills in details that are missing.
        </p>
        <FormError error={start.error} />
        {start.error && Object.values(start.error.fields).map((text) => (
          <Notice key={text} tone="danger">
            {text}
          </Notice>
        ))}
        <Button
          busy={start.isPending}
          disabled={!("name" in mapping)}
          onClick={() => start.mutate(undefined, { onSuccess: () => router.push("/leads/jobs") })}
        >
          Import {formatNumber(preview.row_count)} {preview.row_count === 1 ? "row" : "rows"}
        </Button>
      </div>
    </Panel>
  );
}
