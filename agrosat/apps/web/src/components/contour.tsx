/**
 * The one decorative mark of the interface: a strip of contour lines, the
 * way a survey map draws a slope. Used once per page — page head or empty
 * state — and never as a background wash.
 *
 * With `animated`, the three ridges draw themselves in sequence. Paths use
 * `pathLength={1}` so the dash array is length-independent; CSS disables the
 * motion under `prefers-reduced-motion`.
 */
export function ContourLines({
  className,
  animated = false,
}: {
  className?: string;
  animated?: boolean;
}) {
  return (
    <svg
      viewBox="0 0 320 48"
      fill="none"
      aria-hidden="true"
      className={`${animated ? "draw-contour " : ""}${className ?? ""}`}
      preserveAspectRatio="xMidYMid meet"
    >
      <path
        pathLength={1}
        style={animated ? { animationDelay: "120ms" } : undefined}
        d="M0 40 C 40 40 52 16 88 16 S 136 44 168 40 208 12 244 14 296 34 320 30"
      />
      <path
        pathLength={1}
        style={animated ? { animationDelay: "260ms" } : undefined}
        d="M0 30 C 44 30 60 8 96 10 S 140 36 172 32 212 6 248 8 298 26 320 22"
      />
      <path
        pathLength={1}
        style={animated ? { animationDelay: "400ms" } : undefined}
        d="M0 20 C 48 20 68 2 104 6 S 144 28 178 24 216 2 252 4 300 18 320 14"
      />
    </svg>
  );
}
