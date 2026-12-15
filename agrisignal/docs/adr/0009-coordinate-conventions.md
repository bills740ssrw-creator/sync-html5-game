# ADR-0009: Coordinate conventions and axis order

- **Status:** Accepted
- **Date:** 2026-12-15
- **Scope:** Every coordinate that crosses a boundary — API, database, files.

## Context

Axis-order mistakes are silent: swapping latitude and longitude usually still
produces *valid* coordinates, so the bug survives review and ships wrong
locations on a global map. AgriSignal is global, so a swap puts a farmer in
the wrong hemisphere rather than merely a few kilometres off.

Three orderings are in play:

| Context | Order | Authority |
| --- | --- | --- |
| Python / API payloads | named fields `latitude`, `longitude` | this ADR |
| GeoJSON (RFC 7946 §3.1) | `[longitude, latitude]` | RFC 7946 |
| PostGIS geometry / WKT | X = longitude, Y = latitude | PostGIS |
| EPSG / spatial reference | WGS84 / EPSG:4326 | EPSG |

PostGIS additionally follows the **EPSG axis-order convention** for some
operations (lat/lon for EPSG:4326 unless overridden), which can surprise
tools. We avoid the ambiguity by never relying on implicit axis order.

## Decision

1. **One spatial reference: WGS84 / EPSG:4326** for all stored geometry.
   No other SRID is used for persisted data. Reprojection, if ever needed, is
   an explicit, tested conversion at the boundary.

2. **API coordinates are always explicit and named**: objects carry
   `latitude` and `longitude` fields (degrees, WGS84). No bare `[x, y]`
   coordinate arrays are accepted in API payloads, and no API response returns
   a bare coordinate pair.

3. **Geometry storage and GeoJSON are longitude-first**:
   - GeoJSON positions are `[longitude, latitude]` (RFC 7946).
   - PostGIS/WKT points are `POINT (longitude latitude)`, written with an
     explicit `SRID=4326` prefix.

4. **Conversion happens only at explicit boundary functions**, implemented in
   `packages/shared_types/geo.py`:
   - `to_geojson_position(point) -> (lon, lat)` and
     `from_geojson_position(position) -> GeoPoint`
   - `to_postgis_ewkt(point) -> "SRID=4326;POINT (lon lat)"` and
     `from_postgis_ewkt(ewkt) -> GeoPoint` (rejects non-4326 SRIDs)
   Business code never hand-builds WKT or GeoJSON coordinate strings.

5. **Latitude/longitude bounds are validated** at construction
   (`latitude ∈ [-90, 90]`, `longitude ∈ [-180, 180]`).

6. **Order mistakes are caught by tests**, not by review alone.

## Consequences

- **Pros:** one unambiguous rule per context; a swap fails loudly at the
  conversion boundary; the domain model stays self-documenting (`latitude`,
  not `x`); WGS84 storage keeps global datasets directly comparable.
- **Cons:** slightly more code at boundaries than using a bare tuple; EPSG
  axis-order behaviour in third-party tools still requires care (we always
  pass explicit `SRID=4326` and explicit coordinate order).
- Geometry-heavy performance work (e.g. server-side spatial joins) must still
  use a GiST index — accepted.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| Store projected CRS (e.g. Web Mercator) | Distorts area/geometry globally; complicates comparisons with source datasets; Mercator is invalid near the poles, where AgriSignal must work. |
| Store lat/lon as PostGIS geometry (EPSG axis order) | Fights the ecosystem default and GeoJSON; increases the chance of silent swaps. |
| Use integer microdegrees or encoded strings | Loses precision/readability and complicates provider comparisons. |
| Rely on GeoJSON only | PostGIS geometry is better indexed and typed; both are needed. |

## Verification

- `packages/shared_types/tests/test_coordinates.py` pins each ordering with
  deliberately asymmetric coordinates (London: lat ≈ 51.5, lon ≈ −0.13) so a
  swap changes the value while remaining numerically valid.
- Round-trip tests assert `point → wire/DB form → point` is lossless.
- The parser rejects SRIDs other than 4326 and non-POINT geometries.
- Any future GeoJSON/PostGIS helper must add a pinning test in the same style.

## Enforcement

New code touching coordinates must use `shared_types.GeoPoint` and the
conversion helpers. Importing `shapely`/building WKT strings by hand outside
those helpers is a review rejection (AGENTS.md).
