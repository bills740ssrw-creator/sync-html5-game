-- AgriSignal database bootstrap (run once on first container initialisation).
-- The platform stores all geometries in WGS84 / EPSG:4326.
CREATE EXTENSION IF NOT EXISTS postgis;
