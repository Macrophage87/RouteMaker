/**
 * The Campsites layer's switch: Layers' one row, off by default, kept on this device. Apart from the layer itself
 * (lib/campsites.ts, app/CampsitesOverlay.ts), which is loaded only once it is on, so the first load has this alone.
 */
import { t } from "./i18n.ts";

export const CAMPSITES_TITLE = t("Campsites");
export const CAMPSITES_HINT = t("Hiker-biker sites and campgrounds. Tap a tent for details.");
export const CAMPSITES_UNAVAILABLE = t("Campsites are unavailable for now.");
export const CAMPSITES_PREF_KEY = "routemaker.campsitesLayer";

export function readCampsitesLayer(store: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): boolean {
  try {
    return store?.getItem(CAMPSITES_PREF_KEY) === "on";
  } catch {
    return false;
  }
}

export function saveCampsitesLayer(on: boolean, store: Pick<Storage, "setItem"> | undefined = globalThis.localStorage): void {
  try {
    store?.setItem(CAMPSITES_PREF_KEY, on ? "on" : "off");
  } catch {
    // Not kept: the switch still works for this visit.
  }
}
