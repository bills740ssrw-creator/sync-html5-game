import Link from "next/link";

import { ContourLines } from "@/components/contour";

export default function AuthLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.05fr_1fr]">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-primary p-12 text-primary-foreground lg:flex">
        <ContourLines
          animated
          className="absolute -bottom-10 left-0 h-56 w-[140%] text-primary-foreground/20 [&_path]:stroke-current [&_path]:stroke-[1.5]"
        />
        <Link href="/" className="relative w-fit">
          <span className="font-display text-2xl tracking-tight">AgroSat</span>
        </Link>
        <div className="relative max-w-sm">
          <p className="font-display text-4xl leading-tight tracking-tight">
            The sky over your fields, written down.
          </p>
          <p className="mt-4 text-sm text-primary-foreground/75">
            NASA POWER weather and NASA FIRMS fire data. Provenance on every number.
          </p>
        </div>
        <p className="relative text-xs text-primary-foreground/60">
          NASA POWER · NASA FIRMS · PostGIS
        </p>
      </aside>

      <main className="flex flex-col justify-center px-6 py-12 sm:px-12 lg:px-20">
        <Link href="/" className="mb-12 flex w-fit flex-col lg:hidden">
          <span className="font-display text-2xl tracking-tight">AgroSat</span>
          <ContourLines
            animated
            className="mt-1 h-6 w-28 text-primary/40 [&_path]:stroke-current [&_path]:stroke-[1.5]"
          />
        </Link>
        <div className="animate-fade-up w-full max-w-sm">{children}</div>
      </main>
    </div>
  );
}
