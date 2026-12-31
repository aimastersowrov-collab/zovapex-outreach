import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-sm flex-col px-5 py-10 sm:py-20">
      <Link href="/" className="mb-10 self-start">
        <Logo />
      </Link>
      <main>{children}</main>
    </div>
  );
}
