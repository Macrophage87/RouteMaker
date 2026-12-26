/**
 * Map views: the Layers sheet's "Show on the map" (the owner, 2026-12-26: "so many options for the layers that a set of
 * presets would come in handy, with the options to set your own"). A view is a named set of layers, set all at once:
 * Standard, Simple, Trails, Training and Sightseeing, the rider's own saved maps, and "My map", which holds whatever
 * the rider last switched by hand. ("Preset" in the code is a ride type.) A layer's own settings, such as the water
 * filters or "Show climbs from", are never a view's.
 *
 * The rules are here, with no page; app/useMapViews.ts runs them. Bikeshare docks have a choice of their own in the
 * bikeshare ride types (lib/bikeshareDocks.ts): "docks" is always the other ride types' choice, and is left out of the
 * comparison on a bikeshare ride, where it does not show.
 */
import { useSyncExternalStore } from "react";
import { t } from "./i18n.ts";
import { newId, ownName, sameName } from "./ownRideTypes.ts";
import { rideTypeLayers } from "./presets.ts";

export const LAYER_KEYS = ["stress", "water", "metro", "marc", "docks", "places", "campsites", "mtb", "climbs", "intervals", "topo", "survey", "scenic", "permits"] as const;
export type LayerKey = (typeof LAYER_KEYS)[number];
export type Layers = Record<LayerKey, boolean>;
/** Layers as kept: one this page does not know (a later version's) stays, is left alone on the map and is not compared. */
export type KeptLayers = Readonly<Record<string, boolean>>;

/** A map the rider saved: its layers on and off. */
export interface MyMap {
  id: string;
  name: string;
  layers: KeptLayers;
}

export const BUILT_IN = ["standard", "simple", "trails", "training", "sightseeing"] as const;
export type BuiltIn = (typeof BUILT_IN)[number];
export const MINE = "mine";
/** The view chosen: a built-in one, a saved map (savedView) or My map. */
export type ViewId = BuiltIn | typeof MINE | `:${string}`;
export const savedView = (id: string): ViewId => `:${id}`;

export { ownName };

const isBuiltIn = (id: string): id is BuiltIn => (BUILT_IN as readonly string[]).includes(id);

const ON: Record<BuiltIn, readonly LayerKey[]> = {
  standard: ["stress", "water", "metro", "marc"],
  simple: ["stress"],
  trails: ["stress", "water", "mtb", "topo"],
  training: ["stress", "water", "climbs", "intervals"],
  sightseeing: ["stress", "water", "metro", "marc", "places"],
};

/** A built-in view's layers; Standard has the ride type's own too (lib/presets.ts rideTypeLayers). */
export function builtInLayers(id: BuiltIn, preset: string): Layers {
  const own: Partial<Layers> = id === "standard" ? { ...rideTypeLayers(preset) } : {};
  return Object.fromEntries(LAYER_KEYS.map((key) => [key, ON[id].includes(key) || own[key] === true])) as Layers;
}

/** What is chosen on this device, and what My map holds (null until there is one). */
export interface ViewState {
  chosen: ViewId;
  mine: KeptLayers | null;
}

/** The layers a view sets, those this page knows; null for a saved map or a My map that is not there. */
export function viewLayers(id: ViewId, mine: KeptLayers | null, saved: readonly MyMap[], preset: string): Partial<Layers> | null {
  if (isBuiltIn(id)) return builtInLayers(id, preset);
  const kept = id === MINE ? mine : saved.find((map) => savedView(map.id) === id)?.layers;
  if (!kept) return null;
  return Object.fromEntries(LAYER_KEYS.filter((key) => typeof kept[key] === "boolean").map((key) => [key, kept[key]]));
}

/** Whether the layers are a view's, the docks not compared on a bikeshare ride. */
export function sameLayers(layers: Layers, view: Partial<Layers>, bikeshare = false): boolean {
  return LAYER_KEYS.every((key) => view[key] === undefined || view[key] === layers[key] || (bikeshare && key === "docks"));
}

/** After the rider changes a switch: the view the layers now are, else My map, which records them. */
export function afterChange(layers: Layers, was: ViewState, saved: readonly MyMap[], preset: string, bikeshare: boolean): ViewState {
  const views: ViewId[] = [was.chosen, ...BUILT_IN, ...saved.map((map) => savedView(map.id))];
  const found = views.find((id) => {
    const view = id === MINE ? null : viewLayers(id, null, saved, preset);
    return view !== null && sameLayers(layers, view, bikeshare);
  });
  return found ? { ...was, chosen: found } : { chosen: MINE, mine: { ...was.mine, ...layers } };
}

/**
 * The view and layers a page opens with. Kept from the last visit: that view's. The first visit since views came:
 * Standard where the layers are Standard's, else My map holds them; `untouched`, no trail, topo or climbs switch ever
 * pressed on this device (a new rider, a link's ride type), is Standard with the ride type's own. Docks count even on a
 * bikeshare ride, or a rider who keeps them on for the other ride types would lose them.
 */
export function viewAtLoad(kept: ViewState | null, saved: readonly MyMap[], now: Layers, preset: string, untouched: boolean): ViewState & { layers: Partial<Layers> } {
  if (kept) {
    const layers = viewLayers(kept.chosen, kept.mine, saved, preset);
    if (layers) return { ...kept, layers };
    // A saved map no longer there.
    if (kept.mine) return { chosen: MINE, mine: kept.mine, layers: viewLayers(MINE, kept.mine, saved, preset)! };
  }
  const standard = builtInLayers("standard", preset);
  if (kept || sameLayers(now, standard) || (untouched && sameLayers(now, builtInLayers("standard", "default")))) return { chosen: "standard", mine: null, layers: standard };
  return { chosen: MINE, mine: now, layers: now };
}

/** A built-in view's or My map's name, in the page's language (Plan's English where it is rendered there). */
export function viewName(id: BuiltIn | typeof MINE): string {
  switch (id) {
    case "standard":
      return t("Standard");
    case "simple":
      return t("Simple");
    case "trails":
      return t("Trails");
    case "training":
      return t("Training");
    case "sightseeing":
      return t("Sightseeing");
    case "mine":
      return t("My map");
  }
}

// ---- Kept on this device; the saved maps in the account too (lib/accountSettings.ts "maps") ----

export const VIEW_KEY = "routemaker.mapView";
export const MAPS_KEY = "routemaker.myMaps";
/** At most this many (the account's check, src/core/accounts.py MAPS_MAX). */
export const MAPS_MAX = 10;
export const MAP_NAME_MAX = 40;

type Store = Pick<Storage, "getItem" | "setItem">;

function local(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function readJson(store: Store | null, key: string): unknown {
  try {
    return JSON.parse(store?.getItem(key) ?? "null");
  } catch {
    return null;
  }
}

function keep(store: Store | null, key: string, value: unknown): void {
  try {
    store?.setItem(key, JSON.stringify(value));
  } catch {
    // Not kept: it still applies to this visit.
  }
}

function layersOf(raw: unknown): KeptLayers | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const on = Object.entries(raw).filter(([key, value]) => typeof value === "boolean" && /^\w{1,24}$/.test(key)).slice(0, 40);
  return on.length > 0 ? Object.fromEntries(on) : null;
}

export function readView(store: Store | null = local()): ViewState | null {
  const raw = readJson(store, VIEW_KEY) as { chosen?: unknown; mine?: unknown } | null;
  if (!raw || typeof raw.chosen !== "string" || !(isBuiltIn(raw.chosen) || raw.chosen === MINE || raw.chosen.startsWith(":"))) return null;
  return { chosen: raw.chosen as ViewId, mine: layersOf(raw.mine) };
}

export function keepView({ chosen, mine }: ViewState, store: Store | null = local()): void {
  keep(store, VIEW_KEY, { chosen, mine });
}

/** The parts of a stored or answered list that make sense, each name once; anything else is left out. */
export function parseMaps(raw: unknown): MyMap[] {
  if (!Array.isArray(raw)) return [];
  const out: MyMap[] = [];
  for (const value of raw as Array<Partial<MyMap> | null>) {
    const layers = layersOf(value?.layers);
    if (!layers || typeof value?.id !== "string" || !/^[a-z0-9]{1,16}$/.test(value.id) || typeof value.name !== "string") continue;
    const name = ownName(value.name);
    if (!name || out.some((map) => map.id === value.id || sameName(map.name, name))) continue;
    out.push({ id: value.id, name, layers });
  }
  return out.slice(0, MAPS_MAX);
}

export const readMaps = (store: Store | null = local()): MyMap[] => parseMaps(readJson(store, MAPS_KEY));

/** The saved map of this name, any case. */
export const mapNamed = (list: readonly MyMap[], name: string): MyMap | undefined => list.find((map) => sameName(map.name, ownName(name)));

/** Whether a name is a view's own: a built-in one's or "My map", in English or the page's language. */
export function viewNameTaken(name: string): boolean {
  const own = ownName(name);
  return ([...BUILT_IN, MINE] as const).some((id) => sameName(viewName(id), own) || sameName(id === MINE ? "My map" : id, own));
}

/** The list with these layers saved under a name: one of the same name replaced in its place, else added last. */
export function withMap(list: readonly MyMap[], name: string, layers: Layers, id: string = newId()): MyMap[] {
  const was = mapNamed(list, name);
  const map = { id: was?.id ?? id, name: ownName(name), layers: { ...layers } };
  return was ? list.map((one) => (one === was ? map : one)) : [...list, map];
}

let current: MyMap[] | null = null;
const listeners = new Set<() => void>();
const snapshot = () => (current ??= readMaps());

/**
 * The list the account last had, from a change here until the account answers that it has it: a page closed before the
 * save, or a save that failed, is then merged at the next sign-in read, not lost (lib/accountSettings.ts signInLate).
 */
export const MAPS_PENDING_KEY = "routemaker.mapsPending";
let signedOut = false;

export function mapsPending(store: Store | null = local()): MyMap[] | null {
  const raw = readJson(store, MAPS_PENDING_KEY);
  return Array.isArray(raw) ? parseMaps(raw) : null;
}

/** The account has `list`: nothing pending, or, changed again since, only what came after it. */
export function mapsKept(list: readonly MyMap[] = []): void {
  if (mapsPending()) keep(local(), MAPS_PENDING_KEY, JSON.stringify(list) === JSON.stringify(snapshot()) ? null : list);
}

/** The server answered signed out: the maps are this device's alone. */
export function mapsSignedOut(): void {
  signedOut = true;
  if (mapsPending()) keep(local(), MAPS_PENDING_KEY, null);
}

/** Keep a new list on this device. */
export function setMaps(list: readonly MyMap[]): void {
  if (!signedOut && !mapsPending()) keep(local(), MAPS_PENDING_KEY, snapshot());
  current = parseMaps(list);
  keep(local(), MAPS_KEY, current);
  for (const listener of listeners) listener();
}

/** Read the device's again: after the account's settings are put on it, or another tab changed it. */
export function reloadMaps(): void {
  current = readMaps();
  for (const listener of listeners) listener();
}

const onStorage = (event: StorageEvent) => {
  if (event.key === MAPS_KEY) reloadMaps();
};

function subscribe(listener: () => void): () => void {
  if (listeners.size === 0 && typeof window !== "undefined") window.addEventListener("storage", onStorage);
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && typeof window !== "undefined") window.removeEventListener("storage", onStorage);
  };
}

const NONE: MyMap[] = [];
export const mapsNow = snapshot;
export function useMaps(): readonly MyMap[] {
  return useSyncExternalStore(subscribe, snapshot, () => NONE);
}
