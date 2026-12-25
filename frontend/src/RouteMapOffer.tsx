/**
 * On a planned route, above Start in Go and Plan: its own map for no signal, where the phone lacks squares it passes
 * through (the owner, 2026-12-25: "maybe offer to add on the squares that would cover most of a planned route before
 * starting"). One line, Add and Close; the route's map is then kept as any other, under its name in Settings' Maps for no
 * signal. Only for a route of ROUTE_OFFER_MIN_MILES or more; not again for that ground once closed or added, nor at all once
 * closed on ROUTE_OFFER_CLOSES routes with none added. Never while riding or with no signal, and Start never waits for it:
 * a download under way goes on.
 *
 * role="status", so it is said politely; nothing takes the focus; each button is 44 px. On first use, as the rest of the
 * maps for no signal are, so the first load stays in its size budget.
 */
import { useEffect, useId, useRef, useState, type RefObject } from "react";
import { Icon } from "./Icon.tsx";
import { METRES_PER_MILE, formatWholeMiles } from "./lib/format.ts";
import { pathLengthM, type LonLat } from "./lib/geo.ts";
import { t } from "./lib/i18n.ts";
import { askPersist } from "./lib/offlineRouteStore.ts";
import { sizeText } from "./lib/offlineRoutes.ts";
import {
  PACK_CLOSE,
  PACK_DOWNLOADING,
  PACK_FAILED,
  PACK_KEPT,
  PACK_NO_ROOM,
  ROUTE_OFFER_MIN_MILES,
  bytesToGet,
  downloadPack,
  noteRouteAnswer,
  packListOnce,
  rememberRouteAsked,
  routeAsked,
  routeMap,
  routeOffersStopped,
  type PackInfo,
  type PackStore,
} from "./lib/regionPack.ts";
import "./routeMapOffer.css";

const offerText = (size: string) => t("Map for no signal along this route: {size}", { size });
const ADD = t("Add");
const isCoordinates = (place: string) => /^-?[\d.]+\s*,\s*-?[\d.]+$/.test(place.trim());
/** "Route to Union Market", or "Your route, 24 mi" where its end has no name: never its coordinates. */
const routeName = (place: string | null, metres: number) =>
  place && !isCoordinates(place)
    ? t("Route to {place}", { place })
    : t("Your route, {distance}", { distance: formatWholeMiles(metres) });

export function RouteMapOffer({
  line,
  place,
  after,
  fetcher = fetch,
  store,
}: {
  line: readonly LonLat[];
  /** The name of where the route goes, for its map's; null where it has none. */
  place: string | null;
  /** Start: the focus goes there when the line is closed. */
  after?: RefObject<HTMLElement | null>;
  fetcher?: typeof fetch;
  store?: PackStore;
}) {
  const [offer, setOffer] = useState<PackInfo | null>(null);
  const [state, setState] = useState<"" | "busy" | "kept" | "failed" | "no-room">("");
  const id = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => void (live.current = false);
  }, []);

  const busy = state === "busy";
  const placeRef = useRef(place);
  placeRef.current = place;
  useEffect(() => {
    // The one being added stays shown until it is in, whatever the route does meanwhile.
    if (busy || navigator.onLine === false) return;
    const metres = pathLengthM(line);
    if (metres < ROUTE_OFFER_MIN_MILES * METRES_PER_MILE || routeOffersStopped()) {
      setOffer(null);
      return;
    }
    let current = true;
    void packListOnce(fetcher).then((list) => {
      if (!current) return;
      const map = list && routeMap(line, routeName(placeRef.current, metres), list);
      setOffer(map && !routeAsked(map.id) ? map : null);
      setState("");
    });
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per route drawn; the list is asked for once
  }, [line]);

  // Drawn empty first and filled after: a live region added already holding its text is often not spoken.
  const [said, setSaid] = useState(false);
  useEffect(() => setSaid(offer !== null), [offer]);
  if (!offer) return null;

  const add = async () => {
    setState("busy");
    noteRouteAnswer("add");
    void askPersist();
    // As the server has it now, where the list is old; the outcome is remembered whether this is still shown or not.
    const list = await packListOnce(fetcher, true);
    const map = list && (routeMap(line, offer.name, list) ?? offer);
    const outcome = map ? await downloadPack(map, list, fetcher, store) : "failed";
    if (outcome === "kept") rememberRouteAsked(offer.id);
    if (!live.current) return;
    if (outcome === "kept" && document.activeElement?.id === `${id}-add`) closeRef.current?.focus();
    if (outcome === "cancelled") setOffer(null);
    setState(outcome === "cancelled" ? "" : outcome);
  };
  const close = () => {
    rememberRouteAsked(offer.id);
    if (state === "") noteRouteAnswer("close");
    setOffer(null);
    if (!busy) setState("");
    after?.current?.focus();
  };
  const text = state === "kept" ? PACK_KEPT : state === "failed" ? PACK_FAILED : state === "no-room" ? PACK_NO_ROOM : offerText(sizeText(bytesToGet([offer])));
  return (
    <div className="route-map-offer">
      <p id={`${id}-text`} role="status">
        {said ? text : ""}
      </p>
      {state !== "kept" && (
        // Kept while it downloads (aria-disabled, not removed), so the focus stays where the rider pressed.
        <button type="button" id={`${id}-add`} className="secondary" aria-describedby={`${id}-text`} aria-disabled={busy || undefined} onClick={busy ? undefined : () => void add()}>
          {busy ? PACK_DOWNLOADING : ADD}
        </button>
      )}
      <button type="button" ref={closeRef} className="secondary icon-button" aria-label={PACK_CLOSE} onClick={close}>
        <Icon name="x" />
      </button>
    </div>
  );
}
