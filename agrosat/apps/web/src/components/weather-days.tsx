/**
 * Daily weather, decoded: one readable line per day instead of one raw row
 * per variable. Values are shown exactly as stored; only the grouping and
 * wording change.
 */
import type { ObservationResponse } from "@agrosat/api-client";

import {
  formatDayNumber,
  relativeDayLabel,
  weatherDaySummary,
  weatherDays,
} from "@/lib/plain-language";

export function WeatherDays({ observations }: { observations: ObservationResponse[] }) {
  const days = weatherDays(observations);
  if (days.length === 0) return null;

  return (
    <ul className="divide-y divide-border/60">
      {days.map((day, index) => (
        <li
          key={day.date}
          className="animate-fade-up flex flex-col gap-1 py-3 sm:flex-row sm:items-baseline sm:gap-6"
          style={{ animationDelay: `${index * 40}ms` }}
        >
          <span className="flex shrink-0 items-baseline gap-2 sm:w-52">
            <span className="text-sm font-medium">{formatDayNumber(day.date)}</span>
            <span className="text-xs text-muted-foreground">
              {relativeDayLabel(`${day.date}T00:00:00Z`)}
            </span>
          </span>
          {day.recorded === 0 ? (
            <span className="text-sm text-muted-foreground">
              NASA has not published this day yet.
            </span>
          ) : (
            <span className="text-sm text-muted-foreground">{weatherDaySummary(day)}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
