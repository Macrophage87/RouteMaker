/**
 * The server's later look for a calmer route (core/calmer_later.py; the owner, 2026-12-19: "Keep looking after showing
 * route"): a plan whose calmer-route search ran out of time names the look in `calm_search.later`, and while its route
 * shows and no ride has started the page asks every CALMER_POLL_MS what it found, for as long as the server keeps it.
 */
import { useEffect, useState } from "react";
import { requestCalmerLater, stopCalmerLater, type CalmerLater, type RouteResponse } from "./api.ts";

/** How often the page asks (seconds apart, so inside the API's 60 a minute). */
export const CALMER_POLL_MS = 5_000;

/**
 * The calmer route the later look found for `answer`, or null: asked while `active` (the route sheet shows, no ride),
 * until it is found or the server answers none (as it does once its two minutes are up). A look still running when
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
