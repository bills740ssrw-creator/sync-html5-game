"use client";

/**
 * Fire watch: every heat spot satellites have seen, filterable in plain
 * words. A heat spot is a reading of fire-like heat, not a confirmed fire.
 */
import { useState } from "react";
import Link from "next/link";

import type { FireDetectionResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { confidenceClasses, formatNumber } from "@/lib/format";
import {
  confidenceWord,
  fireProductLabel,
  FIRE_PRODUCT_OPTIONS,
  formatDateTimePlain,
  relativeDayLabel,
} from "@/lib/plain-language";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Confidence = "" | "nominal" | "high";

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
    if (product) next.product = product;
    if (minConfidence) next.min_confidence = minConfidence;
    const box = [west, south, east, north].map((value) => value.trim());
    if (box.some((value) => value !== "")) {
      if (box.some((value) => value === "")) {
        setFilterError("To search an area, fill in all four sides, or leave them all empty.");
        return;
      }
      const numbers = box.map(Number);
      const [w, s, e, n] = numbers;
      if (numbers.some((value) => Number.isNaN(value))) {
        setFilterError("The area sides must be numbers.");
        return;
      }
      if (w >= e || s >= n) {
        setFilterError("The left side must be smaller than the right, and bottom smaller than top.");
        return;
      }
      if (e - w > 10 || n - s > 10) {
        setFilterError("The area can be at most 10 degrees wide and 10 degrees tall.");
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
        lede="Heat spots that satellites have seen. A heat spot is a reading of fire-like heat, not a confirmed fire."
      />

      <form
        onSubmit={handleApply}
        className="mb-8 flex flex-col gap-4 border-b border-border pb-6"
      >
        <div className="flex flex-wrap items-end gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="product">Satellite</Label>
            <select
              id="product"
              value={product}
              onChange={(event) => setProduct(event.target.value)}
              className="h-9 rounded-md border border-input bg-card px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
            >
              <option value="">Any satellite</option>
              {FIRE_PRODUCT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="confidence">How sure</Label>
            <select
              id="confidence"
              value={minConfidence}
              onChange={(event) => setMinConfidence(event.target.value as Confidence)}
              className="h-9 rounded-md border border-input bg-card px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
            >
              <option value="">Any confidence</option>
              <option value="nominal">Medium or high</option>
              <option value="high">High only</option>
            </select>
          </div>
          <Button type="submit" variant="outline">
            Show heat spots
          </Button>
        </div>

        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground">
            Search a map area (optional)
          </summary>
          <fieldset className="mt-3 flex flex-wrap items-end gap-2">
            <legend className="sr-only">Map area (left, bottom, right, top)</legend>
            {(
              [
                ["Left", west, setWest],
                ["Bottom", south, setSouth],
                ["Right", east, setEast],
                ["Top", north, setNorth],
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
                  className="w-24"
                />
              </div>
            ))}
          </fieldset>
          <p className="mt-2 text-xs text-muted-foreground">
            The sides are map coordinates: left and right are east-west numbers, bottom and top
            are north-south numbers.
          </p>
        </details>
        {filterError && (
          <p role="alert" className="text-sm text-destructive">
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
        <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
          No heat spots match this search. That is not proof there was no fire; the data for this
          area or date may not have been fetched yet.
        </p>
      )}
      {page.resource.kind === "ready" &&
        page.resource.data.items.map((detection: FireDetectionResponse, index) => (
          <Link
            key={detection.id}
            href={`/fires/${detection.id}`}
            className="animate-fade-up flex flex-col gap-1 border-b border-border py-3 transition-colors hover:text-primary"
            style={{ animationDelay: `${index * 40}ms` }}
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
              {fireProductLabel(detection.product_code)} · location {detection.latitude.toFixed(4)},{" "}
              {detection.longitude.toFixed(4)}
            </p>
          </Link>
        ))}
      {page.resource.kind === "ready" && page.resource.data.total > page.resource.data.limit && (
        <p className="mt-4 text-xs text-muted-foreground">
          Showing {page.resource.data.items.length} of {page.resource.data.total} stored heat
          spots. Use the filters above to narrow the list.
        </p>
      )}
    </div>
  );
}
