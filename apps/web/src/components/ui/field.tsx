"use client";

import { useId, type ComponentProps, type ReactNode } from "react";

const CONTROL =
  "w-full rounded-control border border-line-strong bg-surface px-3 py-2 text-ink " +
  "placeholder:text-muted [&[readonly]]:bg-sunken disabled:bg-sunken disabled:text-muted " +
  "aria-invalid:border-danger";

interface FieldProps {
  label: string;
  hint?: ReactNode;
  error?: string;
}

function useField({ label, hint, error }: FieldProps, control: (props: object) => ReactNode) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold text-ink">
        {label}
      </label>
      {control({
        id,
        "aria-invalid": error ? true : undefined,
        "aria-describedby": note ? `${id}-note` : undefined,
      })}
      {note && (
        <p id={`${id}-note`} className={`mt-1.5 text-sm ${error ? "text-danger" : "text-muted"}`}>
          {note}
        </p>
      )}
    </div>
  );
}

export function TextField({ label, hint, error, ...props }: FieldProps & ComponentProps<"input">) {
  return useField({ label, hint, error }, (a11y) => (
    <input className={CONTROL} {...props} {...a11y} />
  ));
}

export function TextArea({ label, hint, error, ...props }: FieldProps & ComponentProps<"textarea">) {
  return useField({ label, hint, error }, (a11y) => (
    <textarea rows={3} className={CONTROL} {...props} {...a11y} />
  ));
}

export function SelectField({ label, hint, error, ...props }: FieldProps & ComponentProps<"select">) {
  return useField({ label, hint, error }, (a11y) => (
    <select className={CONTROL} {...props} {...a11y} />
  ));
}
