/**
 * Map views: the Layers sheet's "Show on the map" (the owner, 2026-12-26: "so many options for the layers that a set of
 * presets would come in handy, with the options to set your own"). A view is a named set of layers, set all at once:
 * the ride type's (stored as "standard"; the owner, 2026-12-27: "reasonable default layer settings for each ride type and
 * also allow the user to save those defaults for the specific ride type"), Simple, Trails, Training and Sightseeing, the
 * rider's own saved sets ("maps" in the code and the account), and "My layers", which holds whatever the rider last
 * switched by hand. ("Preset" in the code is a ride type.) A layer's own settings, such as the water filters or "Show
 * climbs from", are never a view's.
 *
 * The rules are here, with no page; app/useMapViews.ts runs them. Bikeshare docks have a choice of their own in the
 * bikeshare ride types (lib/bikeshareDocks.ts): "docks" is always the other ride types' choice, and is left out of the
 * comparison on a bikeshare ride, where it does not show.
 */
import { useSyncExternalStore } from "react";
import { t } from "./i18n.ts";
import { ownName, sameName } from "./ownRideTypes.ts";
import { oldRideTypeLayers, rideTypeLayers, type PresetId } from "./presets.ts";

export const LAYER_KEYS = ["stress", "water", "metro", "marc", "docks", "places", "campsites", "mtb", "climbs", "intervals", "topo", "survey", "scenic", "permits"] as const;
export type LayerKey = (typeof LAYER_KEYS)[number];
export type Layers = Record<LayerKey, boolean>;
/** Layers as kept: one this page does not know (a later version's) stays, is left alone on the map and is not compared. */
export type KeptLayers = Readonly<Record<string, boolean>>;
/** The rider's own default layers, by base ride type; one not there has ours (lib/presets.ts rideTypeLayers). */
export type RideLayers = Readonly<Record<string, KeptLayers>>;

/** Layers the rider saved under a name, on and off. */
export interface MyMap {
  id: string;
  name: string;
  layers: KeptLayers;
}

export const BUILT_IN = ["standard", "simple", "trails", "training", "sightseeing"] as const;
export type BuiltIn = (typeof BUILT_IN)[number];
export const MINE = "mine";
/** The view chosen: a built-in one, a saved set (savedView) or My layers. */
export type ViewId = BuiltIn | typeof MINE | `:${string}`;
export const savedView = (id: string): ViewId => `:${id}`;

const isBuiltIn = (id: string): id is BuiltIn => (BUILT_IN as readonly string[]).includes(id);

const ON: Record<Exclude<BuiltIn, "standard">, readonly LayerKey[]> = {
  simple: ["stress"],
  trails: ["stress", "water", "mtb", "topo"],
  training: ["stress", "water", "climbs", "intervals"],
  sightseeing: ["stress", "water", "metro", "marc", "places"],
};

const only = (on: readonly LayerKey[]) => Object.fromEntries(LAYER_KEYS.map((key) => [key, on.includes(key)])) as Layers;

/** A built-in view's layers; "standard" is the ride type's: the rider's own default for it (`rides`), else ours. */
export function builtInLayers(id: BuiltIn, preset: PresetId, rides: RideLayers = {}): Layers {
  if (id !== "standard") return only(ON[id]);
  return { ...only(rideTypeLayers(preset)), ...known(rides[preset] ?? {}) };
}

const known = (kept: KeptLayers): Partial<Layers> => Object.fromEntries(LAYER_KEYS.filter((key) => typeof kept[key] === "boolean").map((key) => [key, kept[key]]));

/** What is chosen on this device, and what My layers holds (null until there is one). */
export interface ViewState {
  chosen: ViewId;
  mine: KeptLayers | null;
}

/** The layers a view sets, those this page knows; null for a saved set or a My layers that is not there. */
export function viewLayers(id: ViewId, mine: KeptLayers | null, saved: readonly MyMap[], preset: PresetId, rides?: RideLayers): Partial<Layers> | null {
  if (isBuiltIn(id)) return builtInLayers(id, preset, rides);
  const kept = id === MINE ? mine : saved.find((map) => savedView(map.id) === id)?.layers;
  return kept ? known(kept) : null;
}

/** Whether the layers are a view's, the docks not compared on a bikeshare ride. */
export function sameLayers(layers: Layers, view: Partial<Layers>, bikeshare = false): boolean {
  return LAYER_KEYS.every((key) => view[key] === undefined || view[key] === layers[key] || (bikeshare && key === "docks"));
}

/** After the rider changes a switch: the view the layers now are, the ride type's first, else My layers, which records them. */
export function afterChange(layers: Layers, was: ViewState, saved: readonly MyMap[], preset: PresetId, bikeshare: boolean, rides?: RideLayers): ViewState {
  const views: ViewId[] = ["standard", was.chosen, ...BUILT_IN, ...saved.map((map) => savedView(map.id))];
  const found = views.find((id) => {
    const view = id === MINE ? null : viewLayers(id, null, saved, preset, rides);
    return view !== null && sameLayers(layers, view, bikeshare);
  });
  return found ? { ...was, chosen: found } : { chosen: MINE, mine: { ...was.mine, ...layers } };
}

/**
 * The view and layers a page opens with. Kept from the last visit: that view's. The first visit since views came:
 * the ride type's where the layers are its own, or were before v0.54.0 changed which they are, else My layers holds them;
 * `untouched`, no trail, topo or climbs switch ever pressed on this device (a new rider, a link's ride type), is the ride
 * type's too. Docks count even on a bikeshare ride, or a rider who keeps them on for the other ride types would lose them.
 */
export function viewAtLoad(kept: ViewState | null, saved: readonly MyMap[], now: Layers, preset: PresetId, untouched: boolean, rides?: RideLayers): ViewState & { layers: Partial<Layers> } {
  if (kept) {
    const layers = viewLayers(kept.chosen, kept.mine, saved, preset, rides);
    if (layers) return { ...kept, layers };
    // A saved set no longer there.
    if (kept.mine) return { chosen: MINE, mine: kept.mine, layers: viewLayers(MINE, kept.mine, saved, preset)! };
  }
  const standard = builtInLayers("standard", preset, rides);
  const before = [standard, only(oldRideTypeLayers(preset)), ...(untouched ? [only(oldRideTypeLayers("default"))] : [])];
  if (kept || before.some((layers) => sameLayers(now, layers))) return { chosen: "standard", mine: null, layers: standard };
  return { chosen: MINE, mine: now, layers: now };
}

/** A built-in view's or My layers' name, in the page's language (Plan's English where it is rendered there). */
export function viewName(id: Exclude<BuiltIn, "standard"> | typeof MINE): string {
  switch (id) {
    case "simple":
      return t("Simple");
    case "trails":
      return t("Trails");
    case "training":
      return t("Training");
    case "sightseeing":
      return t("Sightseeing");
    case "mine":
      return t("My layers");
  }
}

// ---- Kept on this device; the saved sets and the ride types' defaults in the account too (lib/accountSettings.ts "maps", "rideLayers") ----

export const VIEW_KEY = "routemaker.mapView";
export const MAPS_KEY = "routemaker.myMaps";
export const RIDE_LAYERS_KEY = "routemaker.rideLayers";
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

/** The rider's defaults by ride type, the parts that make sense: at most the account's 32 (src/core/accounts.py). */
export function parseRideLayers(raw: unknown): RideLayers {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const kept = Object.entries(raw).flatMap(([id, value]): Array<[string, KeptLayers]> => {
    const layers = /^[a-z][a-z0-9-]{0,31}$/.test(id) ? layersOf(value) : null;
    return layers ? [[id, layers]] : [];
  });
  return Object.fromEntries(kept.slice(0, 32));
}

/** Signed out, what is kept here is this device's alone. */
let signedOut = false;

/**
 * One list kept on this device and in the account, with who listens. `pending`: the list the account last had, from a
 * change here until the account answers that it has it, so a page closed before the save, or a save that failed, is
 * merged at the next sign-in read, not lost (lib/accountSettings.ts signInLate).
 */
function shared<T extends object>(key: string, pendingKey: string, parse: (raw: unknown) => T) {
  let current: T | null = null;
  const none = parse(null);
  const listeners = new Set<() => void>();
  const now = (): T => (current ??= parse(readJson(local(), key)));
  const pending = (): T | null => {
    const raw = readJson(local(), pendingKey);
    return raw && typeof raw === "object" ? parse(raw) : null;
  };
  const put = (value: T) => {
    current = value;
    for (const listener of listeners) listener();
  };
  /** Read the device's again: after the account's settings are put on it, or another tab changed it. */
  const reload = () => put(parse(readJson(local(), key)));
  const onStorage = (event: StorageEvent) => {
    if (event.key === key) reload();
  };
  const subscribe = (listener: () => void) => {
    if (listeners.size === 0 && typeof window !== "undefined") window.addEventListener("storage", onStorage);
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
      if (listeners.size === 0 && typeof window !== "undefined") window.removeEventListener("storage", onStorage);
    };
  };
  return {
    now,
    pending,
    reload,
    /** Keep a new list on this device. */
    set: (value: T) => {
      if (!signedOut && !pending()) keep(local(), pendingKey, now());
      const next = parse(value);
      keep(local(), key, next);
      put(next);
    },
    /** The account has `value`: nothing pending, or, changed again since, only what came after it. */
    kept: (value: T = none) => {
      if (pending()) keep(local(), pendingKey, JSON.stringify(value) === JSON.stringify(now()) ? null : value);
    },
    useNow: () => useSyncExternalStore(subscribe, now, () => none),
  };
}

export const MAPS_PENDING_KEY = "routemaker.mapsPending";
export const RIDE_LAYERS_PENDING_KEY = "routemaker.rideLayersPending";
/** The rider's saved sets. */
export const maps = shared(MAPS_KEY, MAPS_PENDING_KEY, parseMaps);
/** The rider's own default layers by ride type. */
export const rideLayers = shared(RIDE_LAYERS_KEY, RIDE_LAYERS_PENDING_KEY, parseRideLayers);

/** The account has this document's. */
export function layersKept(doc: { maps?: MyMap[]; rideLayers?: RideLayers }): void {
  maps.kept(doc.maps);
  rideLayers.kept(doc.rideLayers);
}

/** The account's settings are on this device. */
export function reloadLayers(): void {
  maps.reload();
  rideLayers.reload();
}

/** The server answered signed out. */
export function layersSignedOut(): void {
  signedOut = true;
  for (const [kept, key] of [[maps, MAPS_PENDING_KEY], [rideLayers, RIDE_LAYERS_PENDING_KEY]] as const) if (kept.pending()) keep(local(), key, null);
}
