/** What Plan does to the rider's saved layers (lib/mapViews.ts): loaded with app/MyMaps.tsx, not with App. */
import { BUILT_IN, MINE, builtInLayers, sameLayers, viewName, type Layers, type MyMap, type RideLayers } from "./mapViews.ts";
import { newId, ownName, sameName } from "./ownRideTypes.ts";
import { PRESETS, presetLabel, presetSaid, type PresetId } from "./presets.ts";

/**
 * The defaults with these layers as a ride type's. Left out where they are ours. A bikeshare ride's leave the docks out:
 * there, their switch has a choice of its own.
 */
export function withRideLayers(rides: RideLayers, preset: PresetId, layers: Layers | null, bikeshare = false): RideLayers {
  const { [preset]: _was, ...others } = rides;
  if (!layers || sameLayers(layers, builtInLayers("standard", preset), bikeshare)) return others;
  const { docks, ...rest } = layers;
  return { ...others, [preset]: bikeshare ? rest : { ...rest, docks } };
}

/** The saved set of this name, any case. */
export const mapNamed = (list: readonly MyMap[], name: string): MyMap | undefined => list.find((map) => sameName(map.name, ownName(name)));

/** Whether a name is a view's own: a built-in one's, "My layers" or a ride type's, in English or the page's language. */
export function viewNameTaken(name: string): boolean {
  const own = ownName(name);
  const views = ([...BUILT_IN, MINE] as const).flatMap((id) => (id === "standard" ? [] : [viewName(id), id === MINE ? "My layers" : id]));
  return [...views, ...PRESETS.flatMap(({ id, label }) => [label, presetLabel(id), presetSaid(id)])].some((view) => sameName(view, own));
}

/** The list with these layers saved under a name: one of the same name replaced in its place, else added last. */
export function withMap(list: readonly MyMap[], name: string, layers: Layers, id: string = newId()): MyMap[] {
  const was = mapNamed(list, name);
  const map = { id: was?.id ?? id, name: ownName(name), layers: { ...layers } };
  return was ? list.map((one) => (one === was ? map : one)) : [...list, map];
}
