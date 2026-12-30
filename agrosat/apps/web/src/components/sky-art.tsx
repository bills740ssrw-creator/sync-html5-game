/**
 * Landing-page sky: hand-drawn terrain contours with two slow satellite
 * orbits. Purely decorative (aria-hidden), transform/opacity only, and
 * still under `prefers-reduced-motion` via the global rule.
 */
export function SkyArt({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 640 640"
      fill="none"
      aria-hidden="true"
      className={className}
      preserveAspectRatio="xMidYMid slice"
    >
      <defs>
        <radialGradient id="sky-glow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="currentColor" stopOpacity="0.14" />
          <stop offset="70%" stopColor="currentColor" stopOpacity="0.02" />
          <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
        </radialGradient>
      </defs>

      <circle cx="320" cy="320" r="290" fill="url(#sky-glow)" />

      {/* Topographic ridges */}
      <g
        className="draw-contour"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        opacity="0.55"
      >
        <path
          pathLength={1}
          style={{ animationDelay: "150ms" }}
          d="M-20 470 C 90 380 190 450 300 360 S 520 250 660 310"
        />
        <path
          pathLength={1}
          style={{ animationDelay: "300ms" }}
          d="M-20 510 C 100 420 200 490 310 400 S 530 290 660 350"
        />
        <path
          pathLength={1}
          style={{ animationDelay: "450ms" }}
          d="M-20 550 C 110 460 210 530 320 440 S 540 330 660 390"
        />
        <path
          pathLength={1}
          style={{ animationDelay: "600ms" }}
          d="M-20 590 C 120 500 220 570 330 480 S 550 370 660 430"
        />
      </g>

      {/* Outer orbit */}
      <g transform="translate(320 320)">
        <g className="animate-orbit" style={{ animationDuration: "26s" }}>
          <circle r="250" stroke="currentColor" strokeWidth="1" strokeDasharray="2 12" opacity="0.4" />
          <g transform="rotate(-38)">
            <circle cy="-250" r="5" fill="currentColor" />
            <circle cy="-250" r="11" stroke="currentColor" strokeWidth="1" opacity="0.35" />
          </g>
        </g>
      </g>

      {/* Inner counter-orbit */}
      <g transform="translate(320 320)">
        <g
          className="animate-orbit"
          style={{ animationDirection: "reverse", animationDuration: "34s" }}
        >
          <circle r="185" stroke="currentColor" strokeWidth="1" strokeDasharray="1 9" opacity="0.3" />
          <g transform="rotate(62)">
            <circle cy="-185" r="3.5" fill="currentColor" opacity="0.8" />
          </g>
        </g>
      </g>

      {/* Zenith crosshair */}
      <g stroke="currentColor" strokeWidth="1" opacity="0.28">
        <line x1="320" y1="40" x2="320" y2="66" />
        <line x1="320" y1="574" x2="320" y2="600" />
        <line x1="40" y1="320" x2="66" y2="320" />
        <line x1="574" y1="320" x2="600" y2="320" />
      </g>
    </svg>
  );
}
