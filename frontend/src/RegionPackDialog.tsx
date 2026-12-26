// Settings' maps for no signal, the popout (RegionPackSetting.tsx opens it, loaded on first use).
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { haversineM, type Box, type LonLat } from "./lib/geo.ts";
import { Icon } from "./Icon.tsx";
import { RegionPackMap, drawnMaps, frameFor, framesOf, type Tap } from "./RegionPackMap.tsx";
import { SettingSelect } from "./SettingRow.tsx";
import { language, t } from "./lib/i18n.ts";
import { askPersist } from "./lib/offlineRouteStore.ts";
import { sizeText } from "./lib/offlineRoutes.ts";
import { RIDES_ID, RIDE_LIMITS_MB, readRideMaps, type RideMapsSetting } from "./lib/ridePool.ts";
import { rideSpot } from "./lib/ridePlaces.ts";
import {
  PACK_ALL_AREAS,
  PACK_ALL_HERE,
  PACK_CLOSE,
  PACK_CORRIDORS,
  PACK_DELETE,
  PACK_DELETE_ALL,
  PACK_DOWNLOAD,
  PACK_DOWNLOADING,
  PACK_FAILED,
  PACK_KEPT,
  ridesTaken,
  PACK_LABEL,
  PACK_NEAR_YOU,
  PACK_NOT_THERE,
  PACK_NO_LIST,
  PACK_NO_ROOM,
  PACK_OLDER_MAP,
  PACK_RIDES_ASKS,
  PACK_RIDES_AUTO,
  PACK_RIDES_LIMIT,
  PACK_RIDES_ON_WIFI,
  PACK_ON_PHONE,
  PACK_SHOW_ALL,
  PACK_TAP,
  PACK_UPDATE,
  PACK_WAITING,
  areaName,
  areasAt,
  browserConnection,
  bytesToGet,
  deleteName,
  downloadName,
  downloadPack,
  downloads,
  keptBytes,
  keptSquares,
  isPhone,
  limitText,
  mapDateText,
  middleOf,
  moreText,
  onDownloads,
  onPhoneText,
  progressText,
  removeAll,
  removePack,
  ridesText,
  setRideMaps,
  stalePacks,
  tapAgainText,
  updateAllText,
  updateName,
  updatesFor,
  type DownloadOutcome,
  type KeptPack,
  type PackInfo,
  type PackList,
  type PackStore,
} from "./lib/regionPack.ts";
import "./regionPackDialog.css";

/** A second tap this near the first, in pixels, is on the same spot; and one this near a map's edge is on it. */
const SAME_SPOT_PX = 24;

const OUTCOME_SAID: Record<DownloadOutcome, string> = {
  kept: PACK_KEPT,
  failed: PACK_FAILED,
  "no-room": PACK_NO_ROOM,
  cancelled: "",
};

interface Row {
  id: string;
  name: string;
  bytes: number;
}

/** The areas under a tap, or just beside it. */
function areasUnder(tap: Tap, maps: readonly (PackInfo | KeptPack)[]): string[] {
  for (const px of [0, SAME_SPOT_PX / 2, SAME_SPOT_PX]) {
    for (let i = 0; i < (px ? 8 : 1); i++) {
      const found = areasAt(tap.place(px * Math.cos((i * Math.PI) / 4), px * Math.sin((i * Math.PI) / 4)), maps);
      if (found.length) return found.map((map) => map.id);
    }
  }
  return [];
}

/**
 * The popout: the map is the picker (the owner, 2026-12-25: "See what you can do to make the UI for selecting these
 * intuitive"). It opens with the area round the rider's spot picked, so the usual case is one press of Download. A tap
 * picks the area whose middle is nearest it, and on the same spot again the next one there; the card under the map says
 * what it would add and holds its one button. Under that, what is on this phone, then the long routes and all the areas in
 * two closed lists with the same rows: the way in for a keyboard or a screen reader. A row's name shows it on the map,
 * which stays in view on a tall screen.
 *
 * A kept map that was rebuilt says "Older map" and has Update (the owner, 2026-12-20: "Is there a way to also allow for it
 * to remove from the cache or force a refresh?"); the one kept stays until the new one is in. Nothing moves under a finger in the
 * lists when something above them changes. An earlier server's whole packs work the same.
 */
export function RegionPackDialog({
  open,
  onClose,
  list,
  kept,
  onKept,
  fetcher = fetch,
  store,
  spot = rideSpot,
}: {
  open: boolean;
  onClose: () => void;
  /** The packs on offer: undefined while asked, null with no signal. */
  list: PackList | null | undefined;
  kept: KeptPack[];
  onKept: () => void;
  /** Where the packs come from and go: the network and IndexedDB, stand-ins in tests. */
  fetcher?: typeof fetch;
  store?: PackStore;
  /** Where the rider is, or the map's middle: read as the popout opens, never sent. */
  spot?: () => LonLat | null;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  /** Where the rider was as it opened. */
  const [here, setHere] = useState(() => spot());
  /** The map the rider picked; null: the area round them. */
  const [picked, setPicked] = useState<string | null>(null);
  /** The last tap on the map, and the areas there. */
  const [tapped, setTapped] = useState<{ x: number; y: number; ids: string[] } | null>(null);
  /** The part of the map shown; null: near the rider, or all where that is not wide. */
  const [frame, setFrame] = useState<Box | null>(null);
  const [groupsOpen, setGroupsOpen] = useState<ReadonlySet<string>>(new Set());
  /** Along your rides: whether planned rides' maps are added by themselves, and the limit. */
  const [rides, setRidesTo] = useState(readRideMaps);
  const [queue, setQueue] = useState(() => downloads());
  /** Why a map's last download did not come in, by its id: said in its row. */
  const [problems, setProblems] = useState<Readonly<Record<string, string>>>({});
  // For a screen reader: a download's start and its end. Empty at first, so each change is heard.
  const [said, setSaid] = useState("");
  // Where the focus goes when the button pressed goes away (`waits`: once a download is in); never left on the page behind
  // the popout.
  const refocus = useRef<{ to: string; waits: boolean } | null>(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!refocus.current || !dialog) return;
    const { to, waits } = refocus.current;
    const lost = !dialog.contains(document.activeElement);
    if (lost) (dialog.querySelector<HTMLElement>(`[data-focus="${CSS.escape(to)}"]`) ?? headingRef.current)?.focus({ preventScroll: true });
    if (lost || !waits) refocus.current = null;
  });

  // An update may have raised the limit (lib/ridePool.ts raiseLimit).
  useEffect(() => {
    const read = () => {
      setQueue(downloads());
      setRidesTo((was) => {
        const now = readRideMaps();
        return now.auto === was.auto && now.limitMb === was.limitMb ? was : now;
      });
    };
    return onDownloads(read);
  }, []);
  const spotRef = useRef(spot);
  spotRef.current = spot;
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setHere(spotRef.current());
      setPicked(null);
      setTapped(null);
      setFrame(null);
      setGroupsOpen(new Set());
      setProblems({});
      setSaid("");
      opener.current = document.activeElement;
      setQueue(downloads());
      setRidesTo(readRideMaps());
      dialog.showModal?.();
      // The heading, not the first button: Enter at once must never download or delete.
      headingRef.current?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
      if (opener.current instanceof HTMLElement && opener.current.isConnected)
        opener.current.focus();
    }
  }, [open]);

  // What is above the lists may grow or shrink while the rider is in them (a card's name, a map now kept): the lists stay
  // where they are on the screen.
  const listsRef = useRef<HTMLDivElement>(null);
  const inLists = useRef(false);
  const listsTop = useRef(0);
  useLayoutEffect(() => {
    const top = listsRef.current?.offsetTop ?? 0;
    if (inLists.current && listsTop.current && dialogRef.current) dialogRef.current.scrollTop += top - listsTop.current;
    listsTop.current = top;
  });

  const listed = new Map(list?.packs.map((p) => [p.id, p]) ?? []);
  const keptIds = new Set(kept.map((k) => k.id));
  const maps = useMemo(() => drawnMaps(list, kept), [list, kept]);
  const byId = new Map(maps.map((m) => [m.id, m]));
  // With no signal, the ones kept.
  const pickable: readonly (PackInfo | KeptPack)[] = list ? list.packs : list === null ? kept : [];
  const frames = useMemo(() => framesOf(maps, here), [maps, here]);
  const shownBox = frame ?? frames.near ?? frames.all;
  const home = here ? (areasAt(here, pickable)[0]?.id ?? null) : null;
  const pickedMap = byId.get(picked ?? "") ?? byId.get(home ?? "") ?? null;

  const rowOf = (m: PackInfo | KeptPack): Row => ({ id: m.id, name: areaName(m.id, m.name), bytes: m.bytes });
  const nameOf = (id: string) => rowOf(byId.get(id)!).name;
  // The nearest first.
  const nearFirst = (of: PackInfo[]) => {
    const miles = new Map(of.map((m) => [m.id, here ? haversineM(here, middleOf(m) ?? here) : 0]));
    return [...of].sort((a, b) => miles.get(a.id)! - miles.get(b.id)!).map(rowOf);
  };
  const corridors = nearFirst((list?.packs ?? []).filter((p) => p.kind === "corridor"));
  const areas = nearFirst((list?.packs ?? []).filter((p) => p.kind !== "corridor"));

  const busy = (id: string) => queue.active === id || queue.waiting.includes(id);
  const updates = (id: string) => (list && keptIds.has(id) ? updatesFor(id, kept, list) : []);
  const outdated = kept.filter((k) => updates(k.id).length > 0);
  const newerOnes = list ? stalePacks(kept, list) : [];
  const updatingAll = newerOnes.length > 0 && newerOnes.every((p) => busy(p.id));
  const keptShas = new Set([...keptSquares(kept).values()].map((square) => square.sha256));

  const get = (packs: PackInfo[], focusAfter: string | null = null) => {
    if (!list || !packs.length) return;
    refocus.current = focusAfter === null ? null : { to: focusAfter, waits: true };
    void askPersist();
    setProblems({});
    setSaid(PACK_DOWNLOADING);
    void Promise.all(packs.filter((p) => !busy(p.id)).map((p) => downloadPack(p, list, fetcher, store).then((outcome) => [p.id, outcome] as const))).then((outcomes) => {
      const failed = outcomes.filter(([, outcome]) => outcome !== "kept");
      // Not all in: the button pressed stays, with the focus.
      if (failed.length) refocus.current = null;
      onKept();
      setProblems(Object.fromEntries(failed.map(([id, outcome]) => [id, OUTCOME_SAID[outcome]])));
      setSaid(OUTCOME_SAID[failed[0]?.[1] ?? "kept"]);
    });
  };
  const dropped = (gone: Promise<void>) => {
    setProblems({});
    setSaid("");
    void gone.then(() => {
      // A row that goes with its map: the focus to its list's heading, where Enter deletes nothing more.
      refocus.current = { to: "*kept", waits: false };
      onKept();
    });
  };
  const setRides = (next: RideMapsSetting) => {
    setRidesTo(next);
    if (next.auto && !rides.auto) void askPersist();
    void setRideMaps(next, store).then(onKept);
  };
  const drop = (id: string) => dropped(removePack(id, store));
  const dropAll = () => dropped(removeAll(store));

  const tap = (at: Tap) => {
    if (tapped?.ids.length && Math.hypot(at.x - tapped.x, at.y - tapped.y) <= SAME_SPOT_PX) {
      const next = tapped.ids[(tapped.ids.indexOf(pickedMap?.id ?? "") + 1) % tapped.ids.length];
      setPicked(next);
      return;
    }
    const ids = areasUnder(at, pickable);
    setTapped({ x: at.x, y: at.y, ids });
    if (ids.length) setPicked(ids[0]);
  };
  const showOnMap = (id: string) => {
    setPicked(id);
    setTapped(null);
    if (shownBox) setFrame(frameFor(byId.get(id)!, shownBox, frames));
  };
  const reframe = (to: Box | null) => {
    setFrame(to);
    // A tap's place on the screen is now another place.
    setTapped(null);
  };
  const hint = () => {
    if (list === null) return PACK_NO_LIST;
    if (!list) return "";
    if (!tapped) return picked ? "" : PACK_TAP;
    if (!tapped.ids.length) return PACK_NOT_THERE;
    if (tapped.ids.length < 2) return "";
    return tapAgainText(nameOf(tapped.ids[(tapped.ids.indexOf(pickedMap?.id ?? "") + 1) % tapped.ids.length]));
  };

  /** What a map's row and the card say and offer. */
  const stateOf = (row: Row) => {
    const has = keptIds.has(row.id);
    const newer = updates(row.id);
    const jobs = newer.length ? newer.map((p) => p.id) : [row.id];
    const active = queue.active !== null && jobs.includes(queue.active);
    const problem = jobs.map((id) => problems[id]).find((text) => text);
    const squares = Object.values(listed.get(row.id)?.squares ?? {});
    // All of it here in other maps: nothing to download.
    const allHere = !has && squares.length > 0 && squares.every(([, sha256]) => keptShas.has(sha256));
    const line = (short: boolean) => {
      if (active) return queue.total ? progressText(queue.got, queue.total) : PACK_DOWNLOADING;
      if (jobs.some(busy)) return PACK_WAITING;
      if (problem) return problem;
      if (has && newer.length) return PACK_OLDER_MAP;
      if (row.id === RIDES_ID) return ridesText(ridesTaken(kept), rides.limitMb);
      if (has) return short ? sizeText(row.bytes) : `${PACK_ON_PHONE} · ${sizeText(row.bytes)}`;
      if (allHere) return PACK_ALL_HERE;
      const add = bytesToGet([listed.get(row.id)!], kept);
      return add < row.bytes ? moreText(sizeText(add)) : sizeText(row.bytes);
    };
    return { has, newer, busy: jobs.some(busy), allHere, line, progress: active && queue.total ? queue.got / queue.total : null };
  };
  type State = ReturnType<typeof stateOf>;

  const updateButton = (row: Row, state: State, look: string, focus: string) => (
    <button
      type="button"
      className={look}
      aria-label={updateName(row.name, sizeText(bytesToGet(state.newer, kept)))}
      // Marked unavailable, not disabled, so the focus stays on it.
      aria-disabled={state.busy}
      onClick={() => {
        if (!state.busy) get(state.newer, focus);
      }}
    >
      {PACK_UPDATE}
    </button>
  );
  // One button that changes between Download and Delete, so the focus stays on it.
  const mainButton = (row: Row, state: State, look: string, focus: string, lineId: string) => (
    <button
      type="button"
      className={state.has ? "secondary danger" : look}
      aria-label={state.has ? deleteName(row.name) : downloadName(row.name)}
      aria-describedby={lineId}
      aria-disabled={!state.has && state.busy}
      data-focus={focus}
      onClick={() => {
        if (state.has) drop(row.id);
        else if (!state.busy) get([listed.get(row.id)!]);
      }}
    >
      {state.has ? PACK_DELETE : PACK_DOWNLOAD}
    </button>
  );
  const bar = (state: State) =>
    state.progress !== null && (
      <span className="region-pack-bar" aria-hidden="true">
        <span style={{ width: `${(state.progress * 100).toFixed(1)}%` }} />
      </span>
    );
  const rows = (of: Row[], where: string, short = false) => (
    <ul className="region-pack-list">
      {of.map((row) => {
        const state = stateOf(row);
        const lineId = `${headingId}-${where}-${row.id.replace(/\W/g, "-")}`;
        const on = pickedMap?.id === row.id;
        return (
          <li key={row.id} className={on ? "region-pack-area on-map" : "region-pack-area"}>
            <button type="button" className="region-pack-words" aria-pressed={on} onClick={() => showOnMap(row.id)}>
              <strong>{row.name}</strong> <span id={lineId}>{state.line(short)}</span>
            </button>
            {state.newer.length > 0 && updateButton(row, state, "secondary", `${where}:${row.id}`)}
            {!state.allHere && mainButton(row, state, "secondary", `${where}:${row.id}`, lineId)}
            {bar(state)}
          </li>
        );
      })}
    </ul>
  );
  const group = (key: string, heading: string, of: Row[]) => {
    const isOpen = groupsOpen.has(key);
    return (
      of.length > 0 && (
        <>
          <h3 className="region-pack-group">
            <button
              type="button"
              aria-expanded={isOpen}
              aria-controls={`${headingId}-${key}`}
              onClick={() => setGroupsOpen(new Set(isOpen ? [...groupsOpen].filter((one) => one !== key) : [...groupsOpen, key]))}
            >
              {heading}
              <Icon name={isOpen ? "up" : "down"} size={22} />
            </button>
          </h3>
          <div id={`${headingId}-${key}`} hidden={!isOpen}>
            {isOpen && rows(of, key)}
          </div>
        </>
      )
    );
  };

  const card = () => {
    if (!pickedMap) return null;
    const row = rowOf(pickedMap);
    const state = stateOf(row);
    const lineId = `${headingId}-card`;
    return (
      <div className="region-pack-card">
        <p>
          <strong>{row.name}</strong>
          <span id={lineId}>{state.line(false)}</span>
        </p>
        {state.newer.length > 0 ? updateButton(row, state, "primary", "card") : !state.allHere && mainButton(row, state, "primary", "card", lineId)}
        {bar(state)}
      </div>
    );
  };
  const date = mapDateText(kept.map((k) => k.buildId).sort().at(-1) ?? "", language());
  const whole = shownBox === frames.all;
  // An earlier server's whole packs have no squares to add along a ride: the switch would do nothing.
  const addsAlone = !list || !!list.squares;
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog region-pack-dialog"
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClickCapture={(event) => {
        inLists.current = !!listsRef.current?.contains(event.target as Node);
      }}
    >
      {open && (
        <>
          <div className="region-pack-top">
            <div className="region-pack-title">
              <h2 id={headingId} ref={headingRef} tabIndex={-1}>
                {PACK_LABEL}
              </h2>
              <button type="button" className="secondary icon-button" aria-label={PACK_CLOSE} onClick={onClose}>
                <Icon name="x" />
              </button>
            </div>
            {(list !== null || shownBox) && <RegionPackMap maps={maps} kept={kept} picked={pickedMap} here={here} frame={shownBox} onTap={tap} />}
          </div>
          <div className="region-pack-under">
            <p>{hint()}</p>
            {(!whole || frames.near) && shownBox && (
              <button type="button" className="secondary" onClick={() => reframe(whole ? null : frames.all)}>
                {whole ? PACK_NEAR_YOU : PACK_SHOW_ALL}
              </button>
            )}
          </div>
          {card()}
          <p className="visually-hidden" role="status">
            {said}
          </p>
          {kept.length > 0 && (
            <section>
              <h3 data-focus="*kept" tabIndex={-1}>
                {onPhoneText(sizeText(keptBytes(kept)))}
              </h3>
              {date && <p className="region-pack-date">{date}</p>}
              {rows(kept.map((k) => rowOf(listed.get(k.id) ?? k)), "kept", true)}
              {kept.length > 1 && (
                <div className="region-pack-alls">
                  {outdated.length > 1 && (
                    <button
                      type="button"
                      className="primary"
                      aria-disabled={updatingAll}
                      onClick={() => {
                        // Each map, one after another (downloads wait their turn).
                        if (!updatingAll) get(newerOnes, "*kept");
                      }}
                    >
                      {updateAllText(sizeText(bytesToGet(newerOnes, kept)))}
                    </button>
                  )}
                  <button type="button" className="secondary danger" onClick={dropAll}>
                    {PACK_DELETE_ALL}
                  </button>
                </div>
              )}
            </section>
          )}
          {(addsAlone || keptIds.has(RIDES_ID)) && (
            <section className="region-pack-rides">
              {addsAlone && (
                <>
                  <div className="setting-row">
                    <button type="button" role="switch" className="switch" aria-checked={rides.auto} aria-labelledby={`${headingId}-auto`} aria-describedby={`${headingId}-auto-how`} onClick={() => setRides({ ...rides, auto: !rides.auto })}>
                      <span id={`${headingId}-auto`} className="switch-label">
                        {PACK_RIDES_AUTO}
                      </span>
                      <span className="switch-state" aria-hidden="true">
                        {rides.auto ? t("On") : t("Off")}
                      </span>
                    </button>
                  </div>
                  <p id={`${headingId}-auto-how`}>{isPhone() && !browserConnection()?.type ? PACK_RIDES_ASKS : PACK_RIDES_ON_WIFI}</p>
                </>
              )}
              {((addsAlone && rides.auto) || keptIds.has(RIDES_ID)) && (
                <div className="setting-row">
                  <SettingSelect label={PACK_RIDES_LIMIT} value={String(rides.limitMb)} options={RIDE_LIMITS_MB.map((mb) => [String(mb), limitText(mb)] as const)} onChange={(mb) => setRides({ ...rides, limitMb: Number(mb) })} />
                </div>
              )}
            </section>
          )}
          <div ref={listsRef}>
            {group("routes", PACK_CORRIDORS, corridors)}
            {group("areas", PACK_ALL_AREAS, areas)}
          </div>
        </>
      )}
    </dialog>
  );
}
