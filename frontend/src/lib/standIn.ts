/**
 * A saved, shared or kept route's own answer standing in for the planner (App's route scheduler): a route reopened
 * shows its line as saved, not planned again, until the plan changes (the 2026-12-02 review, PL-01).
 *
 * "The plan changes" is any change to what the request would carry, not only to its link: a via point made a stop, the
 * rider's weight or riding speed, a station or transit option chosen, a closure routed through, a barrier gone around,
 * Avoid stairs, Run's pace, a start time. So the stand-in is matched by the request itself. The request a reopened
 * route's plan makes is not known when it is opened (the rider's own weight and speed are added to it), so it is taken
 * from the first plan sent that is the opened plan by its link (`key`), and every later plan must make that very request.
 */
import { routeRequestBody } from "./api.ts";
import { keptPlanKey } from "./offlineRoutes.ts";
import { decodePlan } from "./planHash.ts";
import { VIA_MARKS } from "./pointKinds.ts";
import type { Dials } from "./dials.ts";
import type { LonLat } from "./geo.ts";
import type { PresetId } from "./presets.ts";

export interface StandIn<R> {
  /** The opened plan's link key (offlineRoutes.ts keptPlanKey, with its via points). */
  key: string;
  answer: R;
  /** Plan's Use kept route: answers its own plan once, then goes. */
  once?: boolean;
  /** The request the stand-in answers (`askedKey`): known at once for a kept route, else taken from the first plan. */
  asked?: string;
  /** The ice level it was planned at (null: none), where only a plan at that level is answered. */
  ice?: Dials["ice"] | null;
}

/**
 * What a plan asks the planner, as a key: the request's body without what is only how it is sent (Go's first route,
 * a long ride's yes, a followed file), Go's closures in force (switching between Go and Plan keeps the route), the ice level (a saved line is shown as saved), or the
 * answer's language (its line is the same in any).
 */
export function askedKey(points: readonly LonLat[], preset: PresetId, dials: Dials, vias: readonly number[], straight: readonly number[]): string {
  const { closuresNow: _now, ice: _ice, ...kept } = dials;
  const { lang: _lang, ...body } = JSON.parse(routeRequestBody(points, preset, { dials: kept, vias, straight })) as Record<string, unknown>;
  return JSON.stringify(body);
}

/**
 * Whether the stand-in answers this plan: its request once that is known; before then, the opened plan by its link,
 * unless a start time is set (the saved line was planned for another moment, and the link holds no start).
 * Answers the stand-in to keep (its request taken), or null where it does not answer.
 */
export function standingIn<R>(stand: StandIn<R> | null, linkKey: string, asked: string, startAt: string | undefined): StandIn<R> | null {
  if (!stand) return null;
  if (stand.asked !== undefined) return stand.asked === asked ? stand : null;
  if (startAt || stand.key !== linkKey) return null;
  return { ...stand, asked };
}

/**
 * A saved route's plan as it opens (App's openSaved): its link decoded, its drawn legs marked, and the key it stands in
 * under with its via points as the link names them. The decoded pairs are not the page's own (the page decodes the link
 * again and marks those), so a via point is never found on them by its mark (the 2026-12-02 review, PL-02): the key and
 * the quiet requests for today's directions and today's map use the link's own via points.
 */
export function savedOpening(hash: string) {
  const plan = decodePlan(hash);
  VIA_MARKS.markDrawn(plan.points, plan.drawn);
  // Its points asked for exactly where they are (`ex`), on these pairs, so the key and the quiet requests carry it.
  VIA_MARKS.markExact(plan.points, plan.exact);
  return {
    plan,
    key: keptPlanKey(plan.points, plan.preset, plan.dials, plan.vias),
    /** What the quiet requests carry: the plan's dials, drawn legs and via points, the route alone (no others). */
    asked: { dials: plan.dials, straight: plan.drawn, vias: plan.vias, routeOnly: true as const },
  };
}
