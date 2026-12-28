/**
 * The server's later look for a calmer route (core/calmer_later.py; the owner, 2026-12-19: "Keep looking after showing
 * route"): a plan whose calmer-route search ran out of time names the look in `calm_search.later`, and while its route
 * shows and no ride has started the page asks every CALMER_POLL_MS what it found, for as long as the server keeps it.
 */
import { useEffect, useRef, useState } from "react";
import { t } from "./i18n.ts";
import { requestCalmerLater, stopCalmerLater, type CalmerLater, type RouteResponse } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { LINK_HOME_NEAR_M } from "./geolocation.ts";
import { nearSeenFix } from "./seenFixes.ts";

/** What says a plan's points are not the rider's location (App.tsx): each must be shown to be a picked place. */
export interface PlacesProof {
  /** Picked this visit from a search result or on the map (pointKinds VIA_MARKS.isPicked). */
  isPicked: (point: LonLat) => boolean;
  /** The points that came from the location (App's `fromHere`). */
  located: readonly LonLat[];
  home: LonLat | null;
  /** The plan follows an opened file's line. */
  follows: boolean;
  /** Near a location fix seen this visit (lib/seenFixes.ts). */
  nearFix?: (point: LonLat) => boolean;
}

/**
 * Whether the server's later look may keep five minutes, not two (the owner, 2026-12-19: "Longer for typed places"):
 * only where every point was picked this visit from a search or the map and none is, or is near, the rider's
 * location or Home, and no file's line is followed. Anything unproven is the location's.
 */
export function typedPlaces(points: readonly LonLat[], proof: PlacesProof): boolean {
  const nearFix = proof.nearFix ?? nearSeenFix;
  const nearHome = (point: LonLat) => proof.home !== null && haversineM(point, proof.home) <= LINK_HOME_NEAR_M;
  return (
    points.length > 0 &&
    !proof.follows &&
    points.every((point) => proof.isPicked(point) && !proof.located.includes(point) && !nearFix(point) && !nearHome(point))
  );
}

/** How often the page asks (seconds apart, so inside the API's 60 a minute). */
export const CALMER_POLL_MS = 5_000;

/**
 * The calmer route the later look found for `answer`, or null: asked while `active` (the route sheet shows, no ride),
 * until it is found or the server answers none (once its two or five minutes are up). A look still running when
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
    // A hidden tab asks nothing (the server looks on without it); seen again, it asks at once if an ask was due.
    let due = false;
    const check = async () => {
      if (document.visibilityState === "hidden") {
        due = true;
        return;
      }
      due = false;
      const said = await ask(token);
      if (!live) return;
      if (said.state === "looking") return next();
      live = false;
      if (said.state === "found") setFound({ token, route: said.route });
    };
    const onSeen = () => {
      if (due && document.visibilityState !== "hidden") void check();
    };
    document.addEventListener("visibilitychange", onSeen);
    next();
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onSeen);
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
