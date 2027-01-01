"use client";

import { useState } from "react";
import Link from "next/link";

import type { FarmResponse } from "@agrosat/api-client";

import { api } from "@/lib/api";
import { useApiResource } from "@/lib/use-api-resource";
import { ListSkeleton } from "@/components/loading";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function FarmsPage() {
  const { resource, reload } = useApiResource(() => api.listFarms({ limit: 50 }), []);
  const [name, setName] = useState("");
  const [country, setCountry] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.createFarm({
        name,
        country_code: country.trim().toUpperCase(),
      });
      setName("");
      setCountry("");
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Adding the farm failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="My farms"
        lede="A farm is the land you manage. Add a field inside it so NASA's weather and fire readings can be matched to your plot."
      />

      <section className="mb-10">
        {resource.kind === "loading" && <ListSkeleton rows={3} />}
        {resource.kind === "error" && (
          <p role="alert" className="text-sm text-destructive">
            {resource.message}
          </p>
        )}
        {resource.kind === "ready" && resource.data.items.length === 0 && (
          <p className="rounded-md border border-border bg-card px-4 py-4 text-sm text-muted-foreground">
            No farms yet. Add your first farm below.
          </p>
        )}
        {resource.kind === "ready" &&
          resource.data.items.map((farm: FarmResponse, index) => (
            <Link
              key={farm.id}
              href={`/farms/${farm.id}`}
              className="animate-fade-up group flex items-baseline justify-between border-b border-border py-3 transition-colors hover:text-primary"
              style={{ animationDelay: `${index * 50}ms` }}
            >
              <span className="font-medium">{farm.name}</span>
              <span className="text-sm text-muted-foreground">
                {farm.administrative_region ? `${farm.administrative_region}, ` : ""}
                {farm.country_code}
              </span>
            </Link>
          ))}
      </section>

      <section aria-label="Add a farm" className="max-w-md">
        <h2 className="mb-3 font-display text-xl tracking-tight">Add a farm</h2>
        <form onSubmit={handleCreate} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="farm-name">Farm name</Label>
            <Input
              id="farm-name"
              required
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="North holding"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="farm-country">Country (2 letters)</Label>
            <Input
              id="farm-country"
              required
              pattern="[A-Za-z]{2}"
              title="Two-letter country code, e.g. IN"
              value={country}
              onChange={(event) => setCountry(event.target.value)}
              placeholder="IN"
              className="w-24 uppercase"
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy} className="w-fit">
            {busy ? "Adding…" : "Add farm"}
          </Button>
        </form>
      </section>
    </div>
  );
}
