/**
 * The words of Plan's ride card on a phone (app/RideCard.tsx): with a route drawn, the points, how the ride ends, the
 * ride type and its settings fold into one card under the route's numbers (the owner, 2026-12-24).
 */
import type { TransitPlan } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { isRoundTrip, type LoopWay } from "./loop.ts";
import { namePoints } from "./pointKinds.ts";
import { legWords } from "./transit.ts";
import { linesMark } from "./transitMarks.ts";

/** The part of the card open in place: the points, or how the ride ends. */
export type CardPart = "points" | "ways";

export interface CardTitle {
  /** "Union Station loop", "Union Station to Silver Spring", "Union Station to Bethesda and back". */
  title: string;
  /** What is between: "via Bethesda Avenue", "6 stops, 2 via"; empty with nothing. */
  middle: string;
}

/** A name that starts small ("near Eastern Market", "a point on the map") does not go before "loop". */
const small = (name: string) => /^\p{Ll}/u.test(name);
const capital = (text: string) => text.slice(0, 1).toUpperCase() + text.slice(1);

/** The route's title on the card, from its points as they are now. `nameOf`: a point's place, or undefined. */
export function cardTitle(points: readonly LonLat[], nameOf: (point: LonLat) => string | undefined, isVia: (point: LonLat) => boolean, loopVias: boolean, way: LoopWay): CardTitle {
  if (points.length === 0) return { title: t("Add a start"), middle: "" };
  const place = (index: number) => nameOf(points[index]) ?? t("a point on the map");
  const roles = namePoints(points, isVia, loopVias).map((point) => point.role);
  const start = place(0);
  let stops = roles.flatMap((role, i) => (role === "stop" ? [i] : []));
  const vias = roles.filter((role) => role === "via").length;
  // Out and back names the stop it turns round at, the last one.
  const turn = way === "out-and-back" && loopVias ? stops.at(-1) : undefined;
  const end = turn ?? (loopVias || isRoundTrip(points) || roles.at(-1) !== "end" ? undefined : points.length - 1);
  if (turn !== undefined) stops = stops.slice(0, -1);
  const title =
    end !== undefined
      ? turn !== undefined
        ? t("{start} to {end} and back", { start, end: place(end) })
        : t("{start} to {end}", { start, end: place(end) })
      : way === "one-way"
        ? start
        : small(start)
          ? t("Loop from {place}", { place: start })
          : t("{place} loop", { place: start });
  const count = stops.length;
  const only = count === 1 && vias === 0 ? nameOf(points[stops[0]]) : undefined;
  const middle = only
    ? t("via {place}", { place: only })
    : [
        count === 0 ? "" : count === 1 ? t("1 stop") : t("{n} stops", { n: count }),
        vias === 0 ? "" : count > 0 ? t("{n} via", { n: vias }) : vias === 1 ? t("1 via point") : t("{n} via points", { n: vias }),
      ]
        .filter(Boolean)
        .join(", ");
  return { title: capital(title), middle };
}

/** Over the card, whose trip's steps are under it: the first train or bus and where it is boarded, "Red Line from Union Station"; null with none, or no stop named. */
export function boardLine(plan: Pick<TransitPlan, "steps">): string | null {
  const step = plan.steps.find((one) => one.lines.length > 0);
  const station = step?.stops?.[0]?.name;
  return step && station ? t("{line} from {station}", { line: linesMark(step.system, step.lines, step.mode, legWords()).spoken, station }) : null;
}
