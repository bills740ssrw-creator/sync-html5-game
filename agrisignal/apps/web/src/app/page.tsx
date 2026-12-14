import { AlertTriangle, CloudSun, Satellite, Sprout } from "lucide-react";

import { ApiStatus } from "@/components/api-status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

const plannedCapabilities = [
  {
    icon: Sprout,
    title: "Daily agricultural advisories",
    description:
      "Location-specific, crop-specific guidance farmers can act on, in their language.",
  },
  {
    icon: Satellite,
    title: "Crop health monitoring",
    description:
      "Vegetation indices from Sentinel-2, Landsat and MODIS with explicit data provenance.",
  },
  {
    icon: CloudSun,
    title: "Irrigation intelligence",
    description:
      "FAO-56 soil water balance driven by satellite and meteorological observations.",
  },
  {
    icon: AlertTriangle,
    title: "Extreme-event warnings",
    description:
      "Heatwave, frost, drought, heavy rainfall and fire risk from transparent thresholds.",
  },
] as const;

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col gap-12 px-6 py-16 sm:py-24">
      <section className="flex flex-col gap-5">
        <Badge variant="outline" className="w-fit">
          Engineering foundation · Milestone 1
        </Badge>
        <h1 className="text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
          AgriSignal
        </h1>
        <p className="max-w-2xl text-lg text-muted-foreground">
          Global agricultural intelligence and early warning — satellite
          observations, meteorological data and crop models turned into
          actionable, understandable recommendations for farmers.
        </p>
        <div className="flex flex-wrap gap-3">
          <Button asChild>
            <a href="#capabilities">Planned capabilities</a>
          </Button>
          <Button variant="outline" asChild>
            <a href="#foundation">Foundation status</a>
          </Button>
        </div>
      </section>

      <section id="capabilities" className="flex flex-col gap-6">
        <div className="flex flex-col gap-1">
          <h2 className="text-2xl font-semibold tracking-tight">
            What the platform will provide
          </h2>
          <p className="text-muted-foreground">
            Every capability below is planned work — nothing on this page
            pretends to be live data.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {plannedCapabilities.map(({ icon: Icon, title, description }) => (
            <Card key={title}>
              <CardHeader>
                <div className="mb-2 flex size-9 items-center justify-center rounded-md bg-secondary text-secondary-foreground">
                  <Icon className="size-4" aria-hidden="true" />
                </div>
                <CardTitle className="text-base">{title}</CardTitle>
                <CardDescription>{description}</CardDescription>
              </CardHeader>
              <CardContent>
                <Badge variant="secondary">Planned</Badge>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section id="foundation" className="flex flex-col gap-6">
        <div className="flex flex-col gap-1">
          <h2 className="text-2xl font-semibold tracking-tight">
            Foundation status
          </h2>
          <p className="text-muted-foreground">
            The FastAPI backend and Next.js web app are running; the status
            below is fetched live from the API health endpoints.
          </p>
        </div>
        <ApiStatus />
      </section>
    </main>
  );
}
