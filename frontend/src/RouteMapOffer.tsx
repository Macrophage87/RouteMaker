/**
 * On a planned route, above Start in Go and Plan: the maps for no signal along it, where the phone lacks squares it passes
 * through (the owner, 2026-12-25: "maybe offer to add on the squares that would cover most of a planned route before
 * starting"). One line, Add and Close; the squares join "Along your rides" (lib/ridePool.ts). Only for a route of
 * ROUTE_OFFER_MIN_MILES or more; not again for that ground once closed, nor at all once closed on ROUTE_OFFER_CLOSES
 * routes with none added. Not where they are added by themselves (addsRides). Never while riding or with no signal, and
 * Start never waits for it: a download under way goes on. Another route planned meanwhile has its own offer after it.
 *
 * role="status", so it is said politely; nothing takes the focus; each button is 44 px. On first use, as the rest of the
 * maps for no signal are, so the first load stays in its size budget.
 */
import { useEffect, useId, useMemo, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import { Icon } from "./Icon.tsx";
import { METRES_PER_MILE } from "./lib/format.ts";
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
  addRide,
  addsRides,
  bytesToGet,
  groundOf,
  noteRouteAnswer,
  onDownloads,
  packListOnce,
  PACK_ON_PHONE,
  progressText,
  rememberRouteAsked,
  rideSquares,
  routeAsked,
  routeOffersStopped,
  type PackStore,
} from "./lib/regionPack.ts";
import "./routeMapOffer.css";

const offerText = (size: string) => t("Map for no signal along this route: {size}", { size });
const ADD = t("Add");
export function RouteMapOffer({
  line,
  after,
  fetcher = fetch,
  store,
}: {
  line: readonly LonLat[];
  /** Start: the focus goes there when the line is closed. */
  after?: RefObject<HTMLElement | null>;
  fetcher?: typeof fetch;
  store?: PackStore;
}) {
  /** What is offered: the ground of the route it is for, and its size. */
  const [offer, setOffer] = useState<{ ground: string; bytes: number } | null>(null);
  const [state, setState] = useState<"" | "busy" | "kept" | "part" | "failed" | "no-room">("");
  /** How much of the route's squares the phone has, where the rides' limit left some out. */
  const [part, setPart] = useState("");
  const id = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => void (live.current = false);
  }, []);

  const busy = state === "busy";
  const quiet = useSyncExternalStore(onDownloads, () => addsRides());
  const ground = useMemo(() => groundOf(line), [line]);
  const groundRef = useRef(ground);
  groundRef.current = ground;
  /** Counts the downloads that ended over another route: its own offer is then worked out. */
  const [ended, setEnded] = useState(0);
  useEffect(() => {
    if (busy || navigator.onLine === false) return;
    if (quiet || pathLengthM(line) < ROUTE_OFFER_MIN_MILES * METRES_PER_MILE || routeOffersStopped()) {
      setOffer(null);
      return;
    }
    let current = true;
    void packListOnce(fetcher).then((list) => {
      if (!current) return;
      const { pack, gap } = list ? rideSquares(line, list) : { pack: null, gap: false };
      setOffer(pack && gap && !routeAsked(ground) ? { ground, bytes: bytesToGet([pack]) } : null);
      setState("");
    });
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per route drawn; the list is asked for once
  }, [line, quiet, ended]);

  // Drawn empty first and filled after: a live region added already holding its text is often not spoken.
  const [said, setSaid] = useState(false);
  const shown = offer?.ground === ground;
  useEffect(() => setSaid(shown), [shown]);
  if (!offer || !shown) return null;

  const add = async () => {
    setState("busy");
    noteRouteAnswer("add");
    void askPersist();
    const outcome = await addRide(line, fetcher, store).catch(() => "failed" as const);
    const list = outcome === "kept" ? await packListOnce(fetcher) : null;
    if (!live.current) return;
    if (groundRef.current !== offer.ground) {
      setOffer(null);
      setState("");
      setEnded((n) => n + 1);
      return;
    }
    if (outcome === "kept" && document.activeElement?.id === `${id}-add`) closeRef.current?.focus();
    if (outcome === "cancelled") setOffer(null);
    // "Kept" only where every square of it is here; else how much of it is.
    const has = list && rideSquares(line, list);
    const short = !!has && has.here < has.all;
    // A small square short still shows as short.
    if (short) setPart(`${PACK_ON_PHONE}: ${progressText(Math.max(0, Math.min(has.here, has.all - 1024 * 1024)), has.all)}`);
    setState(outcome === "cancelled" ? "" : short ? "part" : outcome);
  };
  const close = () => {
    if (state !== "kept" && state !== "part") rememberRouteAsked(offer.ground);
    if (state === "") noteRouteAnswer("close");
    setOffer(null);
    if (!busy) setState("");
    after?.current?.focus();
  };
  const text = state === "kept" ? PACK_KEPT : state === "part" ? part : state === "failed" ? PACK_FAILED : state === "no-room" ? PACK_NO_ROOM : offerText(sizeText(offer.bytes));
  return (
    <div className="route-map-offer">
      <p id={`${id}-text`} role="status">
        {said ? text : ""}
      </p>
      {state !== "kept" && state !== "part" && (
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
