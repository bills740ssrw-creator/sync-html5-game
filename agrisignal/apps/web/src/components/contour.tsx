/**
 * The one decorative mark of the interface: a strip of contour lines, the
 * way a survey map draws a slope. Used once per page — page head or empty
 * state — and never as a background wash.
 */
export function ContourLines({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 320 48"
      fill="none"
      aria-hidden="true"
      className={className}
      preserveAspectRatio="xMidYMid meet"
    >
      <path d="M0 40 C 40 40 52 16 88 16 S 136 44 168 40 208 12 244 14 296 34 320 30" />
      <path d="M0 30 C 44 30 60 8 96 10 S 140 36 172 32 212 6 248 8 298 26 320 22" />
      <path d="M0 20 C 48 20 68 2 104 6 S 144 28 178 24 216 2 252 4 300 18 320 14" />
    </svg>
  );
}
