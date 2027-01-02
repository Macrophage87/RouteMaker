/**
 * Closures on the map (v0.7.0 plan, "Closures on the map"; Stephen 2026-10-15 20:29 UTC: "Have those closures on all
 * maps, and make it clickable, pointing to the source, and state how long the delay would be for. Allow people to
 * bypass the closure.").
 *
 * The route's answer carries the closures in force at the ride (`work_zones.closures`: the Maryland and Virginia
 * work zones, DDOT's permits, MPD's advisories and AlertDC's items) and the park-level "Check before you go" notices
 * (`work_zones.notices`, NPS). MapView.tsx draws them in Go and Plan, in every ride type, with no layer switch (but
 * DDOT's permits, v0.9.1: flagged only, behind Plan's DC permits switch, lib/permitLayer.ts): a red
 * closed stretch with a barrier marker, amber for a blocked bike lane, a park marker for an NPS alert, and a small
 * marker on the line for a closure the rider chose to route through. Each marker is a real button (Tab reaches it, a
 * screen reader names it), and opens a card: what is closed, the source named and linked, when it applies, and the
 * delay on this route ("Detour adds about 4 min", or "No effect on your route"), with "Route through anyway", or
 * "Undo" where the rider already did.
 *
 * "Route through anyway" is per plan (this start and end), never global: the ids go in the request only
 * (`closure_bypass`), in no link, and are forgotten when the start or the end changes.
 *
 * Pure, so it is tested without a map or a DOM.
 */
import type { LonLat } from "./geo.ts";
import { language, tEs } from "./i18n.ts";

/**
 * "possible" (v0.9.1): a DDOT permit, which allows closing the road some time in its window. Flagged only: dashed on
 * the map, never routed round, never a heading or a spoken cue (Stephen, 2026-10-19: "We should flag, but not
 * necessarily stop anyone").
 */
export type ClosureEffect = "on_route" | "routed_round" | "bypassed" | "may_still_apply" | "possible" | "none";

/** One closure as the route's answer gives it (core.workzones closure_row). */
export interface ClosureItem {
  id: string;
  source: string;
  source_name: string;
  url: string | null;
  /** "penalty" (v0.12.0): a work zone that can be ridden through; on the map with no route only (orange). */
  kind: "closed" | "unknown" | "lane" | "penalty";
  severity: "red" | "amber";
  /** Closed only because it is winter (v0.51.0): its own sign, and off the map until zoomed in (`drawnAtZoom`). */
  winter?: boolean;
  /** Open now, and when it closes: "today 9 pm", "tomorrow". Its own sign and color. Only in the view's closures. */
  soon?: string | null;
  title: string;
  /** "en": the agency's own title, left in English in a Spanish answer. */
  title_lang?: "en" | null;
  road: string | null;
  when_text: string;
  start: string | null;
  end: string | null;
  effect: ClosureEffect;
  delay_s: number | null;
  effect_text: string;
  can_bypass: boolean;
  bypassed: boolean;
  from_m: number | null;
  to_m: number | null;
  point: LonLat;
  line: LonLat[];
}

/** One "Check before you go" notice (core.workzones notice_row). */
export interface ClosureNotice {
  id: string;
  source: string;
  source_name: string;
  title: string;
  text: string;
  url: string | null;
  area: string;
  area_name: string | null;
  point: LonLat | null;
  category: string | null;
  when_text: string;
}

/** The part of a route's answer this reads. */
export interface WithClosures {
  work_zones?: { closures?: ClosureItem[] | null; notices?: ClosureNotice[] | null } | null;
}

/** The closures to draw; DDOT's permits ("possible") only where the DC permits layer is on (lib/permitLayer.ts). */
export function closuresOf(route: WithClosures | null | undefined, permits = false): ClosureItem[] {
  const items = route?.work_zones?.closures ?? [];
  return permits ? items : items.filter((item) => item.effect !== "possible");
}

// --- Closures with no route (v0.12.0) -------------------------------------------------------
//
// The owner, 2026-10-23 (Lake Frank): "When a closure happens, we should get one of those red construction symbols",
// "with a red path on the closed parts", "or orange for construction you can get around"; DC's permits off by
// default. GET /api/closures/map answers the closures in force now in the map's view (core.workzones.area_rows):
// asked after the map moves and every few minutes while the page is in front, so one past its end date leaves.

// From z12, past the opening view (OPENING_ZOOM, 11.2): the owner, 2026-11-07, of that view: "it very much looks
// messsy". A route's own closures are drawn at every zoom all the same (closuresOf).
export const AREA_MIN_ZOOM = 12;
export const AREA_POLL_MS = 5 * 60_000;
/**
 * Winter closures show from here only. Stephen, 2026-12-25: "The ones that close just because it's winter should be
 * marked, but might not need to be seen from a higher zoom". Our default (unmeasured), and a whole number: a layer's
 * zoom filter steps at whole zooms, so the line and its sign come together.
 */
export const WINTER_MIN_ZOOM = 14;
/** A winter closure the route does not meet waits for WINTER_MIN_ZOOM; one that changes the route shows at every zoom. */
const zoomedInOnly = (item: ClosureItem): boolean => !!item.winter && item.effect === "none";
export const drawnAtZoom = (item: ClosureItem, zoom: number): boolean => zoom >= WINTER_MIN_ZOOM || !zoomedInOnly(item);
/** The largest view the server answers (core.workzones.AREA_MAX_*), a hair under. */
export const AREA_MAX_LON = 0.399;
export const AREA_MAX_LAT = 0.299;

export interface View {
  west: number;
  south: number;
  east: number;
  north: number;
}

/**
 * In a ride the box asked for is at least this wide and tall (the v0.51.0 battery review): twice a ride's close view was
 * left about once a minute, and each ask wakes the phone's radio.
 */
export const RIDE_BOX_KM = 10;
/** The most closures the server answers with (core.workzones.AREA_MOST): an answer this long may leave some out. */
export const AREA_MOST = 60;

/**
 * What to ask for the map's view: the view padded to twice its size around its middle, cut to the server's largest,
 * so small moves (the ride's follow camera eases every fix) stay inside what was asked and ask nothing more
 * (`viewInside`). At least `km` each way. Null when zoomed out.
 */
export function areaClosuresAsk(view: View, zoom: number, permits = false, km = 0): { path: string; box: View } | null {
  if (zoom < AREA_MIN_ZOOM) return null;
  const cx = (view.west + view.east) / 2;
  const cy = (view.south + view.north) / 2;
  const halfLon = Math.min(Math.max((view.east - view.west) * 2, km / (111.3 * Math.cos((cy * Math.PI) / 180))), AREA_MAX_LON) / 2;
  const halfLat = Math.min(Math.max((view.north - view.south) * 2, km / 111.3), AREA_MAX_LAT) / 2;
  const r = (v: number) => Math.round(v * 1e4) / 1e4;
  const box = { west: r(cx - halfLon), south: r(cy - halfLat), east: r(cx + halfLon), north: r(cy + halfLat) };
  const bbox = [box.west, box.south, box.east, box.north].join(",");
  return { path: `/api/closures/map?bbox=${encodeURIComponent(bbox)}&soon=true${permits ? "&permits=true" : ""}${language() === "es" ? "&lang=es" : ""}`, box };
}

/** The request's path for the map's view (`areaClosuresAsk`); null when zoomed out. */
export function areaClosuresPath(view: View, zoom: number, permits = false): string | null {
  return areaClosuresAsk(view, zoom, permits)?.path ?? null;
}

/** Whether the view lies wholly inside what was asked. */
export function viewInside(view: View, box: View | null): boolean {
  return !!box && view.west >= box.west && view.east <= box.east && view.south >= box.south && view.north <= box.north;
}

/** Those of a wide answer in reach of the box: only they are drawn, as each is a marker the map moves at every frame. */
export function closuresNear(items: readonly ClosureItem[], box: View): ClosureItem[] {
  return items.filter((item) => {
    const lons = [item.point, ...item.line].map((p) => p[0]);
    const lats = [item.point, ...item.line].map((p) => p[1]);
    return Math.max(...lons) >= box.west && Math.min(...lons) <= box.east && Math.max(...lats) >= box.south && Math.min(...lats) <= box.north;
  });
}

/** What tells two answers apart for the map: the same ids, ends and wording draw the same, so the map is left alone. */
export function closuresKey(items: readonly ClosureItem[]): string {
  return items.map((i) => `${i.id}|${i.end ?? ""}|${i.when_text}|${i.severity}|${i.winter ? 1 : 0}|${i.soon ?? ""}`).join("\n");
}

/** The answer's closures, each checked; [] when it is not the answer's shape. */
export function parseAreaClosures(value: unknown): ClosureItem[] {
  const list = (value as { closures?: unknown } | null)?.closures;
  if (!Array.isArray(list)) return [];
  return list.filter(
    (c): c is ClosureItem =>
      !!c &&
      typeof c.id === "string" &&
      typeof c.title === "string" &&
      Array.isArray(c.point) &&
      Array.isArray(c.line) &&
      (c.severity === "red" || c.severity === "amber"),
  );
}

/** GET the view's closures; [] when it could not be asked (offline, refused); null when aborted. */
export async function loadAreaClosures(
  path: string,
  signal?: AbortSignal,
  fetcher: (url: string, init?: RequestInit) => Promise<{ ok: boolean; json(): Promise<unknown> }> = (u, init) => fetch(u, init),
): Promise<ClosureItem[] | null> {
  try {
    const response = await fetcher(path, { signal, credentials: "same-origin" });
    if (signal?.aborted || !response.ok) return null;
    return parseAreaClosures(await response.json());
  } catch {
    return null;
  }
}

/** The closures to draw: the route's (with its delays and choices), then the view's that the route does not carry. */
export function mergeClosures(route: readonly ClosureItem[], area: readonly ClosureItem[], permits = false): ClosureItem[] {
  const seen = new Set(route.map((item) => item.id));
  // One closure's nearer pieces may be the route's (a ride planned for its day): no second sign for the rest.
  const whole = (id: string) => PIECE.exec(id)?.[1] ?? id;
  const carried = new Set(route.map((item) => whole(item.id)));
  return [...route, ...area.filter((item) => !seen.has(item.id) && !(item.soon && carried.has(whole(item.id))) && (permits || item.effect !== "possible"))];
}

/**
 * The closures that get a marker. A reviewer's closure is one zone per road piece ("reviewer-<closure>-<piece>"), so
 * Lake Frank's trail closure was ten barriers in a row: with no route, one marker per closure, on its middle piece,
 * and every piece still drawn red. A route's pieces are not joined, since each has its own "Route through anyway".
 * A DDOT project advisory's closure (v0.12.4) is one zone per line too ("ddot_advisory-<closure>-<line>"), and so
 * is a Purple Line update's (v0.13.0, "purple_line-<closure>-<line>") and a Fairfax park alert's (v0.22.0, "fcpa-<closure>-<line>"), and planned work's (v0.17.0, a ProTrack+
 * project's or a WSSC water main's lines: "protrack-<id>-<line>", "wssc-<id>-<line>"), as is a closure from Maryland's
 * Road Closure Reporter (v0.17.0, "sha-<closure>-<n>") or Montgomery County's copy of it (v0.26.0, "moco-<closure>-<n>"),
 * and a trail's opening hours (v0.57.0, "trail_hours-<trail>-<n>").
 */
const PIECE = /^((?:reviewer-\d+)|(?:(?:ddot_advisory|purple_line|fcpa|park_alert|trail_hours|protrack|wssc|sha|moco)-[a-z0-9-]+))-(\d+)$/;

export function markerItems(items: readonly ClosureItem[]): ClosureItem[] {
  const groups = new Map<string, ClosureItem[]>();
  const out: ClosureItem[] = [];
  for (const item of items) {
    const piece = PIECE.exec(item.id);
    if (!piece || (item.effect !== "none" && item.effect !== "possible")) {
      out.push(item);
      continue;
    }
    const group = groups.get(piece[1]);
    if (group) group.push(item);
    else {
      groups.set(piece[1], [item]);
      out.push(item);
    }
  }
  return out.map((item) => {
    const piece = PIECE.exec(item.id);
    const group = piece && (item.effect === "none" || item.effect === "possible") ? groups.get(piece[1]) : undefined;
    if (!group || group.length < 2) return item;
    const order = (i: ClosureItem) => Number(i.id.slice(i.id.lastIndexOf("-") + 1));
    const sorted = [...group].sort((a, b) => order(a) - order(b));
    return sorted[Math.floor((sorted.length - 1) / 2)];
  });
}

/** The notices with a place on the map: the parks' (a District-wide notice has none). */
export function parkNoticesOf(route: WithClosures | null | undefined): ClosureNotice[] {
  return (route?.work_zones?.notices ?? []).filter((n) => n.point !== null);
}

/** Line colours: the route's own red and an amber that both hold 3:1 against the basemap's light and dark greys. */
export const CLOSED_RED = "#c62828";
export const LANE_AMBER = "#b26a00";
/** One that closes later today or tomorrow (Stephen, 2026-12-31): no color of a closure in force. */
export const SOON_VIOLET = "#6d28d9";
/** The winter closure's sign: no color of a closure in force or of a rider's snow report (lib/winterMarks.ts). */
export const WINTER_SLATE = "#334155";

/** The closed stretches' line layers (MapView.tsx), bottom first: the white casing, then the solid and dashed lines. */
export const CLOSURE_LINE_LAYERS = ["closure-casing", "closure-line", "closure-line-maybe"] as const;

/**
 * Put the closed stretches' lines directly under the street names. The owner, 2026-10-26, of a construction stretch
 * whose street name was hidden under its amber line: "Have the text go over the construction tag." The names
 * (`labelIds`: the base map's street names and the major trails' names) are drawn over the line on their white halo,
 * as they are over the stress colours; the line stays over the stress colours and the base map's roads, and its marker
 * (a button, over every layer) still opens the card. The lowest of the names present is the one they go under.
 *
 * `overLines`: lines the closures stay over though they sit above that name in the stack (the Mass Ride map's own
 * lines, over the trail names, which are hidden in that mode); each goes down under the closures, in its order.
 * False when there are no names yet or nothing moved.
 */
export function closuresUnderNames(
  map: { getLayersOrder(): string[]; moveLayer(id: string, beforeId?: string): void },
  labelIds: readonly string[],
  overLines: readonly string[] = [],
): boolean {
  const order = map.getLayersOrder();
  const lowest = order.find((id) => labelIds.includes(id));
  if (!lowest || !CLOSURE_LINE_LAYERS.every((id) => order.includes(id))) return false;
  const lifted = order.slice(order.indexOf(lowest)).filter((id) => overLines.includes(id));
  const at = order.indexOf(lowest);
  const inPlace = CLOSURE_LINE_LAYERS.every((id, i) => order[at - CLOSURE_LINE_LAYERS.length + i] === id);
  if (inPlace && lifted.length === 0) return false;
  // Bottom first, each under the name, so they keep their order; then the lines they stay over, under them.
  for (const id of CLOSURE_LINE_LAYERS) map.moveLayer(id, lowest);
  for (const id of lifted) map.moveLayer(id, CLOSURE_LINE_LAYERS[0]);
  return true;
}

/** The closed stretches as map data: a line each, coloured by severity, dashed where it "may still apply". */
export function closureFeatures(items: readonly ClosureItem[]) {
  return {
    type: "FeatureCollection" as const,
    features: items
      .filter((item) => item.line.length >= 2 && !item.bypassed)
      .map((item) => ({
        type: "Feature" as const,
        properties: { id: item.id, severity: item.soon ? "soon" : item.severity, maybe: item.soon || item.effect === "may_still_apply" || item.effect === "possible" ? 1 : 0, near: zoomedInOnly(item) ? 1 : 0 },
        geometry: { type: "LineString" as const, coordinates: item.line },
      })),
  };
}

const winterHeading = () => tEs("Closed for winter");
const closedHeading = () => tEs("Road closed");
const parkOf = (notice: ClosureNotice) => notice.area_name ?? tEs("park");

/** "Tomorrow 6:30 am", beside the sign (Stephen, 2026-12-31: "Put clearly on the map when that closure would start"). */
export const soonLabel = (item: ClosureItem): string => (item.soon ? item.soon[0].toUpperCase() + item.soon.slice(1) : "");
/** "Road closes tomorrow", "Bike lane blocked from later today" (the hour is in the next lines): the card's heading and the sign's name. */
const soonHeading = (item: ClosureItem): string => {
  const today = /^(today|hoy)\b/.test(item.soon ?? "");
  if (item.kind === "lane") return today ? tEs("Bike lane blocked from later today") : tEs("Bike lane blocked from tomorrow");
  return today ? tEs("Road closes later today") : tEs("Road closes tomorrow");
};
/** Its hours or days, unless they are only the day the heading says. */
const soonWhen = (item: ClosureItem): string => (item.when_text.endsWith(` ${item.soon}`) ? "" : item.when_text);

/** What the marker is called, to a screen reader: "Road closed: G St NW (permit PA261001). Detour adds about 4 min". */
export function closureMarkerName(item: ClosureItem): string {
  if (item.soon) return [`${soonHeading(item)}: ${closedName(item.title) || tEs("closure")}`, soonWhen(item), item.effect_text.replace(/\.$/, "")].filter(Boolean).join(". ");
  const lead = item.bypassed
    ? tEs("Routed through closure")
    : item.effect === "possible"
      ? item.kind === "lane" ? tEs("Bike lane may be blocked") : tEs("Possible closure")
      : item.kind === "lane"
        ? tEs("Bike lane blocked")
        : item.kind === "penalty"
          ? tEs("Construction")
          : item.winter ? winterHeading() : closedHeading();
  // "Closed" once (P11), as the card says it.
  const name = closedName(item.title);
  if (lead === closedHeading() || lead === winterHeading()) return `${name ? `${lead}: ${name}` : lead}. ${item.effect_text.replace(/^Closed to bikes: r/, "R").replace(/\.$/, "")}`;
  return `${lead}: ${item.title}. ${item.effect_text.replace(/\.$/, "")}`;
}

export function noticeMarkerName(notice: ClosureNotice): string {
  return tEs("Check before you go, {park}: {title}", { park: parkOf(notice), title: notice.title });
}

/** A closure's title without its "closed" ("cerrada" in Spanish), which its heading says (P11); "" for a title that is only that. */
export const closedName = (title: string): string => title.replace(/:\s*(closed|cerrada)$/i, "").replace(/^(closed|cerrada)$/i, "");

export const ROUTE_THROUGH_LABEL = tEs("Route through anyway");
export const UNDO_BYPASS_LABEL = tEs("Undo: route round it again");
export const CLOSURE_CARD_CLOSE = tEs("Close closure card");

/** The card's lines, in order, as text (MapView builds the DOM from it; a screen reader reads it in this order). */
export interface ClosureCard {
  heading: string;
  /** "" where the source says only "Closed", as the heading does: not drawn. */
  what: string;
  /** An agency's own words on a page in another language. */
  whatLang?: "en";
  effectLang?: "en";
  source: { name: string; url: string | null };
  /** "" where the heading says it ("Road closed through Aug 31"): not drawn. */
  when: string;
  effect: string;
  /** Not closed yet: the card's edge in its sign's color. */
  soon?: true;
  /** An agency's own text (never bold, cut or folded). */
  notice?: true;
  /** The card's button, or null where it has none (a blocked lane is not routed round, so there is nothing to bypass). */
  action: { label: string; bypass: boolean } | null;
}

export function closureCard(item: ClosureItem): ClosureCard {
  const whatLang = item.title_lang ? { whatLang: item.title_lang } : {};
  const source = { name: tEs("Source: {source}", { source: item.source_name }), url: item.url };
  if (item.soon)
    return { heading: soonHeading(item), what: closedName(item.title), ...whatLang, source, when: soonWhen(item), effect: item.effect_text, soon: true, action: null };
  const heading = item.bypassed
    ? tEs("Closure you route through")
    : item.effect === "possible"
      ? item.kind === "lane"
        ? tEs("Bike lane may be blocked (permit)")
        : item.source === "dc" ? tEs("Possible closure (permit)") : tEs("Possible closure (planned work)")
      : item.kind === "lane"
        ? tEs("Bike lane blocked")
        : item.kind === "penalty"
          ? tEs("Construction")
          : item.winter ? winterHeading() : closedHeading();
  let action: ClosureCard["action"] = null;
  if (item.bypassed) action = { label: UNDO_BYPASS_LABEL, bypass: false };
  else if (item.can_bypass && (item.effect === "routed_round" || item.effect === "may_still_apply" || item.effect === "on_route"))
    action = { label: ROUTE_THROUGH_LABEL, bypass: true };
  // "Closed" once (P11): a road closed says when in its heading ("Road closed through Aug 31, 2027"), its title
  // without its ": closed", and its effect without "Closed to bikes:" (an older answer's words).
  const closedFor = heading === closedHeading() || heading === winterHeading() ? (/^(?:Closed|Cerrada) (.+)/s.exec(item.when_text)?.[1] ?? null) : null;
  return {
    heading: closedFor ? `${heading} ${closedFor}` : heading,
    what: closedFor || !closedName(item.title) ? closedName(item.title) : item.title,
    ...whatLang,
    source,
    when: closedFor ? "" : item.when_text,
    effect: closedFor ? item.effect_text.replace(/^Closed to bikes: r/, "R") : item.effect_text,
    action,
  };
}

export function noticeCard(notice: ClosureNotice): ClosureCard {
  return {
    heading: tEs("Check before you go: {park}", { park: parkOf(notice) }),
    what: notice.title,
    ...(language() === "es" ? { whatLang: "en" as const, effectLang: "en" as const } : {}),
    source: { name: tEs("Source: {source}", { source: `${notice.source_name}${notice.category ? ` (${notice.category})` : ""}` }), url: notice.url },
    when: notice.when_text,
    effect: notice.text,
    notice: true,
    action: null,
  };
}

// --- Markers on one spot (P11) ---------------------------------------------------------------
//
// Six Rock Creek Park notices stood on the park's one point, and only the top one could be tapped. Markers on exactly
// one spot are one marker, with their count, that opens them as a list; closures on one spot likewise.

/** The items in groups by their exact spot (to a micro-degree), each group in the items' order, groups by first seen. */
export function atSameSpot<T>(items: readonly T[], spotOf: (item: T) => LonLat): T[][] {
  const groups = new Map<string, T[]>();
  for (const item of items) {
    const [lon, lat] = spotOf(item);
    const key = `${lon.toFixed(6)},${lat.toFixed(6)}`;
    const group = groups.get(key);
    if (group) group.push(item);
    else groups.set(key, [item]);
  }
  return [...groups.values()];
}

/**
 * How near on screen two closure signs join into one, in px: a sign's 28 with a little room, or with the accessibility
 * switch its 44 px tap area (Stephen, 2026-12-24, of three signs in a heap on Dupont Circle). Our default (unmeasured).
 */
export const CLOSURE_JOIN_PX = 32;
export const CLOSURE_JOIN_STRONG_PX = 44;
/** The signs are grouped again once the zoom has changed this much, so a small zoom moves none of them. */
export const CLOSURE_REGROUP_ZOOM = 0.25;

/** The worst first: closed, closed for winter, blocked in part, closing soon, a permit's perhaps, one routed through. */
const closureRank = (i: ClosureItem) => (i.bypassed ? 5 : i.effect === "possible" ? 4 : i.soon ? 3 : i.severity === "amber" ? 2 : i.winter ? 1 : 0);

/**
 * The closures one sign stands for at this zoom, each group's worst first: the sign stands on that one. Each group
 * is within `joinPx` of its sign, whatever way the map is moved or turned. One the rider routes through (Undo)
 * joins only those on its exact spot, so its sign is never lost under a red one.
 */
export function closureGroups(items: readonly ClosureItem[], zoom: number, joinPx = CLOSURE_JOIN_PX): ClosureItem[][] {
  const world = 512 * 2 ** zoom;
  const signs: { x: number; y: number; own: boolean; group: ClosureItem[] }[] = [];
  for (const group of atSameSpot([...items].sort((a, b) => closureRank(a) - closureRank(b)), (i) => i.point)) {
    // Web Mercator pixels, as MapLibre draws (512 px tiles).
    const [lon, lat] = group[0].point;
    const x = (lon / 360) * world;
    const y = (Math.asinh(Math.tan((lat * Math.PI) / 180)) / (2 * Math.PI)) * world;
    const alone = group.some((i) => i.bypassed);
    const near = alone ? undefined : signs.find((s) => !s.own && Math.hypot(s.x - x, s.y - y) < joinPx);
    if (near) near.group.push(...group);
    else signs.push({ x, y, own: alone, group: [...group] });
  }
  return signs.map((s) => s.group.sort((a, b) => closureRank(a) - closureRank(b)));
}

/** A list card: one heading, then each item's own card, in order (MapView draws them as a list). */
export interface ClosureListCard {
  heading: string;
  entries: ClosureCard[];
  /** Whether each entry shows its own heading: closures do (each says what it is); a park's notices share theirs. */
  entryHeadings: boolean;
}

/** "6 park notices", the marker's count said in words and the list's heading. */
export const parkNoticesText = (count: number): string => tEs("{count} park notices", { count });
export const closuresHereText = (count: number): string => tEs("{count} closures here", { count });

/** A park's notices on its one spot: the marker's name, every title in it. */
export function noticesMarkerName(group: readonly ClosureNotice[]): string {
  if (group.length === 1) return noticeMarkerName(group[0]);
  return `${parkNoticesText(group.length)}, ${parkOf(group[0])}: ${group.map((n) => n.title).join("; ")}`;
}

export function noticeListCard(group: readonly ClosureNotice[]): ClosureListCard {
  return { heading: `${parkNoticesText(group.length)}: ${parkOf(group[0])}`, entries: group.map(noticeCard), entryHeadings: false };
}

/** How many of a sign's closures its name says before "and 4 more": its card lists them all. */
const NAMED = 3;

/** Closures under one sign: the marker's name, the worst closures' in turn. */
export function closuresMarkerName(group: readonly ClosureItem[]): string {
  if (group.length === 1) return closureMarkerName(group[0]);
  return `${closuresHereText(group.length)}. ${group.slice(0, NAMED).map(closureMarkerName).join(". ")}${group.length > NAMED ? `. ${tEs("And {count} more", { count: group.length - NAMED })}` : ""}`;
}

export function closureListCard(group: readonly ClosureItem[]): ClosureListCard {
  return { heading: closuresHereText(group.length), entries: group.map(closureCard), entryHeadings: true };
}

/** The rider's bypassed closures, for the plan they were chosen on (its start and end). */
export interface Bypass {
  plan: string;
  ids: string[];
}

/** A plan's identity for the bypass: its start and end. A via moved keeps it; a new start or end forgets it. */
export function bypassPlanKey(points: readonly LonLat[]): string {
  if (points.length < 2) return "";
  const a = points[0];
  const b = points[points.length - 1];
  return `${a[0]},${a[1]}>${b[0]},${b[1]}`;
}

/** The ids in force for this plan: none where they were chosen on another. */
export function bypassFor(bypass: Bypass | null, plan: string): string[] {
  return bypass && plan && bypass.plan === plan ? bypass.ids : [];
}

/** "Route through anyway" (on) or Undo (off) for one closure. */
export function toggleBypass(bypass: Bypass | null, plan: string, id: string, on: boolean): Bypass {
  const ids = bypassFor(bypass, plan).filter((x) => x !== id);
  return { plan, ids: on ? [...ids, id].sort() : ids };
}

/** What is said when the choice is made, before the route is planned again. */
export function bypassSaid(item: Pick<ClosureItem, "title">, on: boolean): string {
  return on ? tEs("Routing through {title}. Planning again.", { title: item.title }) : tEs("Routing round {title} again. Planning again.", { title: item.title });
}
