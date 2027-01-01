/**
 * The ride types' pictures in Go (the owner's pick of 2026-12-23, the "Combined" mockup): one drawn bike in each type's
 * colors, or an emoji for a walk, a run and the ones no bike tells apart. Decoration: the name is always beside it, so
 * all of it is hidden from a screen reader. In a file of its own, loaded on first use (app/PopupSheets.tsx).
 */
import type { ReactNode } from "react";
import "./rideTypeArt.css";
import { onFoot, partsOf, runs, type RideId } from "./lib/presets.ts";

/** Tires, saddle and bars: dark on light, light on dark (rideTypeArt.css). */
const INK = "var(--ride-ink)";

const Wheel = ({ x, y = 30, r = 10 }: { x: number; y?: number; r?: number }) => <circle cx={x} cy={y} r={r} stroke={INK} strokeWidth="3.6" />;

function Drawing({ box, children }: { box: string; children: ReactNode }) {
  return (
    <svg viewBox={box} fill="none" strokeLinecap="round" strokeLinejoin="round" focusable="false">
      {children}
    </svg>
  );
}

/** The bike, in `color`; `under` and `over` are what the type adds behind and before it. */
function Bike({ color, box = "1 0 62 44", under, over }: { color: string; box?: string; under?: ReactNode; over?: ReactNode }) {
  return (
    <Drawing box={box}>
      {under}
      <Wheel x={15} />
      <Wheel x={49} />
      <path d="M15 30 25 15H43L31 30ZM31 30 23.5 11M42 9 49 30" stroke={color} strokeWidth="4" />
      <path d="M18.5 10H28M42 9H48" stroke={INK} strokeWidth="4" />
      {over}
    </Drawing>
  );
}

const BLUE = "var(--ride-blue)";

/** The mark of a motor: a bolt, its top's middle at `x`, `y`. */
const Bolt = ({ x = 58, y = 0 }: { x?: number; y?: number }) => (
  <path d="M58 0 47.5 14H55L51.5 25 64 9.5H56.5Z" transform={`translate(${x - 58} ${y})`} fill="#facc15" stroke="#7a5200" strokeWidth="1.6" />
);

/** A share bike at its dock. */
const ShareBike = ({ over }: { over?: ReactNode }) => (
  <Bike
    color="var(--ride-red)"
    box="1 0 78 44"
    over={
      <>
        <g stroke="var(--ride-post)">
          <path d="M61 41H77" strokeWidth="4" />
          <path d="M69 40V12" strokeWidth="6" />
          <rect x="62" y="3" width="14" height="14" rx="3" fill="#fbbf24" strokeWidth="2.5" />
        </g>
        {over}
      </>
    }
  />
);

/** A share bike taken from one dock to another (the owner, 2026-12-23: a van "doesn't really look like it should it's for
 * bikeshares"). */
const Rebalance = ({ over }: { over?: ReactNode }) => (
  <Bike
    color="var(--ride-red)"
    box="-19 -14 110 58"
    under={
      <g stroke="var(--ride-post)">
        <path d="M-13 41H-1M65 41H77" strokeWidth="4" />
        <path d="M-7 40V12M71 40V12" strokeWidth="6" />
        <g fill="#fbbf24" strokeWidth="2.5">
          <rect x="-14" y="3" width="14" height="14" rx="3" />
          <rect x="64" y="3" width="14" height="14" rx="3" />
        </g>
      </g>
    }
    over={
      <>
        <path d="M-7 -4C12 -13 46 -13 66 -5M58 -12 67 -4.5 56 0" stroke={INK} strokeWidth="4" />
        {over}
      </>
    }
  />
);

const DRAWN: Partial<Record<RideId, () => ReactNode>> = {
  default: () => <Bike color={BLUE} />,
  novice: () => (
    <Bike
      color="var(--ride-green)"
      box="1 0 84 44"
      under={
        <>
          <path d="M69 41V20" stroke="#8a5a2b" strokeWidth="5" />
          <g fill="#4cb866">
            <circle cx="69" cy="10" r="9.5" />
            <circle cx="62" cy="18" r="8" />
            <circle cx="76" cy="18" r="8" />
          </g>
        </>
      }
    />
  ),
  fast: () => <Bike color="var(--ride-orange)" box="-17 0 80 44" under={<path d="M-14 13H8M-9 22H1M-14 31H-2" stroke="#f59e0b" strokeWidth="4" />} />,
  ebike: () => <Bike color="var(--ride-teal)" box="1 0 65 44" over={<Bolt />} />,
  cargo: () => (
    <Drawing box="-1 0 78 44">
      <Wheel x={12} />
      <Wheel x={66} y={32} r={8} />
      <path d="M12 30 21 15H33L28 30ZM28 30 19.5 11M33 8 37 32H58L66 32" stroke="var(--ride-violet)" strokeWidth="4" />
      <path d="M14.5 10H24M29 8H35" stroke={INK} strokeWidth="4" />
      <path d="M39 13H62L59 28H41Z" fill="#d99a4e" stroke="#8a5a2b" strokeWidth="2.5" />
    </Drawing>
  ),
  bikeshare: () => <ShareBike />,
  "bikeshare:ebike": () => <ShareBike over={<Bolt x={12} />} />,
  rebalance: () => <Rebalance />,
  "rebalance:ebike": () => <Rebalance over={<Bolt />} />,
  "road-bike": () => <Bike color="var(--ride-pink)" over={<path d="M43 9H50c5 0 5 7 0 7" stroke={INK} strokeWidth="3.5" />} />,
  tandem: () => (
    <Drawing box="0 0 84 44">
      <Wheel x={14} />
      <Wheel x={70} />
      <path d="M14 30 23 15H64L52 30H14M29 30 22 11M29 30 44 15M52 30 45 11M63 9 70 30" stroke="var(--ride-teal)" strokeWidth="4" />
      <path d="M17 10H27M40 10H50M63 9H69" stroke={INK} strokeWidth="4" />
    </Drawing>
  ),
  gravel: () => (
    <Bike
      color="var(--ride-brown)"
      box="1 0 62 46"
      over={
        <g fill="#8b8378">
          <circle cx="5" cy="42" r="2.5" />
          <circle cx="15" cy="43" r="2" />
          <circle cx="25" cy="41.5" r="2.8" />
          <circle cx="35" cy="43" r="2" />
          <circle cx="45" cy="42.5" r="2.5" />
          <circle cx="57" cy="42" r="2.8" />
        </g>
      }
    />
  ),
};
// The transit types ride (or walk) as their own kind does; the row they are in says "With transit".
DRAWN["bike-transit"] = DRAWN.default;
DRAWN["bike-transit:ebike"] = DRAWN.ebike;
DRAWN["bikeshare-transit"] = DRAWN.bikeshare;
DRAWN["bikeshare-transit:ebike"] = DRAWN["bikeshare:ebike"];

const EMOJI: Partial<Record<RideId, readonly string[]>> = {
  walk: ["🚶"],
  "walk-transit": ["🚶"],
  run: ["🏃"],
  trailmaxxing: ["🌲", "🌲"],
  "mountain-goat": ["🐐"],
  "mountain-bike": ["🚵"],
  "group-ride": ["🚴", "🚴"],
  "mass-ride": ["🚴", "🚴", "🚴"],
};

/** A ride type's picture; `mine` is one of the rider's own on it, a bike with a star (a walk or a run stays itself). */
export function RideArt({ id, mine = false }: { id: RideId; mine?: boolean }) {
  const star = <path d="M53 1l3 6 6.5.9-4.7 4.6 1.1 6.5-5.9-3.1-5.9 3.1 1.1-6.5L43.5 7.9 50 7z" fill="#f5b301" stroke="var(--bg-soft)" strokeWidth="1.5" />;
  const drawn = DRAWN[id];
  return (
    <span className="ride-art" aria-hidden="true">
      {mine && !onFoot(partsOf(id).preset) && !runs(partsOf(id).preset) ? <Bike color={BLUE} box="1 0 63 44" over={star} /> : drawn ? drawn() : EMOJI[id]?.map((e, i) => <i key={i}>{e}</i>)}
    </span>
  );
}
