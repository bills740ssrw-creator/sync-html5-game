"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Flame, Sprout } from "lucide-react";

import type { FieldResponse, NearbyDetectionResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { parsePolygon, squarePolygonAround } from "@/lib/format";
import { ListSkeleton } from "@/components/loading";
import { NearbyFireList } from "@/components/nearby-fire-list";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

const EXAMPLE_POLYGON = `{
  "type": "Polygon",
  "coordinates": [[
    [78.040, 20.045], [78.060, 20.045],
    [78.060, 20.055], [78.040, 20.055],
    [78.040, 20.045]
  ]]
}`;

export default function FarmDetailPage() {
  const params = useParams<{ farmId: string }>();
  const farmId = params.farmId;
  const farm = useApiResource(() => api.getFarm(farmId), [farmId]);
  const fields = useApiResource(() => api.listFields(farmId, { limit: 50 }), [farmId]);
  const nearby = useApiResource(() => api.listFarmFires(farmId, { limit: 10 }), [farmId]);

  const [fieldName, setFieldName] = useState("");
  const [area, setArea] = useState("");
  const [boundary, setBoundary] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const farmLocation = farm.resource.kind === "ready" ? farm.resource.data.location : null;

  async function handleCreateField(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    const parsed = parsePolygon(boundary);
    if (!parsed.ok) {
      setError(parsed.error);
      return;
    }
    setBusy(true);
    try {
      await api.createField(farmId, {
        name: fieldName,
        boundary: { type: "Polygon", coordinates: parsed.coordinates },
        area: Number(area),
      });
      setFieldName("");
      setArea("");
      setBoundary("");
      fields.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Adding the field failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        title={farm.resource.kind === "ready" ? farm.resource.data.name : "Farm"}
        lede={
          farm.resource.kind === "ready"
            ? `${farm.resource.data.country_code}${farm.resource.data.administrative_region ? ` · ${farm.resource.data.administrative_region}` : ""}`
            : undefined
        }
      />

      <section aria-label="Fields on this farm" className="mb-10">
        <h2 className="mb-3 flex items-center gap-2 font-display text-xl tracking-tight">
          <Sprout aria-hidden="true" className="size-4 text-primary" />
          Fields on this farm
        </h2>
        {fields.resource.kind === "loading" && <ListSkeleton rows={2} />}
        {fields.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {fields.resource.message}
          </p>
        )}
        {fields.resource.kind === "ready" && fields.resource.data.items.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No fields yet. A field is one plot of land. Add it below so NASA&apos;s weather and fire
            readings can be matched to it.
          </p>
        )}
        {fields.resource.kind === "ready" &&
          fields.resource.data.items.map((field: FieldResponse, index) => (
            <Link
              key={field.id}
              href={`/fields/${field.id}`}
              className="animate-fade-up flex items-baseline justify-between gap-4 border-b border-border py-3 transition-colors hover:text-primary"
              style={{ animationDelay: `${index * 50}ms` }}
            >
              <span className="font-medium">{field.name}</span>
              <span className="text-right text-sm tabular-nums text-muted-foreground">
                {field.area} {field.area_unit} · {field.centroid.latitude.toFixed(2)},{" "}
                {field.centroid.longitude.toFixed(2)}
              </span>
            </Link>
          ))}
      </section>

      <section aria-label="Fire near this farm" className="mb-10">
        <h2 className="mb-3 flex items-center gap-2 font-display text-xl tracking-tight">
          <Flame aria-hidden="true" className="size-4 text-primary" />
          Fire near this farm
        </h2>
        {nearby.resource.kind === "loading" && <ListSkeleton rows={2} />}
        {nearby.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {nearby.resource.message}
          </p>
        )}
        {nearby.resource.kind === "ready" && nearby.resource.data.items.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No heat spots near this farm in the data fetched so far. Open a field and press
            &ldquo;Get fire data&rdquo; to fetch it from NASA.
          </p>
        )}
        {nearby.resource.kind === "ready" && (
          <NearbyFireList items={nearby.resource.data.items as NearbyDetectionResponse[]} />
        )}
      </section>

      <section aria-label="Add a field" className="max-w-xl">
        <h2 className="mb-1 font-display text-xl tracking-tight">Add a field</h2>
        <p className="mb-3 text-sm text-muted-foreground">
          Give the plot a name and its size. For the boundary, press &ldquo;Fill a square around
          the farm&rdquo; to start with a simple square, then adjust the numbers if you need to.
        </p>
        <form onSubmit={handleCreateField} className="flex flex-col gap-4">
          <div className="flex flex-wrap gap-4">
            <div className="flex min-w-40 flex-1 flex-col gap-1.5">
              <Label htmlFor="field-name">Field name</Label>
              <Input
                id="field-name"
                required
                value={fieldName}
                onChange={(event) => setFieldName(event.target.value)}
                placeholder="East plot"
              />
            </div>
            <div className="flex w-36 flex-col gap-1.5">
              <Label htmlFor="field-area">Size (hectares)</Label>
              <Input
                id="field-area"
                required
                type="number"
                step="0.01"
                min="0.01"
                value={area}
                onChange={(event) => setArea(event.target.value)}
              />
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Label htmlFor="field-boundary">Boundary (map outline)</Label>
              {farmLocation && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    setBoundary(
                      squarePolygonAround(farmLocation.latitude, farmLocation.longitude),
                    )
                  }
                >
                  Fill a square around the farm
                </Button>
              )}
            </div>
            <Textarea
              id="field-boundary"
              required
              rows={8}
              className="font-mono text-xs"
              value={boundary}
              onChange={(event) => setBoundary(event.target.value)}
              placeholder={EXAMPLE_POLYGON}
            />
            <p className="text-xs text-muted-foreground">
              The outline is written as map coordinates (longitude, latitude). The button above
              fills it in for you.
            </p>
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy} className="w-fit">
            {busy ? "Adding…" : "Add field"}
          </Button>
        </form>
      </section>
    </div>
  );
}
