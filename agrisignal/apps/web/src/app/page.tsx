import Link from "next/link";
import { ArrowRight } from "lucide-react";

import { ApiStatus } from "@/components/api-status";
import { ContourLines } from "@/components/contour";
import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col px-6 py-14 sm:py-20">
      <ContourLines className="h-10 w-52 text-primary/40 [&_path]:stroke-current [&_path]:stroke-[1.5]" />

      <h1 className="mt-8 max-w-3xl font-display text-4xl leading-tight tracking-tight text-balance sm:text-6xl">
        The sky over your fields, written down.
      </h1>
      <p className="mt-5 max-w-xl text-lg text-muted-foreground">
        AgriSignal keeps a farm ledger fed by NASA&apos;s open satellites: daily weather from
        POWER, fire pixels from FIRMS — with the provenance of every number attached.
      </p>

      <div className="mt-8 flex flex-wrap items-center gap-4">
        <Button asChild className="h-10 px-5">
          <Link href="/login">
            Open the ledger <ArrowRight aria-hidden className="size-4" />
          </Link>
        </Button>
        <Link
          href="/register"
          className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          Or create an account
        </Link>
      </div>

      <section className="mt-16 border-t border-border pt-8">
        <h2 className="font-display text-2xl tracking-tight">What it does today</h2>
        <dl className="mt-4 max-w-2xl text-sm">
          {(
            [
              [
                "Farms and fields",
                "Register a farm, draw field boundaries as GeoJSON, keep one owner per farm.",
              ],
              [
                "Weather",
                "NASA POWER daily observations per field, requested and stored with units and provenance.",
              ],
              [
                "Fire watch",
                "MODIS, VIIRS and Landsat fire pixels with distance to your fields, never called a verified fire.",
              ],
              [
                "Alerts",
                "A proximity alert when a detection falls within 25 km of a field — evidence attached, wording careful.",
              ],
            ] as const
          ).map(([term, detail]) => (
            <div key={term} className="flex flex-col gap-1 border-b border-border/60 py-3 sm:flex-row sm:gap-6">
              <dt className="w-36 shrink-0 font-medium">{term}</dt>
              <dd className="text-muted-foreground">{detail}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-4 max-w-2xl text-xs text-muted-foreground">
          A detection is a satellite pixel classified as fire. It is not a fire perimeter and
          not proof that a field is burning. Crop models and advisories come in later
          milestones; nothing here pretends otherwise.
        </p>
      </section>

      <section className="mt-12 max-w-2xl">
        <ApiStatus />
      </section>
    </main>
  );
}
