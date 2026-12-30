"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";

import type { FieldResponse, NearbyDetectionResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import {
  confidenceClasses,
  confidenceLabel,
  formatDistance,
  formatUtc,
  parsePolygon,
  squarePolygonAround,
} from "@/lib/format";
import { ListSkeleton } from "@/components/loading";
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

  const farmLocation =
    farm.resource.kind === "ready" ? farm.resource.data.location : null;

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
      setError(cause instanceof Error ? cause.message : "Creating the field failed.");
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

      <section aria-label="Fields" className="mb-10">
        <h2 className="mb-3 font-display text-xl tracking-tight">Fields</h2>
        {fields.resource.kind === "loading" && <ListSkeleton rows={2} />}
        {fields.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {fields.resource.message}
          </p>
        )}
        {fields.resource.kind === "ready" && fields.resource.data.items.length === 0 && (
          <p className="text-sm text-muted-foreground">
            No fields yet. A field needs a boundary drawn as a GeoJSON polygon.
          </p>
        )}
        {fields.resource.kind === "ready" &&
          fields.resource.data.items.map((field: FieldResponse, index) => (
            <Link
              key={field.id}
              href={`/fields/${field.id}`}
              className="animate-fade-up flex items-baseline justify-between border-b border-border py-3 transition-colors hover:text-primary"
              style={{ animationDelay: `${index * 50}ms` }}
            >
              <span className="font-medium">{field.name}</span>
              <span className="text-sm tabular-nums text-muted-foreground">
                {field.area} {field.area_unit} · {field.centroid.latitude.toFixed(4)},{" "}
                {field.centroid.longitude.toFixed(4)}
              </span>
            </Link>
          ))}
      </section>

      <section aria-label="Fire near this farm" className="mb-10">
        <h2 className="mb-3 font-display text-xl tracking-tight">Fire near this farm</h2>
        {nearby.resource.kind === "loading" && <ListSkeleton rows={2} />}
        {nearby.resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {nearby.resource.message}
          </p>
        )}
        {nearby.resource.kind === "ready" && nearby.resource.data.items.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Nothing stored within 25 km of the field centroids. Ingest fire data from a field
            page to populate this.
          </p>
        )}
        {nearby.resource.kind === "ready" &&
          nearby.resource.data.items.map((item: NearbyDetectionResponse, index) => (
            <div
              key={item.detection.id}
              className="animate-fade-up border-b border-border py-3"
              style={{ animationDelay: `${index * 50}ms` }}
            >
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-sm">
                  <span className="font-medium tabular-nums">
                    {formatDistance(item.distance_m)}
                  </span>
                  {item.inside_field ? " — inside a field boundary" : " from the field edge"}
                </p>
                <span
                  className={`rounded-full px-2 py-0.5 text-xs ${confidenceClasses(item.detection.confidence)}`}
                >
                  {confidenceLabel(item.detection.confidence)}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {item.detection.satellite} · seen {formatUtc(item.detection.acquired_at)}
              </p>
            </div>
          ))}
      </section>

      <section aria-label="Add a field" className="max-w-xl">
        <h2 className="mb-1 font-display text-xl tracking-tight">Draw a field</h2>
        <p className="mb-3 text-sm text-muted-foreground">
          Paste the boundary as GeoJSON (longitude first, WGS84). The starter polygon below is
          centred on the farm location once a field exists — otherwise edit the numbers.
        </p>
        <form onSubmit={handleCreateField} className="flex flex-col gap-4">
          <div className="flex gap-4">
            <div className="flex flex-1 flex-col gap-1.5">
              <Label htmlFor="field-name">Field name</Label>
              <Input
                id="field-name"
                required
                value={fieldName}
                onChange={(event) => setFieldName(event.target.value)}
                placeholder="East plot"
              />
            </div>
            <div className="flex w-28 flex-col gap-1.5">
              <Label htmlFor="field-area">Area (ha)</Label>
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
            <div className="flex items-center justify-between">
              <Label htmlFor="field-boundary">Boundary (GeoJSON)</Label>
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
                  Insert a square here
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
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy} className="w-fit">
            {busy ? "Recording…" : "Record field"}
          </Button>
        </form>
      </section>
    </div>
  );
}
