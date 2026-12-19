/**
 * Hovering and tapping the rail stations: a hover shows the station's name
 * and lines; a tap (or click) opens the same with "Start here", "End here"
 * and "Add as stop", which put the point on the station's elevator - the bike
 * entrance - or on the tapped elevator itself (owner, 2026-09-27), and the link
 * to the station's WMATA page or the MARC Penn Line timetable (OWNER-DECISIONS
 * 441b-441e; lib/stationLinks.ts). The card also says each line's times now,
 * scheduled (lib/stationTimes.ts): fetched when the card opens, and shown in
 * the hover card too once they are known. A commuter line's card has a
 * Timetable button: today's trains, fetched on press (lib/stationTimetable.ts).
 */
import * as maplibregl from "maplibre-gl";
import type { Map as MapLibreMap, PointLike } from "maplibre-gl";
import type { StationTimes } from "./lib/api.ts";
import { fitPopup } from "./lib/popupFit.ts";
import type { LonLat } from "./lib/geo.ts";
import { focusBackTarget } from "./lib/mapGlue.ts";
import { RailCards } from "./lib/railCards.ts";
import { stationLinksElement } from "./lib/stationLinks.ts";
import type { TimesRow } from "./lib/stationTimes.ts";
import { WMATA_SLUGS } from "./lib/railData.ts";
import { RAIL_LAYERS, STATION_MIN_ZOOM, STOP_LAYERS, railHitFrom, stationNear, type RailHit } from "./lib/railLayer.ts";
import {
  stationEntrance,
  entranceNote,
  lineStyle,
  linesLabel,
  stationPlaceLabel,
  stationPlaceName,
  stationRoles,
  visibleLines,
  type RailVisibility,
  type Station,
  type StationRole,
} from "./lib/railStations.ts";

export interface RailInteractionOptions {
  station(id: string): Station | undefined;
  /** Every station, for the tap that the rendered-feature query misses (stationAt). */
  stations: readonly Station[];
  pennColour: string;
  visibility(): RailVisibility;
  pointCount(): number;
  /** "Make it a loop" is on: a station can be a start, a stop, or an end that turns the loop off (Stephen 2026-10-20). */
  loop?(): boolean;
  /** Why the station is closed today with the toggles as they are, or null (railClosures.ts). */
  closedReason?(station: Station): string | null;
  /**
   * The rail status asked now as a card opens, if stale (the owner, 2026-11-01: "Rail status should remain if someone
   * clicks on the metro or rail station", with the timed check resting in a ride): its closed words, or null.
   */
  statusNow?(): Promise<((station: Station) => string | null) | null>;
  /**
   * `place` is the name the point carries: the station's, not its entrance's street (stationPlaceName); `tapped` when
   * the rider tapped that elevator on the map, which App keeps rather than moving it to a quicker way in.
   */
  onStationPoint(role: StationRole, point: LonLat, place: { name: string; label: string; tapped?: boolean }): void;
  /**
   * Go with no route yet (Stephen 2026-10-19: "Ending at a metro assumes going from the current location"): End here
   * is offered with no points, and App routes there from Go's start.
   */
  endFromHere?(): boolean;
  /** The ride reaches places on foot (presets.ts, endsOnFoot): its nearest entrance (walkEntrance), from `from`. */
  onFoot?(): boolean;
  /**
   * A transit ride type is chosen: a tap on a bus stop's ring or a stop's name opens its card. Otherwise those taps go
   * to the map (a point), so a bus stop close in does not take a tap meant for the street; other rail stays tappable.
   */
  stopTaps?(): boolean;
  from?(role: StationRole): LonLat | null;
  /** The map's part the panel does not cover (App's framePadding): an opened card is panned into it (lib/popupFit.ts). */
  framePadding?(): { top: number; left: number; bottom: number; right: number };
  /** The pan is instant with reduced motion. */
  reducedMotion?(): boolean;
}

const ROLE_TEXT: Record<StationRole, string> = {
  start: "Start here",
  end: "End here",
  via: "Add as stop",
};
/** The other rail systems' diamonds (lib/transitStops.ts RAIL_STOPS): tappable with any ride type. */
const RAIL_STOP_LAYER = STOP_LAYERS[0];
/** Pixels around a tap that still count as on the station. */
const TAP_SLOP = 6;

/**
 * The station's times, one line per transit line: the words shown with their emoji are aria-hidden,
 * and a screen reader reads the same line in words ("Red Line every 8 minutes, scheduled").
 */
function fillTimes(list: HTMLElement, rows: readonly TimesRow[]) {
  list.replaceChildren(
    ...rows.map((row) => {
      const item = document.createElement("li");
      // A credit (WMATA's live one, an agency's timetable credit) in small text, last.
      if (row.key.startsWith("credit")) item.className = "station-credit";
      const shown = document.createElement("span");
      shown.setAttribute("aria-hidden", "true");
      shown.textContent = row.shown;
      const spoken = document.createElement("span");
      spoken.className = "visually-hidden";
      spoken.textContent = row.spoken;
      item.append(shown, spoken);
      return item;
    }),
  );
  list.hidden = rows.length === 0;
}

/**
 * The times' code (lib/stationTimes.ts), loaded as the first card opens, with its times on their way: not in the first
 * load. Its answers are kept in it, so a card with none loaded has none to show yet.
 */
type TimesModule = typeof import("./lib/stationTimes.ts");
let timesModule: TimesModule | null = null;
const loadTimes = () => import("./lib/stationTimes.ts").then((m) => (timesModule = m));

/** The station's times in its list, named "Trains" (a bus stop's "Buses"). */
function showTimes(m: TimesModule, list: HTMLElement, station: Station, options: RailInteractionOptions, times: StationTimes | null | undefined) {
  list.setAttribute("aria-label", station.bus ? m.BUSES_LABEL : m.TIMES_LABEL);
  fillTimes(list, m.stationCardRows(times, options.visibility()));
}

/** The card's Timetable button, after its times: today's trains, loaded and asked on its first press (lib/stationTimetable.ts). */
function timetableButton(m: TimesModule, station: Station, options: RailInteractionOptions, refit: () => void): HTMLElement {
  const wrap = document.createElement("div");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary station-timetable-button";
  button.textContent = m.TIMETABLE_WORD;
  button.setAttribute("aria-expanded", "false");
  button.addEventListener("click", () => {
    void import("./lib/stationTimetable.ts").then((m) => m.toggleTimetable(button, station.point, options.visibility(), refit));
  });
  wrap.append(button);
  return wrap;
}

function summary(station: Station, options: RailInteractionOptions, elevatorTapped: boolean): HTMLElement {
  const root = document.createElement("div");
  root.className = "station-popup";
  const name = document.createElement("strong");
  name.className = "station-name";
  // "Camden Station, closed: no MARC weekend service", in words (railClosures.ts).
  const closed = options.closedReason?.(station) ?? null;
  name.textContent = closed ? `${station.name}, closed: ${closed}` : station.name;
  root.append(name);
  if (closed) root.classList.add("station-closed");
  const lines = visibleLines(station, options.visibility());
  const row = document.createElement("div");
  row.className = "station-lines";
  for (const line of lines) {
    const swatch = document.createElement("span");
    swatch.className = "station-swatch";
    swatch.style.backgroundColor = lineStyle(line, options.pennColour).color;
    swatch.setAttribute("aria-hidden", "true");
    row.append(swatch);
  }
  // Another system's stop (lib/transitStops.ts) is named by its system: "PRT Light Rail", "Ride On".
  row.append(document.createTextNode(station.system ?? linesLabel(lines)));
  root.append(row);
  // A closed station keeps its "closed" words and says no times.
  if (!closed) {
    const times = document.createElement("ul");
    times.className = "station-times";
    times.hidden = true;
    if (timesModule) showTimes(timesModule, times, station, options, timesModule.cachedStationTimes(station.point, undefined, station.bus));
    root.append(times);
  }
  // The files list no ways in for another system's stop: nothing to say.
  if (station.system) return root;
  const entrance = document.createElement("p");
  entrance.className = "station-entrance";
  entrance.textContent = elevatorTapped
    ? "Elevator: a way in with a bike."
    : entranceNote(stationEntrance(station, options.onFoot?.() === true).kind);
  root.append(entrance);
  return root;
}

/** A station found under the pointer: the hit (its elevator, if one was hit) and the station. */
export interface StationFound {
  hit: RailHit;
  station: Station;
}

/**
 * The stations' hover card and tap card. MapView decides, for each hover and
 * click, whether the pointer is on a station, the route line or the map
 * (mapGlue.ts pointerTarget and mapClickAction), so that the line's handle
 * and a station's card never both answer the same pointer; this module finds
 * the station and draws its cards, whose state is RailCards (railCards.ts).
 */
export function attachRailInteraction(map: MapLibreMap, options: RailInteractionOptions) {
  // The hover card has nothing to press; the pointer goes through it (.rail-hover).
  const hover = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: "rail-popup rail-hover", offset: 12 });
  const canvas = map.getCanvas();

  const layers = () =>
    [RAIL_LAYERS.elevators, RAIL_LAYERS.badges, RAIL_LAYERS.names, RAIL_LAYERS.stations, ...(options.stopTaps?.() === true ? STOP_LAYERS : [RAIL_STOP_LAYER])].filter((id) =>
      map.getLayer(id),
    );

  /** The station (or elevator) within the tap slop of a pointer at `point`, if any. */
  function stationAt(point: { x: number; y: number }): StationFound | null {
    const ids = layers();
    if (ids.length === 0) return null;
    const { x, y } = point;
    const box: [PointLike, PointLike] = [
      [x - TAP_SLOP, y - TAP_SLOP],
      [x + TAP_SLOP, y + TAP_SLOP],
    ];
    let hit = railHitFrom(map.queryRenderedFeatures(box, { layers: ids }));
    // The query reads what the last frame placed, and with the stress overlay
    // on a cold page it missed a station right under the tap in 16 of 46
    // samples for about a second (MERGE-TILES re-check SHOULD_FIX 1), so the
    // tap added a via instead of opening the card. The stations' own points,
    // projected, do not depend on the frame.
    if (!hit && map.getLayer(RAIL_LAYERS.stations) && map.getZoom() >= STATION_MIN_ZOOM) {
      hit = stationNear(options.stations, options.visibility(), (p) => map.project(p), point, TAP_SLOP);
    }
    const station = hit && options.station(hit.id);
    return hit && station ? { hit, station } : null;
  }

  const cards = new RailCards<StationFound>({
    key: ({ hit }) => `${hit.id}|${hit.elevator?.join(",") ?? ""}`,
    showHover({ hit, station }, lineHint) {
      // The times' code, so a later hover can show the times a card has fetched.
      if (!timesModule) void loadTimes();
      const content = summary(station, options, hit.elevator !== undefined);
      if (lineHint) {
        // The route runs over this station: a press that drags takes the line.
        const hint = document.createElement("p");
        hint.className = "station-line-hint";
        hint.textContent = "Click for the station; drag to reshape the route.";
        content.append(hint);
      }
      hover
        .setLngLat(hit.elevator ?? station.point)
        .setDOMContent(content)
        .addTo(map);
    },
    hideHover() {
      hover.remove();
    },
    openCard({ hit, station }) {
      // Where the focus goes back to on Escape, as for a via's Remove.
      const returnTo = document.activeElement;
      // On foot the way in depends on the role: an end or a stop is reached from the start, a start walks out toward
      // the next point (App's walkFrom).
      const pointFor = (role: StationRole) => {
        const entrance = stationEntrance(station, options.onFoot?.() === true, options.from?.(role) ?? null);
        const point: LonLat = hit.elevator ?? entrance.point;
        const place = {
          name: stationPlaceName(station),
          label: stationPlaceLabel(station, hit.elevator ? "elevator" : entrance.kind),
          tapped: hit.elevator !== undefined,
        };
        return { point, place };
      };
      const content = summary(station, options, hit.elevator !== undefined);
      const actions = document.createElement("div");
      actions.className = "station-actions";
      const roles = stationRoles(options.pointCount(), options.loop?.() === true);
      if (options.endFromHere?.() === true && options.pointCount() === 0) roles.push("end");
      for (const role of roles) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = ROLE_TEXT[role];
        button.addEventListener("click", () => {
          popup.remove();
          const { point, place } = pointFor(role);
          options.onStationPoint(role, point, place);
        });
        actions.append(button);
      }
      content.append(actions);
      // The station's own page, offered, never followed by itself (OWNER-DECISIONS 441b-441e).
      const links = stationLinksElement(station, WMATA_SLUGS);
      if (links) content.append(links);
      content.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        popup.remove();
        const usable = (element: Element) =>
          element instanceof HTMLElement && element.isConnected && element !== document.body;
        const target = focusBackTarget<Element>(returnTo, usable, canvas);
        if (target instanceof HTMLElement) target.focus();
      });
      // Not closed by MapLibre on a map click: MapView's click closes it, so
      // that the same click does not also add a point (mapClickAction).
      const popup = new maplibregl.Popup({ className: "rail-popup", offset: 12, focusAfterOpen: true, closeOnClick: false })
        .setLngLat(hit.elevator ?? station.point)
        .setDOMContent(content)
        .addTo(map);
      const fitCard = (open: maplibregl.Popup) => {
        const element = open.getElement();
        if (open.isOpen() && element && options.framePadding) fitPopup(map, element, options.framePadding(), options.reducedMotion?.() === true);
      };
      fitCard(popup);
      // The times now (scheduled), filled in when they come; none where the server has no timetable.
      const times = content.querySelector<HTMLElement>(".station-times");
      let timetable: HTMLElement | null = null;
      // Set when the status check finds the station closed: times that come later stay hidden, with no Timetable.
      let isClosed = false;
      if (times) {
        void loadTimes().then(async (m) => {
          const answer = await m.requestStationTimes(station.point, { bus: station.bus });
          if (!(popup.isOpen() && times.isConnected)) return;
          // A commuter line's: the rest of today's trains, on press.
          if (!isClosed && !station.bus && !timetable && m.hasTimetable(answer, options.visibility())) {
            timetable = timetableButton(m, station, options, () => fitCard(popup));
            times.after(timetable);
          }
          showTimes(m, times, station, options, answer);
          if (isClosed) times.hidden = true;
          fitCard(popup);
        });
      }
      // The status now (in a ride too, where the timed check rests): the card's closed words follow the answer.
      void options.statusNow?.().then((closedNow) => {
        if (!closedNow || !popup.isOpen()) return;
        const closed = closedNow(station);
        isClosed = closed !== null;
        const name = content.querySelector<HTMLElement>(".station-name");
        if (name) name.textContent = closed ? `${station.name}, closed: ${closed}` : station.name;
        content.classList.toggle("station-closed", closed !== null);
        if (times) times.hidden = closed !== null || times.childElementCount === 0;
        if (timetable) timetable.hidden = closed !== null;
        fitCard(popup);
      });
      return popup;
    },
  });

  return {
    stationAt,
    /** The hover card for `found` (with the line hint), or none. */
    showHover: (found: StationFound | null, lineHint = false) => cards.hover(found, lineHint),
    cardOpen: () => cards.cardOpen(),
    openCard: (found: StationFound) => cards.open(found),
    closeCard: () => cards.close(),
    close() {
      cards.hover(null);
      cards.close();
    },
  };
}
