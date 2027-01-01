"use client";

import Link from "next/link";
import { ArrowRight, CloudSun, Flame, Info } from "lucide-react";

import type {
  FieldResponse,
  FireAlertResponse,
  FireDetectionResponse,
} from "@agrosat/api-client";

import { api, loadFieldDirectory } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApiResource } from "@/lib/use-api-resource";
import { confidenceClasses, formatNumber } from "@/lib/format";
import {
  confidenceSentence,
  confidenceWord,
  describeDistanceTo,
  describeSatellite,
  formatDateTimePlain,
  formatDayNumber,
  relativeDayLabel,
  weatherDaySummary,
  weatherDays,
  type WeatherDay,
} from "@/lib/plain-language";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

interface WeatherOverview {
  fieldId: string;
  fieldName: string;
  day: WeatherDay;
}

interface Overview {
  farmTotal: number;
  fieldCount: number;
  weather: WeatherOverview | null;
}

async function loadOverview(): Promise<Overview> {
  const farmPage = await api.listFarms({ limit: 50 });
  const fields: FieldResponse[] = [];
  for (const farm of farmPage.items.slice(0, 5)) {
    const fieldPage = await api.listFields(farm.id, { limit: 100 });
    fields.push(...fieldPage.items);
  }

  let weather: WeatherOverview | null = null;
  for (const field of fields.slice(0, 3)) {
    const observations = await api.listFieldObservations(field.id, { limit: 100 });
    const latest = weatherDays(observations.items).find((day) => day.recorded > 0);
    if (latest) {
      weather = { fieldId: field.id, fieldName: field.name, day: latest };
      break;
    }
  }

  return { farmTotal: farmPage.total, fieldCount: fields.length, weather };
}

function SectionHeading({
  icon: Icon,
  title,
  href,
  linkLabel,
}: {
  icon: typeof Flame;
  title: string;
  href?: string;
  linkLabel?: string;
}) {
  return (
    <div className="mb-3 flex items-center justify-between gap-4">
      <h2 className="flex items-center gap-2 font-display text-xl tracking-tight">
        <Icon aria-hidden="true" className="size-4 text-primary" />
        {title}
      </h2>
      {href && linkLabel && (
        <Button asChild variant="ghost" size="sm">
          <Link href={href}>
            {linkLabel} <ArrowRight aria-hidden="true" className="size-4" />
          </Link>
        </Button>
      )}
    </div>
  );
}

function AlertRow({ alert, target }: { alert: FireAlertResponse; target: string }) {
  return (
    <Link
      href="/alerts"
      className="animate-fade-up flex flex-col gap-1 rounded-md border border-border bg-card px-4 py-3 transition-colors hover:border-primary/50"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-medium">
          Heat spot {describeDistanceTo(alert.distance_m, target)}
        </p>
        <Badge variant="default">Active</Badge>
      </div>
      <p className="text-xs text-muted-foreground">
        Seen around {formatDayNumber(alert.window_start.slice(0, 10))} ·{" "}
        {alert.detection_count} satellite reading(s) · {confidenceSentence(alert.confidence)}
      </p>
    </Link>
  );
}

export default function DashboardPage() {
  const { session } = useAuth();
  const firstName =
    session.kind === "authenticated" ? session.user.display_name.split(/\s+/)[0] : null;

  const alerts = useApiResource(() => api.listFireAlerts({ limit: 10 }), []);
  const fires = useApiResource(() => api.listFires({ limit: 5 }), []);
  const overview = useApiResource(loadOverview, []);
  const directory = useApiResource(loadFieldDirectory, []);

  const activeAlerts =
    alerts.resource.kind === "ready"
      ? alerts.resource.data.items.filter((alert) => alert.status === "active")
      : [];
  const fieldNames = directory.resource.kind === "ready" ? directory.resource.data : null;
  const anyError =
    alerts.resource.kind === "error" ||
    fires.resource.kind === "error" ||
    overview.resource.kind === "error";

  return (
    <div>
      <PageHeader
        title={firstName ? `Hello, ${firstName}` : "Home"}
        lede="Here is what NASA satellites saw around your fields."
      />

      {anyError && (
        <p role="alert" className="mb-6 text-sm text-destructive">
          Some of your information could not be loaded right now. Please try again in a moment.
        </p>
      )}

      {/* Fire alerts first: the safety signal a farmer looks for */}
      <section aria-label="Fire alerts" className="mb-12">
        <SectionHeading icon={Flame} title="Fire alerts" href="/alerts" linkLabel="All alerts" />
        {alerts.resource.kind === "loading" && <ListSkeleton rows={2} />}
        {alerts.resource.kind === "ready" && activeAlerts.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No active fire alerts. You will see a warning here when a satellite sees a heat spot
            close to one of your fields.
          </p>
        )}
        {alerts.resource.kind === "ready" && activeAlerts.length > 0 && (
          <div className="flex flex-col gap-2">
            {activeAlerts.slice(0, 3).map((alert) => (
              <AlertRow
                key={alert.id}
                alert={alert}
                target={fieldNames?.get(alert.field_id)?.fieldName ?? "your field"}
              />
            ))}
          </div>
        )}
      </section>

      {/* Weather: one plain line about the latest day we have */}
      <section aria-label="Weather" className="mb-12">
        <SectionHeading
          icon={CloudSun}
          title="Weather on your fields"
          href="/farms"
          linkLabel="My farms"
        />
        {overview.resource.kind === "loading" && (
          <div className="space-y-3">
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-4 w-80 max-w-full" />
          </div>
        )}
        {overview.resource.kind === "ready" && overview.resource.data.fieldCount === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            You have no fields yet. Add a farm and a field to start collecting weather for it.
          </p>
        )}
        {overview.resource.kind === "ready" &&
          overview.resource.data.fieldCount > 0 &&
          !overview.resource.data.weather && (
            <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
              No weather recorded yet. Open one of your fields and press &ldquo;Get weather&rdquo;
              to fetch it from NASA.
            </p>
          )}
        {overview.resource.kind === "ready" && overview.resource.data.weather && (
          <Link
            href={`/fields/${overview.resource.data.weather.fieldId}`}
            className="animate-fade-up flex flex-col gap-1 rounded-md border border-border bg-card px-4 py-4 transition-colors hover:border-primary/50"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="font-medium">{overview.resource.data.weather.fieldName}</p>
              <span className="text-xs text-muted-foreground">
                {formatDayNumber(overview.resource.data.weather.day.date)} (
                {relativeDayLabel(`${overview.resource.data.weather.day.date}T00:00:00Z`)})
              </span>
            </div>
            <p className="text-sm text-muted-foreground">
              {weatherDaySummary(overview.resource.data.weather.day)}
            </p>
          </Link>
        )}
      </section>

      {/* Latest heat spots seen anywhere in the stored catalogue */}
      <section aria-label="Latest heat spots" className="mb-12">
        <SectionHeading
          icon={Flame}
          title="Latest heat spots"
          href="/fires"
          linkLabel="Fire watch"
        />
        {fires.resource.kind === "loading" && <ListSkeleton rows={4} />}
        {fires.resource.kind === "ready" && fires.resource.data.items.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No heat spots stored yet. Fetch fire data from one of your fields to fill this list.
          </p>
        )}
        {fires.resource.kind === "ready" &&
          fires.resource.data.items
            .slice(0, 4)
            .map((detection: FireDetectionResponse, index) => (
              <Link
                key={detection.id}
                href={`/fires/${detection.id}`}
                className="animate-fade-up flex flex-col gap-1 border-b border-border py-3 transition-colors hover:text-primary"
                style={{ animationDelay: `${index * 60}ms` }}
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="text-sm font-medium">
                    {formatDateTimePlain(detection.acquired_at)}{" "}
                    <span className="font-normal text-muted-foreground">
                      ({relativeDayLabel(detection.acquired_at)})
                    </span>
                  </p>
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs ${confidenceClasses(detection.confidence)}`}
                  >
                    {confidenceWord(detection.confidence)} confidence
                  </span>
                </div>
                <p className="text-xs text-muted-foreground">
                  {detection.frp !== null ? `Heat power ${formatNumber(detection.frp, 1)} MW · ` : ""}
                  Seen by {describeSatellite(detection.satellite)} satellite
                </p>
              </Link>
            ))}
      </section>

      <aside className="flex gap-3 rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
        <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-primary" />
        <div className="space-y-1">
          <p>
            <span className="font-medium text-foreground">Weather</span> comes from NASA&apos;s
            weather model for the area around each field. It is usually 2 to 3 days behind today.
          </p>
          <p>
            <span className="font-medium text-foreground">A heat spot</span> is a satellite reading
            of fire-like heat. It is usually a few hours old, and it is not a confirmed fire.
          </p>
        </div>
      </aside>
    </div>
  );
}
