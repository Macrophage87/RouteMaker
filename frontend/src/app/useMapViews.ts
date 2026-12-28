/**
 * Runs the map views' rules (lib/mapViews.ts) over App's layer switches. App keeps each layer's state as before; this
 * watches it, so every way to change a layer counts, Ride's Topo lines included: a change nobody here asked for is the
 * rider's, and the view follows it.
 *
 * What a view turns on is not written over the rider's own kept switches (the "remember" of lib/topoLines.ts): the
 * water, climbs and topo ones, which the account keeps, are My layers', written only while My layers is chosen. So a view
 * picked on one device never changes My layers on another, and signing in saves nothing back.
 */
import { useEffect, useRef, useState } from "react";
import type { PresetId } from "../lib/presets.ts";
import { MINE, afterChange, keepView, maps, rideLayers, sameLayers, viewLayers, type Layers, type MyMap, type RideLayers, type ViewId, type ViewState } from "../lib/mapViews.ts";

export interface MapViews {
  chosen: ViewId;
  saved: readonly MyMap[];
  /** The rider's own default layers by ride type. */
  rides: RideLayers;
  /** Whether My layers exists yet. */
  mine: boolean;
  layers: Layers;
  /** The base ride type, and whether it is a bikeshare one. */
  preset: PresetId;
  bikeshare: boolean;
  pick: (id: ViewId) => void;
  /** The rider is picking this ride type, before it changes: not a link, Undo or the account setting one. */
  ridePicked: (preset: PresetId) => void;
  /** After the account's settings are on this device: a view keeps its layers, My layers takes the account's. */
  signedIn: (account: Partial<Layers>) => void;
}

/** `apply` sets the layers named; `remember` also keeps the ones the account does as the rider's own switches. */
export function useMapViews(start: ViewState, layers: Layers, preset: PresetId, bikeshare: boolean, apply: (next: Partial<Layers>, remember: boolean) => void): MapViews {
  const [state, setState] = useState<ViewState>(start);
  const saved = maps.useNow();
  const rides = rideLayers.useNow();
  const now = useRef({ state, layers, preset, apply });
  now.current = { state, layers, preset, apply };
  // The layers on their way: until the page has them all, what it shows is not the rider's change.
  const coming = useRef<Partial<Layers> | null>(null);
  const seen = useRef({ layers, preset });
  const picked = useRef<PresetId | null>(null);

  const keep = (next: ViewState) => {
    now.current.state = next;
    setState(next);
    keepView(next);
  };
  const put = (next: Partial<Layers>, remember = false) => {
    coming.current = sameLayers(now.current.layers, next) ? null : next;
    now.current.apply(next, remember);
  };
  const actions = useRef({
    pick: (id: ViewId) => {
      const next = viewLayers(id, now.current.state.mine, maps.now(), now.current.preset, rideLayers.now());
      if (!next) return;
      keep({ ...now.current.state, chosen: id });
      put(next, id === MINE);
    },
    ridePicked: (to: PresetId) => {
      if (to !== now.current.preset) picked.current = to;
    },
    signedIn: (account: Partial<Layers>) => {
      const { chosen, mine } = now.current.state;
      if (chosen === MINE) keep({ chosen, mine: { ...mine, ...account } });
      const next = viewLayers(chosen, now.current.state.mine, maps.now(), now.current.preset, rideLayers.now());
      if (next) put(next);
    },
  });

  useEffect(() => keepView(now.current.state), []);
  useEffect(() => {
    const was = seen.current;
    seen.current = { layers, preset };
    const ours = coming.current !== null;
    if (coming.current && sameLayers(layers, coming.current)) coming.current = null;
    if (was.preset !== preset) {
      // A new ride type, however it came (a link, Undo, the account): the ride type's button follows it, any other view
      // stays. One the rider picks takes them off My layers too (kept, one tap away), and off any view where they saved
      // a default for it.
      const toRide = picked.current === preset && (state.chosen === MINE || rides[preset] !== undefined);
      picked.current = null;
      if (toRide) keep({ ...state, chosen: "standard" });
      const { chosen } = now.current.state;
      const next = chosen === MINE ? null : viewLayers(chosen, null, saved, preset, rides);
      if (next) put(next);
      return;
    }
    if (ours || sameLayers(layers, was.layers)) return;
    const next = afterChange(layers, state, saved, preset, bikeshare, rides);
    if (next.chosen === state.chosen && next.chosen !== MINE) return;
    keep(next);
    if (next.chosen === MINE) put(layers, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only a layer or the ride type changing
  }, [...Object.values(layers), preset]);
  // The chosen saved set deleted (here, or on another device): back to My layers as it was, or, with none, these layers
  // become it. Not kept as the rider's own switches: nobody here pressed one, and the account would take them.
  useEffect(() => {
    if (!state.chosen.startsWith(":") || viewLayers(state.chosen, null, saved, preset)) return;
    const mine = state.mine ?? layers;
    keep({ chosen: MINE, mine });
    put(viewLayers(MINE, mine, saved, preset)!);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only the list or the choice changing
  }, [saved, state.chosen]);

  return { chosen: state.chosen, saved, rides, mine: state.mine !== null, layers, preset, bikeshare, ...actions.current };
}
