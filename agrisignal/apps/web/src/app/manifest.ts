import type { MetadataRoute } from "next";

/**
 * PWA web app manifest (Milestone 1 foundation).
 *
 * Installability groundwork only: a service worker with an offline caching
 * strategy is deliberately deferred until the data surfaces it must cache
 * exist — a prematurely cached shell would show stale, misleading content.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "AgriSignal",
    short_name: "AgriSignal",
    description:
      "Global agricultural intelligence and early warning for farmers.",
    start_url: "/",
    display: "standalone",
    background_color: "#f6f7f1",
    theme_color: "#2e6b46",
    icons: [
      {
        src: "/icons/icon-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/maskable-icon-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "maskable",
      },
      {
        src: "/icons/maskable-icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
      {
        src: "/icons/icon.svg",
        sizes: "any",
        type: "image/svg+xml",
        purpose: "any",
      },
    ],
  };
}
