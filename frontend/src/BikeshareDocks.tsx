/**
 * Bikeshare docks and free e-bikes on the map, and their section in Layers (v0.7.0; the rules, words and
 * drawing are lib/bikeshareDocks.ts's). The overlay draws only while its switch in Layers is on and asks
 * for the map's view after it moves and about every minute while the page is in front (zoomed out past zoom 12,
 * for each service's name and counts instead of its docks); nothing is asked when the page is hidden or every
 * service is off.
 */
import { useEffect, useRef } from "react";
import type { GeoJSONSource, Map as MapLibreMap, MapLayerMouseEvent } from "maplibre-gl";
import { closeStopCard, coveredEdges, openStopCard, setSource, stopLayers, tapCard, useMap } from "./app/mapOverlay.ts";
import {
  DOCKS_MIN_ZOOM,
  DOCKS_POLL_MS,
  DOCKS_SOURCE,
  DOCK_CLUSTERS,
  DOCK_LABELS,
  DOCK_LAYERS,
  DOCK_POINTS,
  FREE_POINTS,
  FREE_SOURCE,
  SYSTEMS_SOURCE,
  SYSTEM_LABELS,
  dockCard,
  dockKey,
  docksBox,
  docksGeoJson,
  docksImages,
  docksLayers,
  docksPath,
  docksSource,
  freeBikeCard,
  freeGeoJson,
  labelRoom,
  loadDocks,
  loadSystems,
  systemsGeoJson,
  systemCounts,
  systemsPath,
  type Bounds,
  type DocksAnswer,
  type OperatorInfo,
  type SystemInfo,
} from "./lib/bikeshareDocks.ts";
import { viewInside } from "./lib/closureMap.ts";
import { ROUTE_BOTTOM_LAYER } from "./lib/railLayer.ts";

export interface DocksReport {
  answer: DocksAnswer | null;
  /** A request was made for this view (so no answer means it failed). */
  asked: boolean;
  zoom: number;
}

const EMPTY = { type: "FeatureCollection", features: [] };
const MOVE_SETTLE_MS = 400;
/** How long names and counts stay up while refreshes fail (our default, unmeasured). */
const NAMES_KEPT_MS = 3 * DOCKS_POLL_MS;
/** The view and as much again on each side, to about 1 km: a minute's ride, when the poll asks again anyway. */
const aroundView = (v: Bounds): Bounds => {
  const lon = Math.min(v.east - v.west, 0.012);
  const lat = Math.min(v.north - v.south, 0.01);
  return { west: v.west - lon, south: v.south - lat, east: v.east + lon, north: v.north + lat };
};

/** Where on the ground a service's label shows whole (lib/bikeshareDocks.ts labelRoom). */
function labelView(map: MapLibreMap): Bounds {
  const { clientWidth, clientHeight } = map.getContainer();
  const { left, right, top, bottom } = labelRoom(clientWidth, clientHeight, coveredEdges());
  const corners = [[left, top], [right, top], [left, bottom], [right, bottom]].map((p) => map.unproject(p as [number, number]));
  const lons = corners.map((c) => c.lng);
  const lats = corners.map((c) => c.lat);
  return { west: Math.min(...lons), south: Math.min(...lats), east: Math.max(...lons), north: Math.max(...lats) };
}

export function BikeshareDocksOverlay({
  active,
  getMap,
  ask,
  operators,
  pixelRatio,
  riding = false,
  onReport,
}: {
  /** Its switch in Layers is on (by default in the bikeshare ride types only). */
  active: boolean;
  getMap: () => MapLibreMap | null;
  /** The operators to ask for: switched on and licensed. */
  ask: readonly string[];
  operators: readonly OperatorInfo[];
  pixelRatio: number;
  /** A ride or Roam: the map moves at every fix, so docks a little past the view are asked for, and the view's not again until it leaves them. */
  riding?: boolean;
  onReport: (report: DocksReport) => void;
}) {
  const reportRef = useRef(onReport);
  reportRef.current = onReport;
  const ridingRef = useRef(riding);
  ridingRef.current = riding;
  const operatorsKey = operators.map((o) => `${o.id}:${o.colour}:${o.licensed}`).join(",");
  useMap(
    getMap,
    (map) => {
      const hide = () => {
        for (const id of DOCK_LAYERS) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
      };
      if (!active) {
        hide();
        return;
      }
      // The bubble also says which rows and columns the map may stretch around the label.
      for (const [id, { pixelRatio: ratio, stretchX, stretchY, ...image }] of docksImages(operators, pixelRatio)) {
        if (!map.hasImage(id)) map.addImage(id, image, { pixelRatio: ratio, stretchX, stretchY });
      }
      if (!map.getSource(DOCKS_SOURCE)) map.addSource(DOCKS_SOURCE, docksSource(EMPTY) as never);
      setSource(map, FREE_SOURCE, EMPTY);
      setSource(map, SYSTEMS_SOURCE, EMPTY);
      // Under the route: its own chosen docks keep their markers on top.
      const before = map.getLayer(ROUTE_BOTTOM_LAYER) ? ROUTE_BOTTOM_LAYER : undefined;
      for (const layer of docksLayers(operators)) if (!map.getLayer(layer.id as string)) map.addLayer(layer as never, layer.id === SYSTEM_LABELS ? undefined : before);
      // On top, since the map places the top labels first: under the towns' names they were left out (seen 2026-12-27).
      map.moveLayer(SYSTEM_LABELS);
      for (const id of DOCK_LAYERS) map.setLayoutProperty(id, "visibility", "visible");

      let latest: DocksAnswer | null = null;
      let countedAt = 0;
      let countedIn: Bounds | null = null;
      let controller: AbortController | null = null;
      let settle = 0;
      // What a ride last asked for. The minute's poll asks again whatever came of it.
      let box: Bounds | null = null;
      let named = false;
      let namesAt = 0;
      let gone = false;
      let names: SystemInfo[] = [];
      const draw = (answer: DocksAnswer | null) => {
        (map.getSource(DOCKS_SOURCE) as GeoJSONSource | undefined)?.setData((answer ? docksGeoJson(answer.docks, operators) : EMPTY) as never);
        (map.getSource(FREE_SOURCE) as GeoJSONSource | undefined)?.setData((answer ? freeGeoJson(answer.free_bikes, operators) : EMPTY) as never);
      };
      const refresh = async (moved = false) => {
        if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
        const b = map.getBounds();
        const zoom = map.getZoom();
        const view = zoom < DOCKS_MIN_ZOOM ? labelView(map) : { west: b.getWest(), south: b.getSouth(), east: b.getEast(), north: b.getNorth() };
        const around = ridingRef.current ? aroundView(view) : null;
        const systems = systemsPath(around ?? view, zoom, ask);
        const wide = around && (systems ? around : docksBox(around));
        const path = systems ?? docksPath(wide ?? view, zoom, ask);
        // Zoom 12 crossed: what was asked for was the other kind, services or docks.
        if (named !== !!systems) {
          box = null;
          closeStopCard(SYSTEM_LABELS);
        }
        named = !!systems;
        if (moved && wide && path && viewInside(view, box)) return;
        controller?.abort();
        box = path ? wide : null;
        if (moved && wide) startPoll();
        if (!path) {
          latest = null;
          draw(null);
          reportRef.current({ answer: null, asked: false, zoom });
          return;
        }
        const mine = new AbortController();
        controller = mine;
        if (systems) {
          latest = null;
          draw(null);
          reportRef.current({ answer: null, asked: false, zoom });
          const found = await loadSystems(systems, mine.signal);
          if (mine.signal.aborted) return;
          // A failed refresh keeps the last labels, but not old counts for long.
          if (found) namesAt = Date.now();
          if (found || Date.now() - namesAt > NAMES_KEPT_MS) {
            names = found ?? [];
            setSource(map, SYSTEMS_SOURCE, systemsGeoJson(names, operators));
          }
          return;
        }
        // The view's zoom straight away, so a switch just turned on never reads "Zoom in" while it waits.
        if (!latest) reportRef.current({ answer: null, asked: false, zoom });
        const answer = await loadDocks(path, undefined, mine.signal);
        if (mine.signal.aborted) return;
        // A failed refresh keeps the last counts on the map; the section says they are unavailable.
        // Nor do the phone's own docks, with no counts, replace fresh ones still in view.
        if (answer?.kept && latest && !latest.kept && Date.now() - countedAt < NAMES_KEPT_MS && viewInside(view, countedIn)) return reportRef.current({ answer: latest, asked: true, zoom });
        if (answer) {
          if (!answer.kept) [countedAt, countedIn] = [Date.now(), wide ?? docksBox(view)];
          latest = answer;
          draw(answer);
        }
        reportRef.current({ answer, asked: true, zoom });
      };
      const onMove = () => {
        window.clearTimeout(settle);
        settle = window.setTimeout(() => void refresh(true), MOVE_SETTLE_MS);
      };
      // The poll runs only while the page is in front: hidden, its timer is cleared, not just skipped, so a hidden tab is
      // not woken every minute (the owner, 2026-11-01: battery audit); back in front, a refresh and the poll again.
      let poll = 0;
      const startPoll = () => {
        window.clearInterval(poll);
        poll = document.visibilityState === "hidden" ? 0 : window.setInterval(() => void refresh(), DOCKS_POLL_MS);
      };
      const onVisible = () => {
        startPoll();
        if (document.visibilityState !== "hidden") void refresh();
      };
      const onCluster = (event: MapLayerMouseEvent) => {
        map.easeTo({ center: event.lngLat, zoom: Math.min(map.getZoom() + 2, 16) });
      };
      const onSystem = (event: MapLayerMouseEvent) => {
        const system = names.find((s) => s.operator === event.features?.[0]?.properties?.operator);
        if (!system) return;
        // The label's own place, among its docks: the finger can be miles off it.
        const at: [number, number] = [system.lon, system.lat];
        const seeDocks = () => {
          closeStopCard(SYSTEM_LABELS);
          map.easeTo({ center: at, zoom: DOCKS_MIN_ZOOM + 0.5 });
        };
        void import("./app/bikeshareCard.ts").then(
          ({ bikeshareCard }) => !gone && openStopCard(map, at, bikeshareCard(system, systemCounts(system), seeDocks), null, false, SYSTEM_LABELS),
          () => !gone && !system.closed && seeDocks(),
        );
      };
      map.on("moveend", onMove);
      map.on("click", DOCK_CLUSTERS, onCluster);
      map.on("click", SYSTEM_LABELS, onSystem);
      // A press on either is its own, and no press on the map under it: no pin or point there.
      for (const id of [SYSTEM_LABELS, DOCK_CLUSTERS]) stopLayers.add(id);
      document.addEventListener("visibilitychange", onVisible);
      startPoll();
      const offDock = tapCard(map, [DOCK_POINTS, DOCK_LABELS], (id) => {
        const dock = latest?.docks.find((d) => dockKey(d) === id);
        return dock && latest ? dockCard(dock, latest) : null;
      });
      const offFree = tapCard(map, FREE_POINTS, (id) => {
        const bike = latest?.free_bikes[Number(id)];
        return bike && latest ? freeBikeCard(bike, operators, latest) : null;
      });
      void refresh();
      return () => {
        gone = true;
        closeStopCard(SYSTEM_LABELS);
        controller?.abort();
        window.clearTimeout(settle);
        window.clearInterval(poll);
        map.off("moveend", onMove);
        map.off("click", DOCK_CLUSTERS, onCluster);
        map.off("click", SYSTEM_LABELS, onSystem);
        for (const id of [SYSTEM_LABELS, DOCK_CLUSTERS]) stopLayers.delete(id);
        document.removeEventListener("visibilitychange", onVisible);
        offDock();
        offFree();
        draw(null);
        hide();
      };
    },
    [active, ask.join(","), operatorsKey, pixelRatio],
  );
  // Switched off: nothing to report.
  useEffect(() => {
    if (!active) reportRef.current({ answer: null, asked: false, zoom: 0 });
  }, [active]);
  return null;
}
