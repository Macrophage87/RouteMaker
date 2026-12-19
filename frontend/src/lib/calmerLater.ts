/**
 * The server's later look for a calmer route (core/calmer_later.py; the owner, 2026-12-19: "Keep looking after showing
 * route"): a plan whose calmer-route search ran out of time names the look in `calm_search.later`, and while its route
 * shows and no ride has started the page asks every CALMER_POLL_MS what it found, for as long as the server keeps it.
 */
import { useEffect, useState } from "react";
import { requestCalmerLater, type CalmerLater, type RouteResponse } from "./api.ts";

/** How often the page asks (seconds apart, so inside the API's 60 a minute). */
export const CALMER_POLL_MS = 5_000;
/** The server keeps a look two minutes from the plan's arrival; asking stops after that. */
export const CALMER_LIFE_MS = 120_000;

/**
 * The calmer route the later look found for `answer`, or null: asked while `active` (the route sheet shows, no ride),
 * until it is found, found to be none, or the two minutes are up.
 */
export function useCalmerLater(
  answer: RouteResponse | null,
  active: boolean,
  ask: (token: string) => Promise<CalmerLater> = requestCalmerLater,
): RouteResponse | null {
  const [found, setFound] = useState<{ answer: RouteResponse; route: RouteResponse } | null>(null);
  const token = answer?.calm_search?.later ?? null;
  useEffect(() => {
    if (!answer || !token || !active) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ends = Date.now() + CALMER_LIFE_MS;
    const next = () => {
      if (Date.now() + CALMER_POLL_MS < ends) timer = setTimeout(check, CALMER_POLL_MS);
    };
    const check = async () => {
      const said = await ask(token);
      if (stopped) return;
      if (said.state === "found") setFound({ answer, route: said.route });
      else if (said.state === "looking") next();
    };
    next();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [answer, token, active, ask]);
  return found && found.answer === answer ? found.route : null;
}
