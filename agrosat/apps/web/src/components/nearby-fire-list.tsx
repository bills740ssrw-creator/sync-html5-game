/**
 * Heat spots near a field, worded the way a person would say them:
 * "Inside your field", "1.2 km from your field", "Medium confidence".
 */
import Link from "next/link";

import type { NearbyDetectionResponse } from "@agrosat/api-client";

import { confidenceClasses } from "@/lib/format";
import {
  confidenceWord,
  describeSatellite,
  describeSpotPosition,
  formatDateTimePlain,
  relativeDayLabel,
} from "@/lib/plain-language";

export function NearbyFireList({ items }: { items: NearbyDetectionResponse[] }) {
  return (
    <>
      {items.map((item, index) => (
        <Link
          key={item.detection.id}
          href={`/fires/${item.detection.id}`}
          className="animate-fade-up flex flex-col gap-1 border-b border-border py-3 transition-colors hover:text-primary"
          style={{ animationDelay: `${index * 50}ms` }}
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-sm font-medium">{describeSpotPosition(item.distance_m)}</p>
            <span
              className={`rounded-full px-2 py-0.5 text-xs ${confidenceClasses(item.detection.confidence)}`}
            >
              {confidenceWord(item.detection.confidence)} confidence
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            Seen {formatDateTimePlain(item.detection.acquired_at)} (
            {relativeDayLabel(item.detection.acquired_at)}) ·{" "}
            {describeSatellite(item.detection.satellite)} satellite
          </p>
        </Link>
      ))}
    </>
  );
}
