"use client";

import Link from "next/link";
import { ArrowRight, Flame, Satellite, Sprout, TriangleAlert } from "lucide-react";

import { ApiStatus } from "@/components/api-status";
import { ContourLines } from "@/components/contour";
import { SkyArt } from "@/components/sky-art";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth";

const CAPABILITIES = [
  {
    icon: Sprout,
    title: "Farms and fields",
    detail: "Boundaries as GeoJSON, one owner per farm.",
  },
  {
    icon: Satellite,
    title: "Weather",
    detail: "NASA POWER daily observations per field, with provenance.",
  },
  {
    icon: Flame,
    title: "Fire watch",
    detail: "MODIS, VIIRS and Landsat fire pixels near your fields.",
  },
  {
    icon: TriangleAlert,
    title: "Alerts",
    detail: "A proximity alert when a detection falls within 25 km.",
  },
] as const;

export default function Home() {
  const { session } = useAuth();
  const authenticated = session.kind === "authenticated";

  return (
    <div className="relative flex min-h-dvh flex-col overflow-hidden">
      <SkyArt className="pointer-events-none absolute -top-24 right-[-260px] size-[620px] text-primary sm:right-[-120px] lg:right-[-40px] lg:size-[700px]" />

      <header className="relative z-10 mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-7">
        <Link href="/" className="flex flex-col">
          <span className="font-display text-xl tracking-tight">AgroSat</span>
          <ContourLines
            animated
            className="mt-1 h-5 w-24 text-primary/45 [&_path]:stroke-current [&_path]:stroke-[1.5]"
          />
        </Link>
        <div className="flex items-center gap-4">
          <span className="hidden sm:inline-flex">
            <ApiStatus />
          </span>
          {!authenticated && (
            <Link
              href="/login"
              className="text-sm text-muted-foreground underline-offset-4 transition-colors hover:text-foreground hover:underline"
            >
              Sign in
            </Link>
          )}
        </div>
      </header>

      <main className="relative z-10 mx-auto flex w-full max-w-6xl flex-1 flex-col px-6 pb-10">
        <section className="max-w-2xl pt-12 sm:pt-24">
          <h1
            className="animate-fade-up font-display text-4xl leading-[1.05] tracking-tight text-balance sm:text-6xl"
            style={{ animationDelay: "60ms" }}
          >
            The sky over your fields, written down.
          </h1>
          <p
            className="animate-fade-up mt-6 max-w-lg text-lg text-muted-foreground"
            style={{ animationDelay: "160ms" }}
          >
            A farm ledger fed by NASA&apos;s open satellites.
          </p>

          <div
            className="animate-fade-up mt-9 flex flex-wrap items-center gap-4"
            style={{ animationDelay: "260ms" }}
          >
            {authenticated ? (
              <Button asChild className="h-10 px-5">
                <Link href="/dashboard">
                  Open overview <ArrowRight aria-hidden="true" className="size-4" />
                </Link>
              </Button>
            ) : (
              <>
                <Button asChild className="h-10 px-5">
                  <Link href="/login">
                    Open the ledger <ArrowRight aria-hidden="true" className="size-4" />
                  </Link>
                </Button>
                <Link
                  href="/register"
                  className="text-sm text-muted-foreground underline-offset-4 transition-colors hover:text-foreground hover:underline"
                >
                  Create an account
                </Link>
              </>
            )}
          </div>
        </section>

        <section className="mt-24 max-w-2xl border-t border-border pt-8 sm:mt-32">
          <h2
            className="animate-fade-up font-display text-2xl tracking-tight"
            style={{ animationDelay: "80ms" }}
          >
            What it does today
          </h2>
          <dl className="mt-4 text-sm">
            {CAPABILITIES.map(({ icon: Icon, title, detail }, index) => (
              <div
                key={title}
                className="animate-fade-up flex items-start gap-4 border-b border-border/60 py-3.5"
                style={{ animationDelay: `${180 + index * 70}ms` }}
              >
                <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-primary" />
                <div className="flex flex-col gap-1 sm:flex-row sm:gap-6">
                  <dt className="w-36 shrink-0 font-medium">{title}</dt>
                  <dd className="text-muted-foreground">{detail}</dd>
                </div>
              </div>
            ))}
          </dl>
          <p
            className="animate-fade-up mt-5 max-w-xl text-xs text-muted-foreground"
            style={{ animationDelay: "520ms" }}
          >
            A satellite pixel classified as fire is not a verified fire.
          </p>
        </section>

        <footer className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-16 text-xs text-muted-foreground">
          <span>NASA POWER · NASA FIRMS · PostGIS</span>
          <span className="sm:hidden">
            <ApiStatus />
          </span>
          <span>Open data, cited provenance.</span>
        </footer>
      </main>
    </div>
  );
}
