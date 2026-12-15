# ADR-0008: Raster storage — COG + object storage abstraction

- **Status:** Accepted
- **Date:** 2026-12-15
- **Deciders:** AgriSignal engineering
- **Scope:** How satellite/meteorological rasters are stored, referenced and served.

## Context

AgriSignal will ingest global raster products (Sentinel-2, Landsat, MODIS/
VIIRS, SMAP, IMERG) at resolutions from 10 m to ~31 km. A single product can be
tens of gigabytes; a global multi-year archive is far beyond what PostgreSQL
should hold as blobs. We need:

1. Random-access reads of *windows* (an AOI) without downloading whole scenes.
2. Byte-range reads so range requests over HTTP work.
3. Checksum-verifiable, immutable objects (re-processing must not corrupt the
   source of truth).
4. Storage that works on a developer laptop, in CI, and in production — with
   **no paid service required** to run the platform or its tests.
5. Metadata (footprint, provenance, checksum, source identifier) queryable in
   SQL alongside the rest of the platform.

## Decision

1. **Raster format: Cloud-Optimized GeoTIFF (COG).**
   COG is the de-facto standard: byte-range-friendly, GDAL/Rasterio-readable,
   supports internal overviews, and is natively usable by `rioxarray`/`xarray`,
   `rasterio`, GeoServer and most web map stacks. Provider-specific formats
   (NetCDF/HDF for ERA5, SAF for Sentinel-3, JPEG2000) are converted to COG at
   ingest; the original file is retained by the provider, not duplicated by us
   unless licensing demands it.

2. **Object storage is the production storage abstraction.**
   Rasters live in an object store addressed by a stable key
   (`raster://<bucket>/<dataset>/<product-id>.tif`). Access goes through a
   small internal interface, so the implementation can change without touching
   ingestion or science code.

3. **Local filesystem for development and testing.**
   The same interface is implemented over a local directory
   (`AGRISIGNAL_RASTER_STORAGE_DIR`, default `./var/raster`). Tests never
   require a network service. This is the *same abstraction*, not a special
   case — there is no code path that assumes S3.

4. **PostgreSQL/PostGIS stores metadata only** — never raster payloads:
   - object URI/key, checksum (SHA-256), byte size, format, COG validity flags
   - spatial footprint (geometry, EPSG:4326) with a GiST index
   - provenance: provider, dataset, collection/version, acquisition time,
     processing level, licence reference
   - spatial resolution (nominal and, where known, per-axis), variable set with
     units, quality/QC summary
   - links to the observation rows that reference it

5. **No paid object-storage provider is required.**
   The production implementation may use any S3-compatible or native object
   store (MinIO, Ceph RGW, Cloudflare R2, AWS S3, Google Cloud Storage, Azure
   Blob). The platform must remain fully functional on the local filesystem
   backend for development, CI and small deployments. Paid providers are an
   operational choice, never a hard dependency.

## Consequences

- **Pros:** global-scale archives stay out of the database; range requests and
  windowed reads work; local development needs no cloud account; the metadata
  schema stays small and relational; checksums make ingestion idempotent and
  verifiable.
- **Cons:** two storage systems must be kept consistent (an object may exist
  without metadata if a write is interrupted). Mitigated by writing the object
  first, then the metadata row, then verifying the checksum on read paths; an
  orphan object is harmless, a metadata row pointing at a missing object is
  detectable by a periodic reconciliation job (M2 backlog).
- COG conversion costs CPU and disk at ingest (band math, overviews). This is
  a deliberate, bounded cost — it buys the read performance above.
- Cloud deployments need a lifecycle policy for superseded products.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| Rasters in PostGIS (`raster` type) | Poor object-store semantics; awkward for large multi-band time series; locks metadata and payload into one backup path. PostGIS remains the right tool for vector geometry and *derived* statistics. |
| Store raw provider formats only | Not range/overview friendly; pushes conversion cost to every consumer. |
| Cloud-Optimized GeoTIFF in a git/LFS repo | Unbounded growth, poor concurrent access, no range semantics. |
| Require S3 (or a paid cloud) | Violates "no mandatory paid service"; makes CI and local development slow and fragile. |
| Zarr / Cloud-optimized array formats | Excellent for analysis, weaker ecosystem support for single-scene windowed reads and GDAL-compatible serving; revisit for derived multi-year analysis products. |

## Not decided yet (deferred to M2+)

- Exact object-store client library and credential handling (the abstraction
  boundary is fixed; the implementation is not).
- Whether to keep uncompressed COG alongside compressed variants.
- Tiering/hot-cold policy for long-tail archives.

## Verification

- The storage interface has exactly two implementations (local filesystem and
  object store) and no provider-specific type leaks into ingestion or science
  code.
- Unit tests run entirely against the local filesystem backend; no test
  requires network access or credentials.
- Every raster row carries a SHA-256 checksum that is verified on ingest and
  on re-read in integration tests.
