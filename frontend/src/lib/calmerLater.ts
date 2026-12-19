/**
 * The server's later look for a calmer route (core/calmer_later.py; the owner, 2026-12-19: "Keep looking after showing
 * route"): a plan whose calmer-route search ran out of time names the look in `calm_search.later`, and while its route
 * shows and no ride has started the page asks every CALMER_POLL_MS what it found, for as long as the server keeps it.
 */
import { useEffect, useRef, useState } from "react";
import { t } from "./i18n.ts";
import { requestCalmerLater, stopCalmerLater, type CalmerLater, type RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";

/**
 * Whether every point of a plan is a typed or map-picked place, none the rider's location (`located`: the points that
 * came from it, App's `fromHere`), matched by the point or its coordinates. Only then may the server's look keep its
 * result up to five minutes (the owner, 2026-12-19: "Longer for typed places"); otherwise two.
 */
export function typedPlaces(points: readonly LonLat[], located: readonly LonLat[]): boolean {
  return points.every((point) => !located.some((at) => at === point || (at[0] === point[0] && at[1] === point[1])));
}

/** How often the page asks (seconds apart, so inside the API's 60 a minute). */
export const CALMER_POLL_MS = 5_000;

/**
 * The calmer route the later look found for `answer`, or null: asked while `active` (the route sheet shows, no ride),
 * until it is found or the server answers none (as it does once its two minutes, or five for typed places, are up): no time cap of its own. A look still running when
 * the answer changes or a ride starts is stopped (`stop`: the cancel of the plan it follows up).
 */
export function useCalmerLater(
  answer: RouteResponse | null,
  active: boolean,
  ask: (token: string) => Promise<CalmerLater> = requestCalmerLater,
  stop: (token: string) => void = stopCalmerLater,
): RouteResponse | null {
  const [found, setFound] = useState<{ token: string; route: RouteResponse } | null>(null);
  const token = answer?.calm_search?.later ?? null;
  useEffect(() => {
    if (!token || !active) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const next = () => {
      timer = setTimeout(check, CALMER_POLL_MS);
    };
    const check = async () => {
      const said = await ask(token);
      if (!live) return;
      if (said.state === "looking") return next();
      live = false;
      if (said.state === "found") setFound({ token, route: said.route });
    };
    next();
    return () => {
      clearTimeout(timer);
      if (live) stop(token);
      live = false;
    };
  }, [token, active, ask, stop]);
  return found && found.token === token ? found.route : null;
}

/**
 * The route region's sentence (App.tsx): while a route taken in place of the one said stands (the full plan's swap,
 * the later look's Use it), the held line, so the new route is not read out again; otherwise the settled sentence.
 */
export function routeRegionSaid(held: { route: RouteResponse; said: string } | null, answer: RouteResponse | null, settled: string): string {
  return held && answer === held.route ? held.said : settled;
}

/**
 * The calmer route found, offered (`offered`: the answer's own route is the one shown): "Calmer route found." is said
 * once for it through `say`, not again when the rider picks another option and comes back. Returns Use it's action,
 * which hands the route to `take` with the line the route region says in its place ("Calmer route shown."), or null
 * while there is nothing to offer.
 */
export function useCalmerOffer(
  found: RouteResponse | null,
  offered: boolean,
  say: (text: string) => void,
  take: (route: RouteResponse, said: string) => void,
): (() => void) | null {
  const saidFor = useRef<RouteResponse | null>(null);
  const shown = found && offered ? found : null;
  useEffect(() => {
    if (!shown || saidFor.current === shown) return;
    saidFor.current = shown;
    say(t("Calmer route found."));
  }, [shown, say]);
  return shown ? () => take(shown, t("Calmer route shown.")) : null;
}
