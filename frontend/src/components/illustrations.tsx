/**
 * Original FarmConnect illustrations (drawn for this app, no outside artwork).
 * Colours come from the --art-* tokens in styles.css, so they follow light and dark mode.
 * All pictures are decorative: aria-hidden, and the page text says the same thing.
 */
import type { ReactNode } from "react";

type ArtProps = { className?: string };

const svgProps = { "aria-hidden": true, focusable: false, xmlns: "http://www.w3.org/2000/svg" } as const;

/** Rolling Bay of Plenty hills with rows of kiwifruit vines on pergolas and a low sun. */
export function OrchardHills({ className }: ArtProps) {
  const posts = [40, 90, 140, 190, 240];
  return (
    <svg {...svgProps} className={className} viewBox="0 0 640 220" preserveAspectRatio="xMidYMax slice">
      <rect width="640" height="220" fill="var(--art-sky)" />
      <circle cx="520" cy="70" r="34" fill="var(--art-sun)" />
      <path d="M0 120 C 90 80 170 92 260 112 S 440 78 640 104 V220 H0Z" fill="var(--art-hill-far)" />
      <path d="M0 150 C 120 118 220 132 320 146 S 520 124 640 140 V220 H0Z" fill="var(--art-hill)" />
      {/* vine pergola: posts, wire and leafy canopy with fruit */}
      <g transform="translate(330 120)">
        {posts.map((x) => <rect key={x} x={x} y="24" width="4" height="40" fill="var(--art-trunk)" />)}
        <rect x="34" y="20" width="216" height="5" rx="2" fill="var(--art-trunk)" />
        {posts.slice(0, 4).map((x) => (
          <g key={x}>
            <ellipse cx={x + 25} cy="16" rx="34" ry="13" fill="var(--art-leaf)" />
            <ellipse cx={x + 12} cy="12" rx="16" ry="9" fill="var(--art-leaf-light)" />
            <circle cx={x + 14} cy="29" r="4" fill="var(--art-fruit)" />
            <circle cx={x + 26} cy="31" r="4" fill="var(--art-fruit)" />
            <circle cx={x + 38} cy="28" r="4" fill="var(--art-fruit)" />
          </g>
        ))}
      </g>
      <g transform="translate(36 132)">
        <rect x="18" y="20" width="4" height="34" fill="var(--art-trunk)" />
        <rect x="74" y="20" width="4" height="34" fill="var(--art-trunk)" />
        <rect x="14" y="17" width="70" height="4" rx="2" fill="var(--art-trunk)" />
        <ellipse cx="48" cy="12" rx="42" ry="13" fill="var(--art-leaf)" />
        <circle cx="36" cy="26" r="3.5" fill="var(--art-fruit)" />
        <circle cx="56" cy="27" r="3.5" fill="var(--art-fruit)" />
      </g>
      <path d="M0 196 C 160 176 300 188 420 200 S 560 196 640 186 V220 H0Z" fill="var(--art-ground)" />
    </svg>
  );
}

/** A small generic hatchback on a winding road. */
export function CarOnRoad({ className }: ArtProps) {
  return (
    <svg {...svgProps} className={className} viewBox="0 0 320 160">
      <rect width="320" height="160" fill="var(--art-sky)" />
      <path d="M0 96 C 70 70 150 84 220 92 S 300 80 320 86 V160 H0Z" fill="var(--art-hill-far)" />
      <path d="M-10 160 C 60 120 150 124 210 118 S 300 110 330 104 V160Z" fill="var(--art-road)" />
      <path d="M40 150 L70 141 M110 133 L140 128 M180 123 L210 120 M250 115 L280 111" stroke="var(--art-road-line)" strokeWidth="4" strokeLinecap="round" />
      <g transform="translate(118 72)">
        <path d="M6 44 L10 28 Q14 18 26 16 L50 14 Q62 13 70 22 L80 32 L94 34 Q102 36 102 44 L102 50 L6 50Z" fill="var(--art-car)" />
        <path d="M30 20 L50 18 Q58 18 63 24 L70 32 L28 32Z" fill="var(--art-window)" />
        <path d="M20 32 L24 22 Q26 20 28 20 L28 32Z" fill="var(--art-window)" />
        <rect x="92" y="38" width="8" height="4" rx="2" fill="var(--art-sun)" />
        <circle cx="28" cy="52" r="10" fill="var(--art-tyre)" />
        <circle cx="28" cy="52" r="4" fill="var(--art-window)" />
        <circle cx="80" cy="52" r="10" fill="var(--art-tyre)" />
        <circle cx="80" cy="52" r="4" fill="var(--art-window)" />
      </g>
    </svg>
  );
}

function Person({ x, shirt, pack }: { x: number; shirt: string; pack?: boolean }) {
  return (
    <g transform={`translate(${x} 0)`}>
      {pack && <rect x="-24" y="66" width="16" height="34" rx="6" fill="var(--art-pack)" />}
      <path d="M-18 150 L-14 104 Q-14 92 0 92 Q14 92 14 104 L18 150Z" fill={shirt} />
      <rect x="-12" y="150" width="9" height="34" rx="4" fill="var(--art-trousers)" />
      <rect x="3" y="150" width="9" height="34" rx="4" fill="var(--art-trousers)" />
      <circle cx="0" cy="72" r="16" fill="var(--art-skin)" />
      <path d="M-16 68 Q-14 52 0 52 Q16 52 16 68 Q8 60 -16 68Z" fill="var(--art-hair)" />
      {pack && <path d="M-14 96 L-20 70" stroke="var(--art-pack)" strokeWidth="4" strokeLinecap="round" />}
    </g>
  );
}

/** Three friendly student figures, two with backpacks, standing on a hill. */
export function Students({ className }: ArtProps) {
  return (
    <svg {...svgProps} className={className} viewBox="0 0 260 200">
      <ellipse cx="130" cy="188" rx="120" ry="14" fill="var(--art-hill)" />
      <Person x={70} shirt="var(--art-shirt-a)" pack />
      <Person x={130} shirt="var(--art-shirt-b)" />
      <Person x={190} shirt="var(--art-shirt-c)" pack />
    </svg>
  );
}

/** A week calendar with a clock, for availability and hours. */
export function CalendarClock({ className }: ArtProps) {
  return (
    <svg {...svgProps} className={className} viewBox="0 0 200 160">
      <rect x="20" y="24" width="130" height="116" rx="12" fill="var(--art-paper)" stroke="var(--art-line)" strokeWidth="3" />
      <rect x="20" y="24" width="130" height="28" rx="12" fill="var(--art-leaf)" />
      <rect x="20" y="40" width="130" height="12" fill="var(--art-leaf)" />
      {[0, 1, 2, 3].map((r) => [0, 1, 2, 3, 4].map((c) => (
        <rect key={`${r}-${c}`} x={32 + c * 22} y={62 + r * 18} width="14" height="10" rx="3"
          fill={(r === 1 && c > 0 && c < 4) || (r === 2 && c === 2) ? "var(--art-fruit)" : "var(--art-line)"} />
      )))}
      <circle cx="152" cy="112" r="34" fill="var(--art-paper)" stroke="var(--art-line)" strokeWidth="3" />
      <path d="M152 92 V112 L166 120" stroke="var(--art-ink)" strokeWidth="4" strokeLinecap="round" fill="none" />
    </svg>
  );
}

/** "Nothing here yet": an empty fruit crate with one kiwifruit beside it. */
export function EmptyCrate({ className }: ArtProps) {
  return (
    <svg {...svgProps} className={className} viewBox="0 0 200 130">
      <ellipse cx="100" cy="118" rx="80" ry="8" fill="var(--art-line)" />
      <path d="M40 54 L160 54 L150 114 L50 114Z" fill="var(--art-crate)" />
      <path d="M46 74 H154 M48 94 H152" stroke="var(--art-crate-line)" strokeWidth="4" />
      <path d="M40 54 L160 54" stroke="var(--art-crate-line)" strokeWidth="6" strokeLinecap="round" />
      <ellipse cx="170" cy="108" rx="12" ry="10" fill="var(--art-fruit)" />
      <ellipse cx="170" cy="108" rx="6" ry="5" fill="var(--art-leaf-light)" />
    </svg>
  );
}

/** A coloured band with a title, a short line and a picture on the right (picture hides on small phones). */
export function PageHero({ title, children, art, tone = "field" }: { title: string; children?: ReactNode; art: ReactNode; tone?: "field" | "sky" }) {
  return (
    <header className={`fc-hero fc-hero-${tone}`}>
      <div className="fc-hero-text">
        <h1>{title}</h1>
        {children}
      </div>
      <div className="fc-hero-art">{art}</div>
    </header>
  );
}

/** A friendly empty state with the crate picture. */
export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="fc-empty card">
      <EmptyCrate className="fc-empty-art" />
      <div>{children}</div>
    </div>
  );
}
