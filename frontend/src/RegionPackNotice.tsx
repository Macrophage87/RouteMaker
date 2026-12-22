/**
 * Go and Plan's notice that a kept map for no signal is out of date, where it was not updated by itself (the owner,
 * 2026-12-20: "We should automatically update over wifi, or at least prompt for an update if out of date"): on mobile
 * data, a data saver, or an iPhone, which does not say what it is on (lib/regionPack.ts packUpdateWay). One line, Update
 * with the size, and Close, which keeps it away until the next map's build. Never in a ride: the planner is hidden then.
 *
 * Shown in the app's status bar's style (InstallableApp.tsx's new version ready); role="status", so it is said
 * politely; nothing takes the focus; each button is 44 px.
 */
import { useEffect, useId, useState, useSyncExternalStore } from "react";
import { Icon } from "./Icon.tsx";
import { sizeText } from "./lib/offlineRoutes.ts";
import { t } from "./lib/i18n.ts";
import {
  PACK_CLOSE,
  PACK_DOWNLOADING,
  PACK_FAILED,
  PACK_NO_ROOM,
  dismissPackOffer,
  onPackOffer,
  packOffer,
  takePackOffer,
  type PackStore,
} from "./lib/regionPack.ts";
import "./regionPackNotice.css";

const PACK_OUT_OF_DATE = t("Map for no signal is out of date");
const updateSizeText = (size: string) => t("Update ({size})", { size });

export function RegionPackNotice({ fetcher = fetch, store }: { fetcher?: typeof fetch; store?: PackStore }) {
  const offer = useSyncExternalStore(onPackOffer, packOffer);
  const [state, setState] = useState<"" | "busy" | "failed" | "no-room">("");
  const id = useId();
  // The status is drawn empty first and filled after: a live region added already holding its text is often not
  // spoken (styles.css .keep-said), and this one mounts with the offer.
  const [said, setSaid] = useState(false);
  useEffect(() => setSaid(offer !== null), [offer]);
  if (!offer) return null;
  const update = () => {
    setState("busy");
    void takePackOffer(offer, fetcher, store).then((outcomes) => {
      setState(outcomes.includes("no-room") ? "no-room" : outcomes.includes("failed") ? "failed" : "");
    });
  };
  const line = state === "failed" ? PACK_FAILED : state === "no-room" ? PACK_NO_ROOM : PACK_OUT_OF_DATE;
  return (
    <div className="app-status pack-offer-bar">
      <div className="app-update pack-offer" role="status">
        <p id={`${id}-text`}>{said ? line : ""}</p>
        {/* Kept while it downloads (aria-disabled, not removed), so the focus stays where the rider pressed. */}
        <button type="button" aria-describedby={`${id}-text`} aria-disabled={state === "busy" || undefined} onClick={state === "busy" ? undefined : update}>
          {state === "busy" ? PACK_DOWNLOADING : updateSizeText(sizeText(offer.bytes))}
        </button>
        <button type="button" className="secondary pack-offer-close" aria-label={PACK_CLOSE} onClick={dismissPackOffer}>
          <Icon name="x" />
        </button>
      </div>
    </div>
  );
}
