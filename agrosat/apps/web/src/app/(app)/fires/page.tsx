"use client";

/**
 * Fire watch: the global catalogue of stored detections, filterable within
 * the API's bounded geographic queries. Rows read like log entries.
 */
import { useState } from "react";
import Link from "next/link";

import type { FireDetectionResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import {
  confidenceClasses,
  confidenceLabel,
  formatNumber,
  formatUtc,
} from "@/lib/format";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Confidence = "" | "low" | "nominal" | "high";

export default function FiresPage() {
  const [product, setProduct] = useState("");
  const [minConfidence, setMinConfidence] = useState<Confidence>("");
  const [west, setWest] = useState("");
  const [south, setSouth] = useState("");
  const [east, setEast] = useState("");
  const [north, setNorth] = useState("");
  const [submitted, setSubmitted] = useState<{
    product?: string;
    min_confidence?: "low" | "nominal" | "high";
    bbox?: [number, number, number, number];
  }>({});
  const [filterError, setFilterError] = useState<string | null>(null);

  const page = useApiResource(() => api.listFires({ limit: 50, ...submitted }), [submitted]);

  function handleApply(event: React.FormEvent) {
    event.preventDefault();
    setFilterError(null);
    const next: typeof submitted = {};
    if (product.trim()) next.product = product.trim();
    if (minConfidence) next.min_confidence = minConfidence;
    const box = [west, south, east, north].map((value) => value.trim());
    if (box.some((value) => value !== "")) {
      if (box.some((value) => value === "")) {
        setFilterError("A bounding box needs all four corners.");
        return;
      }
      const numbers = box.map(Number);
      const [w, s, e, n] = numbers;
      if (numbers.some((value) => Number.isNaN(value))) {
        setFilterError("Bounding box corners must be numbers.");
        return;
      }
      if (w >= e || s >= n) {
        setFilterError("The box needs west < east and south < north.");
        return;
      }
      if (e - w > 10 || n - s > 10) {
        setFilterError("The API accepts at most 10 degrees per axis.");
        return;
      }
      next.bbox = [w, s, e, n];
    }
    setSubmitted(next);
  }

  return (
    <div>
      <PageHeader
        title="Fire watch"
        lede="Every stored detection is one satellite pixel classified as fire — not a verified fire and not a perimeter."
      />

      <form
        onSubmit={handleApply}
        className="mb-8 flex flex-wrap items-end gap-3 border-b border-border pb-6"
      >
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="product">Product</Label>
          <Input
            id="product"
            value={product}
            onChange={(event) => setProduct(event.target.value)}
            placeholder="MODIS_SP"
            className="w-36"
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="confidence">Min. confidence</Label>
          <select
            id="confidence"
            value={minConfidence}
            onChange={(event) => setMinConfidence(event.target.value as Confidence)}
            className="h-9 rounded-md border border-input bg-card px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
          >
            <option value="">Any</option>
            <option value="low">Low+</option>
            <option value="nominal">Nominal+</option>
            <option value="high">High</option>
          </select>
        </div>
        <fieldset className="flex items-end gap-2">
          <legend className="sr-only">Bounding box (west, south, east, north)</legend>
          {(
            [
              ["West", west, setWest],
              ["South", south, setSouth],
              ["East", east, setEast],
              ["North", north, setNorth],
            ] as const
          ).map(([label, value, setter]) => (
            <div key={label} className="flex flex-col gap-1.5">
              <Label htmlFor={`bbox-${label.toLowerCase()}`}>{label}</Label>
              <Input
                id={`bbox-${label.toLowerCase()}`}
                type="number"
                step="any"
                value={value}
                onChange={(event) => setter(event.target.value)}
                className="w-20"
              />
            </div>
          ))}
        </fieldset>
        <Button type="submit" variant="outline">
          Apply
        </Button>
        {filterError && (
          <p role="alert" className="w-full text-sm text-destructive">
            {filterError}
          </p>
        )}
      </form>

      {page.resource.kind === "loading" && <ListSkeleton rows={6} />}
      {page.resource.kind === "error" && (
        <p role="alert" className="text-sm text-destructive">
          {page.resource.message}
        </p>
      )}
      {page.resource.kind === "ready" && page.resource.data.items.length === 0 && (
        <p className="text-sm text-muted-foreground">
          Nothing matches. Either the sky was quiet, or no ingestion has covered this window —
          an empty answer is not proof that no fire occurred.
        </p>
      )}
      {page.resource.kind === "ready" &&
        page.resource.data.items.map((detection: FireDetectionResponse, index) => (
          <Link
            key={detection.id}
            href={`/fires/${detection.id}`}
            className="animate-fade-up flex flex-wrap items-baseline justify-between gap-2 border-b border-border py-3 transition-colors hover:text-primary"
            style={{ animationDelay: `${index * 40}ms` }}
          >
            <span className="font-mono text-sm tabular-nums">
              {detection.latitude.toFixed(4)}, {detection.longitude.toFixed(4)}
            </span>
            <span className="flex items-baseline gap-3 text-xs text-muted-foreground">
              <span>
                {detection.satellite} · {detection.product_code}
              </span>
              <span>{formatUtc(detection.acquired_at)}</span>
              {detection.frp !== null && (
                <span className="tabular-nums">{formatNumber(detection.frp, 1)} MW</span>
              )}
              <span
                className={`rounded-full px-2 py-0.5 ${confidenceClasses(detection.confidence)}`}
              >
                {confidenceLabel(detection.confidence)}
              </span>
            </span>
          </Link>
        ))}
      {page.resource.kind === "ready" && page.resource.data.total > page.resource.data.limit && (
        <p className="mt-4 text-xs text-muted-foreground">
          Showing {page.resource.data.items.length} of {page.resource.data.total} stored
          detections. Narrow the filters to see more.
        </p>
      )}
    </div>
  );
}
