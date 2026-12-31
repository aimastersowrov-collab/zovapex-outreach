"use client";

import Link from "next/link";
import { useSyncExternalStore, type ComponentProps } from "react";

type Variant = "primary" | "secondary" | "quiet" | "danger";

const BASE =
  "inline-flex min-h-9 items-center justify-center gap-2 rounded-control px-3.5 py-1.5 text-sm " +
  "font-semibold whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-55";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-white hover:bg-accent-strong",
  secondary: "border border-line-strong bg-surface text-ink hover:bg-sunken",
  quiet: "text-body hover:bg-sunken hover:text-ink",
  danger: "bg-danger text-white hover:brightness-90",
};

const never = () => () => {};

/** False in server-rendered HTML, true once the page's script is running. */
function useInteractive() {
  return useSyncExternalStore(never, () => true, () => false);
}

export function Button({
  variant = "primary",
  busy = false,
  className = "",
  type = "button",
  disabled,
  ...props
}: ComponentProps<"button"> & { variant?: Variant; busy?: boolean }) {
  // Submitting earlier would post the form to the page itself and lose what was typed.
  const waiting = !useInteractive() && type === "submit";
  return (
    <button
      type={type}
      disabled={disabled || busy || waiting}
      aria-busy={busy || undefined}
      className={`${BASE} ${VARIANTS[variant]} ${className}`}
      {...props}
    />
  );
}

export function ButtonLink({
  variant = "primary",
  className = "",
  ...props
}: ComponentProps<typeof Link> & { variant?: Variant }) {
  return <Link className={`${BASE} ${VARIANTS[variant]} ${className}`} {...props} />;
}
