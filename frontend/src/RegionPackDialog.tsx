// Settings' maps for no signal, the popout (RegionPackSetting.tsx opens it, loaded on first use).
import { useEffect, useId, useRef, useState } from "react";
import type { LonLat } from "./lib/geo.ts";
import { Icon } from "./Icon.tsx";
import { language } from "./lib/i18n.ts";
import { askPersist } from "./lib/offlineRouteStore.ts";
import { sizeText } from "./lib/offlineRoutes.ts";
import { rideSpot } from "./lib/ridePlaces.ts";
import {
  PACK_ALL_HERE,
  PACK_CLOSE,
  PACK_CORRIDORS,
  PACK_DELETE,
  PACK_DELETE_ALL,
  PACK_DOWNLOAD,
  PACK_DOWNLOADING,
  PACK_FAILED,
  PACK_HERE,
  PACK_KEPT,
  PACK_LABEL,
  PACK_MAP_LABEL,
  PACK_MORE_AREAS,
  PACK_NO_LIST,
  PACK_NO_ROOM,
  PACK_NONE_KEPT,
  PACK_OLDER_MAP,
  PACK_ON_PHONE,
  PACK_UPDATE,
  PACK_WAITING,
  areaName,
  bytesToGet,
  deleteName,
  downloadName,
  downloadPack,
  downloads,
  keptBytes,
  mapDateText,
  mapHolds,
  moreText,
  onDownloads,
  onPhoneText,
  removeAll,
  removePack,
  squaresArea,
  stalePacks,
  storedAreas,
  updateAllText,
  updateName,
  updatesFor,
  type DownloadOutcome,
  type KeptPack,
  type PackArea,
  type PackInfo,
  type PackList,
  type PackStore,
} from "./lib/regionPack.ts";

/** At most this many maps are listed first as covering where the rider is. Our default. */
const HERE_ROWS = 5;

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

/**
 * The popout: what is on this phone, a small map of it, and the maps to download or delete. Those kept come first, then
 * those that cover where the rider is (or the map's middle), then the long routes, then the rest behind More areas; the
 * order stands while it is open, so a button never moves from under a finger or the focus. Maps may overlap: each says
 * what it would add ("31 MB more"). A kept map that was rebuilt says "older map" and has Update beside its Delete (the
 * owner, 2026-12-20: "Is there a way to also allow for it to remove from the cache or force a refresh?"), and Update all
 * while any is; the one kept stays until the new one is in. The map of areas shows the kept ground and the row pressed or
 * focused. An earlier server's whole packs are listed in one group.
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
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  // As it opened: what was kept, and where the rider was.
  const [first, setFirst] = useState(() => ({ kept: new Set(kept.map((k) => k.id)), here: spot() }));
  const [moreOpen, setMoreOpen] = useState(false);
  const [onMap, setOnMap] = useState<string | null>(null);
  const [queue, setQueue] = useState(() => downloads());
  // Empty at first, so a screen reader hears each change of the live line.
  const [said, setSaid] = useState("");
  // Where the focus goes when the button pressed goes away once its downloads are in (a row's Update, or Update all): that area's Delete, or Delete all; never left on the page behind the popout.
  const refocus = useRef<string | null>(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!refocus.current || !dialog || dialog.contains(document.activeElement)) return;
    // Where that one is missing too (nothing to update): Delete all, else Close.
    const target = [refocus.current, "*all", "*close"]
      .map((key) => dialog.querySelector<HTMLElement>(`[data-focus="${CSS.escape(key)}"]`))
      .find((el) => el);
    target?.focus();
    refocus.current = null;
  });

  useEffect(() => onDownloads(() => setQueue(downloads())), []);
  const openedAs = useRef({ kept, spot });
  openedAs.current = { kept, spot };
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setFirst({ kept: new Set(openedAs.current.kept.map((k) => k.id)), here: openedAs.current.spot() });
      setMoreOpen(false);
      setOnMap(null);
      opener.current = document.activeElement;
      setQueue(downloads());
      dialog.showModal?.();
      // The heading, not the first row's button: Enter at once must never delete a kept area.
      dialog.querySelector<HTMLElement>("h2")?.focus();
    } else if (!open && dialog.open) {
      dialog.close();
      if (opener.current instanceof HTMLElement && opener.current.isConnected)
        opener.current.focus();
    }
  }, [open]);

  // The maps: as listed, then any kept that are not (a route's own, one from an earlier map); with no signal, the ones kept.
  const listed = new Map(list?.packs.map((p) => [p.id, p]) ?? []);
  const rows: Row[] = [
    ...(list?.packs ?? []).map((p) => ({ id: p.id, name: areaName(p.id, p.name), bytes: p.bytes })),
    ...kept.filter((k) => !listed.has(k.id)).map((k) => ({ id: k.id, name: areaName(k.id, k.name), bytes: k.bytes })),
  ];
  const keptRows = rows.filter((r) => first.kept.has(r.id) || !listed.has(r.id));
  const others = rows.filter((r) => !keptRows.includes(r));
  const hereRows = list?.squares && first.here ? others.filter((r) => mapHolds(listed.get(r.id)!, first.here!)).slice(0, HERE_ROWS) : [];
  const corridors = others.filter((r) => listed.get(r.id)?.kind === "corridor" && !hereRows.includes(r));
  const rest = others.filter((r) => !hereRows.includes(r) && !corridors.includes(r));
  // Behind More areas only where something is before it; an earlier server's few packs never are.
  const folded = !!list?.squares && hereRows.length > 0;
  const busy = (id: string) =>
    queue.active === id || queue.waiting.includes(id);
  const keptIds = new Set(kept.map((k) => k.id));
  // While a kept map is of an older one, the first button brings them all up to date.
  const outdated = list ? stalePacks(kept, list) : [];
  const updatingAll = outdated.length > 0 && outdated.every((p) => busy(p.id));
  const updates = (id: string) => (list ? updatesFor(id, kept, list) : []);

  const get = (packs: PackInfo[], focusAfter: string | null = null) => {
    refocus.current = focusAfter;
    if (!list || !packs.length) {
      setSaid(PACK_NO_LIST);
      return;
    }
    void askPersist();
    setSaid(PACK_DOWNLOADING);
    void Promise.all(packs.filter((p) => !busy(p.id)).map((p) => downloadPack(p, list, fetcher, store))).then((outcomes) => {
      // Not all in: the button pressed stays, with the focus.
      if (outcomes.some((o) => o !== "kept")) refocus.current = null;
      onKept();
      setSaid(OUTCOME_SAID[outcomes.find((o) => o !== "kept") ?? "kept"]);
    });
  };
  const drop = (id: string) => {
    // A row that goes with its pack (one kept from an earlier map): the focus to Delete all or Close, never the page.
    if (!listed.has(id)) refocus.current = "*all";
    void removePack(id, store).then(onKept);
    setSaid("");
  };
  const dropAll = () => {
    refocus.current = "*all";
    void removeAll(store).then(onKept);
    setSaid("");
  };

  const date = kept.length
    ? mapDateText(
        kept
          .map((k) => k.buildId)
          .sort()
          .at(-1) ?? "",
        language(),
      )
    : "";

  const sizeLine = (row: Row, has: boolean, older: boolean) => {
    if (queue.active === row.id) return PACK_DOWNLOADING;
    if (queue.waiting.includes(row.id)) return PACK_WAITING;
    if (has) return older ? PACK_OLDER_MAP : `${PACK_ON_PHONE} · ${sizeText(row.bytes)}`;
    const add = bytesToGet([listed.get(row.id)!], kept);
    return add === 0 ? PACK_ALL_HERE : add < row.bytes ? moreText(sizeText(add)) : sizeText(row.bytes);
  };
  const rowOf = (row: Row) => {
    const has = keptIds.has(row.id);
    const newer = has ? updates(row.id) : [];
    const updating = newer.length > 0 && newer.every((p) => busy(p.id));
    const hintId = `${headingId}-${row.id.replace(/\W/g, "-")}`;
    return (
      // Pressed anywhere, or its button focused: shown on the map above.
      <li key={row.id} className={onMap === row.id ? "region-pack-area on-map" : "region-pack-area"} onClick={() => setOnMap(row.id)} onFocus={() => setOnMap(row.id)}>
        <span className="region-pack-words">
          <strong>{row.name}</strong>
          <span className="hint" id={hintId}>
            {sizeLine(row, has, newer.length > 0)}
          </span>
        </span>
        {newer.length > 0 && (
          <button
            type="button"
            className="secondary"
            aria-label={updateName(row.name, sizeText(bytesToGet(newer, kept)))}
            aria-disabled={updating}
            onClick={() => {
              if (!updating) get(newer, newer[0].id);
            }}
          >
            {PACK_UPDATE}
          </button>
        )}
        {(has || listed.has(row.id)) && (
          // One button that changes between Download and Delete (and is only marked unavailable while this
          // map downloads), so the focus stays on it.
          <button
            type="button"
            className={has ? "secondary danger" : "secondary"}
            aria-label={has ? deleteName(row.name) : downloadName(row.name)}
            aria-describedby={hintId}
            aria-disabled={!has && busy(row.id)}
            data-focus={row.id}
            onClick={() => {
              if (has) drop(row.id);
              else if (!busy(row.id)) get(list?.packs.filter((p) => p.id === row.id) ?? []);
            }}
          >
            {has ? PACK_DELETE : PACK_DOWNLOAD}
          </button>
        )}
      </li>
    );
  };
  const group = (heading: string, of: Row[]) =>
    of.length > 0 && (
      <>
        {heading && <h3 className="region-pack-group">{heading}</h3>}
        <ul className="region-pack-list">{of.map(rowOf)}</ul>
      </>
    );
  return (
    <dialog
      ref={dialogRef}
      className="ask-dialog region-pack-dialog"
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      {open && (
        <>
          <h2 id={headingId} tabIndex={-1}>
            {PACK_LABEL}
          </h2>
          <p className="region-pack-onphone">
            <strong>
              {kept.length
                ? onPhoneText(sizeText(keptBytes(kept)))
                : PACK_NONE_KEPT}
            </strong>
            {date && (
              <>
                <br />
                {date}
              </>
            )}
          </p>
          <AreaMap list={list ?? null} kept={kept} shown={onMap} here={first.here} />
          {group(list ? PACK_ON_PHONE : "", keptRows)}
          {group(PACK_HERE, hereRows)}
          {group(PACK_CORRIDORS, corridors)}
          {rest.length > 0 && folded && (
            <button type="button" className="secondary region-pack-more" aria-expanded={moreOpen} aria-controls={`${headingId}-more`} onClick={() => setMoreOpen(!moreOpen)}>
              {PACK_MORE_AREAS}
              <Icon name={moreOpen ? "up" : "down"} size={22} />
            </button>
          )}
          <div id={`${headingId}-more`} hidden={folded && !moreOpen}>
            {group(!folded && keptRows.length + corridors.length > 0 ? PACK_MORE_AREAS : "", rest)}
          </div>
          <p className="hint region-pack-status" role="status">
            {said || (list === null ? PACK_NO_LIST : "")}
          </p>
          <div className="closure-choices">
            {outdated.length > 0 && (
              <button
                type="button"
                className="primary"
                // Marked unavailable, not disabled, so the focus stays on it once it starts.
                aria-disabled={updatingAll}
                onClick={() => {
                  // Each map, one after another (downloads wait their turn).
                  if (!updatingAll) get(outdated, "*all");
                }}
              >
                {updatingAll ? PACK_DOWNLOADING : updateAllText(sizeText(bytesToGet(outdated, kept)))}
              </button>
            )}
            {kept.length > 0 && (
              <button
                type="button"
                className="secondary danger"
                data-focus="*all"
                onClick={dropAll}
              >
                {PACK_DELETE_ALL}
              </button>
            )}
            <button type="button" className="secondary" data-focus="*close" onClick={onClose}>
              {PACK_CLOSE}
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}

// Towns for finding one's way on the map: names on every map, so not translated; one whose name would lie on an earlier
// one's is left out, so a wide map has the larger towns only.
const TOWNS: readonly [string, number, number][] = [
  ["Washington", -77.037, 38.907],
  ["New York", -74.006, 40.713],
  ["Boston", -71.059, 42.36],
  ["Pittsburgh", -79.996, 40.44],
  ["Richmond", -77.436, 37.541],
  ["Philadelphia", -75.165, 39.953],
  ["Buffalo", -78.878, 42.886],
  ["Portland", -70.257, 43.661],
  ["Baltimore", -76.612, 39.29],
  ["Roanoke", -79.941, 37.271],
  ["Norfolk", -76.286, 36.851],
  ["Albany", -73.756, 42.653],
  ["Charleston", -81.633, 38.35],
  ["Cumberland", -78.763, 39.652],
  ["Burlington", -73.212, 44.476],
  ["Bangor", -68.777, 44.801],
  ["Frederick", -77.41, 39.414],
  ["Charlottesville", -78.477, 38.03],
  ["Annapolis", -76.492, 38.978],
  ["Fredericksburg", -77.461, 38.303],
  ["Leesburg", -77.564, 39.116],
];

/**
 * A small map (Stephen, 2026-11-15: "Perhaps show a map of what covers what"): the ground there is a map for, the ground
 * on this phone darker, the row pressed or focused outlined, and where the rider is; with a few towns, and drawn from the
 * maps' squares, so it shows with no signal too. Maps overlap, so none has a color or number of its own. One far off
 * (Southwest Florida) is not drawn.
 */
function AreaMap({ list, kept, shown, here }: { list: PackList | null; kept: readonly KeptPack[]; shown: string | null; here: LonLat | null }) {
  const old = list?.squares && !kept.some((k) => !k.squares) ? null : storedAreas();
  const areaOf = (map: PackInfo | KeptPack | undefined): PackArea | null => {
    const listed = map && list?.packs.find((p) => p.id === map.id);
    const area = !map ? null : map.squares ? squaresArea(Object.keys(map.squares)) : ((map as PackInfo).area ?? old?.areas[map.id] ?? null);
    return area && !(listed?.area?.far ?? area.far) ? area : null;
  };
  const shapes = (maps: readonly (PackInfo | KeptPack)[]) => {
    const drawn = maps.filter((map) => areaOf(map));
    const squares = new Set(drawn.flatMap((map) => Object.keys(map.squares ?? {})));
    return [...squaresArea(squares).shape, ...drawn.filter((map) => !map.squares).flatMap((map) => areaOf(map)!.shape)];
  };
  const onPhone = shapes(kept);
  const all = [...shapes(list?.packs ?? []), ...onPhone];
  const points = all.flatMap((polygon) => polygon[0]);
  if (!points.length) return null;
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const [w, s, e, n] = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  const k = Math.cos((((s + n) / 2) * Math.PI) / 180);
  const W = 320;
  const scale = W / ((e - w) * k);
  const H = Math.round((n - s) * scale);
  const xy = ([lon, lat]: readonly [number, number]) => [(lon - w) * k * scale, (n - lat) * scale] as const;
  const path = (shape: readonly LonLat[][][]) =>
    shape.map((polygon) => polygon.map((ring) => `M${ring.map((p) => xy(p).map((v) => v.toFixed(1)).join(",")).join("L")}Z`).join("")).join("");
  const row = areaOf(list?.packs.find((p) => p.id === shown) ?? kept.find((one) => one.id === shown));
  const inside = ([lon, lat]: readonly [number, number]) => lon > w && lon < e && lat > s && lat < n;
  const named: { x: number; y: number; from: number; to: number; left: boolean; name: string }[] = [];
  for (const [name, lon, lat] of TOWNS) {
    if (!inside([lon, lat])) continue;
    const [x, y] = xy([lon, lat]);
    // A town near the right edge has its name on its left.
    const left = x > W - 80;
    const wide = name.length * 5.5 + 8;
    const town = { x, y, from: left ? x - wide : x - 4, to: left ? x + 4 : x + wide, left, name };
    if (!named.some((other) => Math.abs(other.y - y) < 12 && other.from < town.to && town.from < other.to)) named.push(town);
  }
  return (
    <svg className="region-pack-map" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={PACK_MAP_LABEL}>
      {/* Its edge alone: the outline, then its inside painted over. */}
      {row && <path d={path(row.shape)} className="shown" />}
      {row && <path d={path(row.shape)} className="shown-inside" />}
      <path d={path(all)} className="ground" />
      <path d={path(onPhone)} className="kept" />
      {named.map(({ x, y, left, name }) => (
        <g key={name} className="region-pack-town" aria-hidden="true">
          <circle cx={x} cy={y} r="2.5" />
          <text x={left ? x - 4 : x + 4} y={y + 4} textAnchor={left ? "end" : "start"}>
            {name}
          </text>
        </g>
      ))}
      {here && inside(here) && <circle className="region-pack-here" cx={xy(here)[0]} cy={xy(here)[1]} r="5" />}
    </svg>
  );
}
