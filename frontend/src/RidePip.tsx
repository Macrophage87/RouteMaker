/**
 * The ride in a corner window (picture-in-picture) in the Android app, as a navigation app does: with a ride going,
 * leaving the app (Home, or the home gesture) shrinks it to a small window in a corner (mobile/android/.../RidePip.java).
 * The window is too small for the ride's screen, so the page shows only the next turn there: its arrow, the distance and
 * the turn, and the street, in the lock screen's turn card's words (lib/turnCard.ts), so the two always agree; on a
 * train or bus, the next departure or the stop to get off (lib/transitCard.ts). No map
 * and no buttons: nothing in the window can be tapped but the window itself, which brings the app back.
 *
 * No new control: Android's own per-app "Picture-in-picture" setting turns it off. A browser, an iPhone and an app
 * built before the window hear nothing and show the ride as before.
 */
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ARROW_STROKE, EDGE_STROKE, arrowShape, type ArrowShape, type CueArrow } from "./lib/cueArrow.ts";
import { PIP_CLASS } from "./lib/followCamera.ts";
import { RIDE_CUE_PLUGIN, shell, type Shell } from "./lib/nativeShell.ts";
import type { CardArrow, TurnCard } from "./lib/turnCard.ts";
import "./ridePip.css";

/** The page's class while the window is up: ridePip.css hides the whole page but the window's view. */
export { PIP_CLASS };

/**
 * The window starting and ending: RIDE_CUE_PLUGIN's "pip" event, `{ on }`, through Capacitor's own addListener for a
 * native plugin's events. Answers the way to stop listening. Nothing in a browser, nor in an app built before the cue
 * plugin (or on a bridge that cannot say which plugins it has); an app with the plugin but no window never sends it.
 * Here, not in lib/nativeShell.ts, so it loads with Ride mode and not with the first page.
 */
export function onCornerWindow(listen: (on: boolean) => void, found: Shell | null = shell): () => void {
  const bridge = found?.bridge;
  let id: string;
  try {
    if (!bridge || bridge.isPluginAvailable?.(RIDE_CUE_PLUGIN) !== true) return () => undefined;
    id = bridge.nativeCallback(RIDE_CUE_PLUGIN, "addListener", { eventName: "pip" }, (data) => {
      const on = (data as { on?: unknown } | null | undefined)?.on;
      if (typeof on === "boolean") listen(on);
    });
  } catch {
    return () => undefined;
  }
  return () => void bridge.nativePromise(RIDE_CUE_PLUGIN, "removeListener", { eventName: "pip", callbackId: id }).catch(() => undefined);
}

/**
 * Whether the page is out of the rider's sight for a screen reader: hidden (locked, another app in front), or shrunk to
 * the corner window, where the ride's live regions are hidden with the rest of the page and TalkBack reads nothing. The
 * app's voice says the cue then for "My screen reader" (lib/nativeShell.ts speaksAloud), as with the phone locked.
 */
export function pageOutOfSight(doc: Document = document): boolean {
  return doc.visibilityState === "hidden" || doc.documentElement.classList.contains(PIP_CLASS);
}

/** Whether the app is in its corner window now; marks the page with PIP_CLASS while it is. */
export function useCornerWindow(found: Shell | null = shell): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => onCornerWindow(setOn, found), [found]);
  useEffect(() => {
    document.documentElement.classList.toggle(PIP_CLASS, on);
    return () => document.documentElement.classList.remove(PIP_CLASS);
  }, [on]);
  return on;
}

/**
 * A train or a bus front on, or a ferry from the side, for the card on transit (lib/transitCard.ts), in the cue images' 100 by 100 box and
 * strokes. Here, not in lib/cueArrow.ts, as no cue image has one and that module loads with the first page.
 */
const VEHICLES: Record<"train" | "bus" | "ferry", ArrowShape> = {
  // A tapered roof, the windscreen's foot, two lights, the rails.
  train: {
    strokes: [[[28, 10], [72, 10], [80, 22], [80, 70], [20, 70], [20, 22], [28, 10]]],
    thin: [[[20, 40], [80, 40]], [[34, 78], [22, 94]], [[66, 78], [78, 94]]],
    fills: [],
    discs: [{ x: 35, y: 56, r: 6 }, { x: 65, y: 56, r: 6 }],
  },
  // A box, the windscreen's foot, two lights, two wheels.
  bus: {
    strokes: [[[18, 12], [82, 12], [82, 76], [18, 76], [18, 12]]],
    thin: [[[18, 44], [82, 44]]],
    fills: [[[26, 76], [40, 76], [40, 92], [26, 92]], [[60, 76], [74, 76], [74, 92], [60, 92]]],
    discs: [{ x: 32, y: 62, r: 6 }, { x: 68, y: 62, r: 6 }],
  },
  // The hull, the cabin on it with two windows, a funnel.
  ferry: {
    strokes: [[[10, 60], [90, 60], [76, 86], [24, 86], [10, 60]], [[24, 60], [24, 32], [76, 32], [76, 60]]],
    thin: [],
    fills: [[[44, 10], [58, 10], [58, 30], [44, 30]]],
    discs: [{ x: 40, y: 46, r: 5 }, { x: 60, y: 46, r: 5 }],
  },
};

/** The card's arrow as the cue sheet images draw it (lib/cueArrow.ts); a note (off route, a closure) a warning sign. */
function pictureOf(arrow: Exclude<CardArrow, keyof typeof VEHICLES>, note: boolean): CueArrow {
  if (arrow === "end") return { kind: "finish" };
  if (note) return { kind: "caution" };
  if (arrow === "stop") return { kind: "stop", number: null };
  if (arrow === "straight") return { kind: "turn", moves: [], across: false };
  return { kind: "turn", moves: [arrow], across: false };
}

function Picture({ arrow, note }: { arrow: CardArrow; note: boolean }) {
  const vehicle = arrow in VEHICLES;
  const picture = vehicle ? null : pictureOf(arrow as Exclude<CardArrow, keyof typeof VEHICLES>, note);
  const shape = picture ? arrowShape(picture) : VEHICLES[arrow as keyof typeof VEHICLES];
  const named = picture ? (picture.kind === "turn" ? (picture.moves[0] ?? "straight") : picture.kind) : arrow;
  const line = (points: readonly (readonly [number, number])[]) => points.map((p) => p.join(",")).join(" ");
  return (
    <svg className="ride-pip-arrow" viewBox="0 0 100 100" aria-hidden="true" focusable="false" data-arrow={named}>
      {shape.thin.map((points, i) => (
        <polyline key={`t${i}`} points={line(points)} fill="none" stroke="currentColor" strokeWidth={EDGE_STROKE} />
      ))}
      {shape.strokes.map((points, i) => (
        <polyline key={`s${i}`} points={line(points)} fill="none" stroke="currentColor" strokeWidth={ARROW_STROKE} strokeLinecap="round" strokeLinejoin="round" />
      ))}
      {shape.fills.map((points, i) => (
        <polygon key={`f${i}`} points={line(points)} fill="currentColor" />
      ))}
      {shape.discs.map((d, i) =>
        d.ring ? (
          <circle key={`d${i}`} cx={d.x} cy={d.y} r={d.r - d.ring / 2} fill="none" stroke="currentColor" strokeWidth={d.ring} />
        ) : (
          <circle key={`d${i}`} cx={d.x} cy={d.y} r={d.r} fill="currentColor" />
        ),
      )}
    </svg>
  );
}

/**
 * The window's view: the card's arrow large, its title ("450 ft · Left", or the note's sentence) and the street (the
 * card's first line; the turn after it does not fit). Over the whole page, which styles.css hides meanwhile.
 */
export function RidePip({ card }: { card: TurnCard | null }) {
  const street = card?.body.split("\n")[0] ?? "";
  return createPortal(
    <div className="ride-pip-view">
      {card ? (
        <>
          <Picture arrow={card.arrow} note={card.index < 0} />
          <p className="ride-pip-title" dir="auto">{card.title}</p>
          {street ? <p className="ride-pip-street" dir="auto">{street}</p> : null}
        </>
      ) : null}
    </div>,
    document.body,
  );
}
