/**
 * The seasonal ferries a route takes (reported 2027-01-02: Burlington to South Hero sailed the summer's bike ferry in
 * January with nothing said): one short line each with the route's warnings. Out of its season a ferry is ridden only
 * where there is no other way (core/ferries.py).
 */
import type { RouteResponse } from "./api.ts";
import { t } from "./i18n.ts";

/** `off`: it may not be running on the day of the ride. */
export function seasonalFerryLines(route: Pick<RouteResponse, "ferries"> | null): { text: string; off: boolean }[] {
  return (route?.ferries?.seasonal ?? []).map(({ name, running }) => {
    const off = running === false;
    const named = { name: name ?? t("Ferry") };
    return { off, text: off ? t("{name} may not be running that day. Check before you go.", named) : t("{name} is seasonal. Check its dates.", named) };
  });
}
