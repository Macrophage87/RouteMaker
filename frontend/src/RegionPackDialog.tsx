// Settings' maps for no signal, the popout (RegionPackSetting.tsx opens it, loaded on first use).
import { useEffect, useId, useRef, useState } from "react";
import { language } from "./lib/i18n.ts";
import { askPersist } from "./lib/offlineRouteStore.ts";
import { sizeText } from "./lib/offlineRoutes.ts";
import {
  PACK_CLOSE,
  PACK_DELETE,
  PACK_DELETE_ALL,
  PACK_DOWNLOAD,
  PACK_DOWNLOADING,
  PACK_FAILED,
  PACK_KEPT,
  PACK_LABEL,
  PACK_MAP_LABEL,
  PACK_NO_LIST,
  PACK_NO_ROOM,
  PACK_NONE_KEPT,
  PACK_OLDER_MAP,
  PACK_ON_PHONE,
  PACK_UPDATE,
  PACK_WAITING,
  areaName,
  covers,
  deleteName,
  downloadAllText,
  downloadName,
  downloadPack,
  downloads,
  mapDateText,
  onDownloads,
  onPhoneText,
  removeAll,
  removePack,
  stalePacks,
  storedAreas,
  updateAllText,
  updateName,
  updatesFor,
  type Areas,
  type DownloadOutcome,
  type KeptPack,
  type PackInfo,
  type PackList,
  type PackStore,
} from "./lib/regionPack.ts";

const totalBytes = (packs: readonly { bytes: number }[]) => packs.reduce((sum, k) => sum + k.bytes, 0);

const OUTCOME_SAID: Record<DownloadOutcome, string> = {
  kept: PACK_KEPT,
  failed: PACK_FAILED,
  "no-room": PACK_NO_ROOM,
  cancelled: "",
};

/**
 * The popout: what is on this phone, the map of the areas, each area's Download or Delete, and all of them at once (each
 * area, one after another). A kept area whose map was rebuilt says "older map" and has Update beside its Delete (the
 * owner, 2026-12-20: "Is there a way to also allow for it to remove from the cache or force a refresh?"), and while any
 * is, the first button is Update all in place of Download all; the one kept stays until the new one is in. The areas on the map are numbered as their rows; one far off it (Southwest Florida) is
 * listed with no number, as is a pack kept from an earlier map until the packs that stand for it are in.
 */
export function RegionPackDialog({
  open,
  onClose,
  list,
  kept,
  onKept,
  fetcher = fetch,
  store,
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
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  const [queue, setQueue] = useState(() => downloads());
  // Empty at first, so a screen reader hears each change of the live line.
  const [said, setSaid] = useState("");
  // Where the focus goes when the button pressed goes away once its downloads are in (a row's Update, Update all or
  // Download all with nothing left): that area's Delete, or Delete all; never left on the page behind the popout.
  const refocus = useRef<string | null>(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!refocus.current || !dialog || dialog.contains(document.activeElement)) return;
    // Where that one is missing too (with no signal there is no Download all or Update all): Delete all, else Close.
    const target = [refocus.current, "*all", "*close"]
      .map((key) => dialog.querySelector<HTMLElement>(`[data-focus="${CSS.escape(key)}"]`))
      .find((el) => el);
    target?.focus();
    refocus.current = null;
  });

  useEffect(() => onDownloads(() => setQueue(downloads())), []);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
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

  // The areas: as listed, then any kept from an earlier map; with no signal, the ones kept.
  const listed = new Set(list?.packs.map((p) => p.id) ?? []);
  const rows = [
    ...(list?.packs ?? []).map((p) => ({ id: p.id, name: areaName(p.id, p.name), bytes: p.bytes })),
    ...kept.filter((k) => !listed.has(k.id)).map((k) => ({ id: k.id, name: areaName(k.id, k.name), bytes: k.bytes })),
  ];
  const areas: Areas | null = list ? areasOf(list) : storedAreas();
  // Numbered: the areas drawn on the map, in the rows' order.
  const drawn = rows.filter((r) => areas?.areas[r.id] && !areas.areas[r.id].far && !areas.areas[r.id].old).map((r) => r.id);
  const number = (id: string) => drawn.indexOf(id) + 1;
  const busy = (id: string) =>
    queue.active === id || queue.waiting.includes(id);
  const keptIds = new Set(kept.map((k) => k.id));
  const missing = (list?.packs ?? []).filter((p) => !keptIds.has(p.id));
  // While a kept area is of an older map, the first button brings them all up to date; Download all comes after.
  const outdated = list ? stalePacks(kept, list) : [];
  const bulk = outdated.length ? outdated : missing;
  const bulkBusy = bulk.length > 0 && bulk.every((p) => busy(p.id));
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
    // A row that goes with its pack (one kept from an earlier map): the focus to the first button, never the page.
    if (!listed.has(id)) refocus.current = "*bulk";
    void removePack(id, store).then(onKept);
    setSaid("");
  };
  const dropAll = () => {
    refocus.current = "*bulk";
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
                ? onPhoneText(sizeText(totalBytes(kept)))
                : PACK_NONE_KEPT}
            </strong>
            {date && (
              <>
                <br />
                {date}
              </>
            )}
          </p>
          {areas && (
            <AreaMap areas={areas} order={drawn} kept={keptIds} />
          )}
          <ol className="region-pack-list">
            {rows.map((row) => {
              const has = keptIds.has(row.id);
              const n = number(row.id);
              const newer = has ? updates(row.id) : [];
              const updating = newer.length > 0 && newer.every((p) => busy(p.id));
              return (
                <li key={row.id} className="region-pack-area">
                  <span
                    className={n ? `region-pack-badge area-${n}` : "region-pack-badge"}
                    aria-hidden="true"
                  >
                    {n || ""}
                  </span>
                  <span className="region-pack-words">
                    <strong>{row.name}</strong>
                    <span className="hint">
                      {queue.active === row.id
                          ? PACK_DOWNLOADING
                          : queue.waiting.includes(row.id)
                            ? PACK_WAITING
                            : has
                              ? newer.length ? PACK_OLDER_MAP : `${PACK_ON_PHONE} · ${sizeText(row.bytes)}`
                              : sizeText(row.bytes)}
                    </span>
                  </span>
                  {newer.length > 0 && (
                    <button
                      type="button"
                      className="secondary"
                      aria-label={updateName(row.name, sizeText(totalBytes(newer)))}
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
                    // area downloads), so the focus stays on it.
                    <button
                      type="button"
                      className={has ? "secondary danger" : "secondary"}
                      aria-label={
                        has ? deleteName(row.name) : downloadName(row.name)
                      }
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
            })}
          </ol>
          <p className="hint region-pack-status" role="status">
            {said || (list === null ? PACK_NO_LIST : "")}
          </p>
          <div className="closure-choices">
            {bulk.length > 0 && (
              <button
                type="button"
                className="primary"
                data-focus="*bulk"
                // Marked unavailable, not disabled, so the focus stays on it once it starts.
                aria-disabled={bulkBusy}
                onClick={() => {
                  // Each area, one after another (downloads wait their turn).
                  if (!bulkBusy) get(bulk, "*all");
                }}
              >
                {bulkBusy
                  ? PACK_DOWNLOADING
                  : (outdated.length ? updateAllText : downloadAllText)(sizeText(totalBytes(bulk)))}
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

function areasOf(list: PackList): Areas | null {
  const areas: Areas["areas"] = {};
  for (const p of list.packs) if (p.area) areas[p.id] = p.area;
  return Object.keys(areas).length ? { box: list.box, areas } : null;
}

// Towns for finding one's way on the map: names on every map, so not translated. The second set only on a map of the
// home box alone, where there is room for them.
const TOWNS: readonly [string, number, number][] = [
  ["Washington", -77.037, 38.907],
  ["Baltimore", -76.612, 39.29],
  ["Frederick", -77.41, 39.414],
  ["Pittsburgh", -79.996, 40.44],
  ["Cumberland", -78.763, 39.652],
  ["Richmond", -77.436, 37.541],
  ["Charlottesville", -78.477, 38.03],
  ["Harrisonburg", -78.869, 38.45],
];
const NEAR_TOWNS: readonly [string, number, number][] = [
  ["Annapolis", -76.492, 38.978],
  ["Leesburg", -77.564, 39.116],
  ["Fredericksburg", -77.461, 38.303],
  ["Martinsburg", -77.964, 39.456],
  ["Waldorf", -76.939, 38.624],
];

/**
 * The areas on a small map (Stephen, 2026-11-15: "Perhaps show a map of what covers what"), numbered as their rows are,
 * the kept ones filled darker; drawn from the areas' shapes with a few towns, so it shows with no signal too, and framed
 * to hold every area drawn (DC to Pittsburgh and Richmond, where those are served).
 */
function AreaMap({
  areas,
  order,
  kept,
}: {
  areas: Areas;
  order: string[];
  kept: ReadonlySet<string>;
}) {
  const shown = order.filter((id) => areas.areas[id]).map((id) => [id, areas.areas[id]] as const);
  const points = shown.flatMap(([, a]) => a.shape.flatMap((polygon) => polygon[0]));
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const [w, s, e, n] = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  if (![w, s, e, n].every(Number.isFinite)) return null;
  const k = Math.cos((((s + n) / 2) * Math.PI) / 180);
  const W = 320;
  const scale = W / ((e - w) * k);
  const H = Math.round((n - s) * scale);
  const xy = ([lon, lat]: readonly [number, number]) =>
    [((lon - w) * k * scale).toFixed(1), ((n - lat) * scale).toFixed(1)].join(
      ",",
    );
  const path = (shape: readonly (readonly (readonly [number, number])[])[][]) =>
    shape.map((polygon) => polygon.map((ring) => `M${ring.map(xy).join("L")}Z`).join("")).join("");
  const number = (id: string) => order.indexOf(id) + 1;
  // A map wider than about two degrees (the joined areas) has room only for the larger towns.
  const towns = ((e - w) * k < 2.5 ? [...TOWNS, ...NEAR_TOWNS] : TOWNS).filter(
    ([, lon, lat]) => lon > w && lon < e && lat > s && lat < n,
  );
  const px = ([lon, lat]: readonly [number, number]) => [(lon - w) * k * scale, (n - lat) * scale];
  // Whether a number's circle there would sit on a town's dot or name (written right of the dot, left near the edge).
  const onTown = (at: [number, number]) => {
    const [x, y] = px(at);
    return towns.some(([, lon, lat]) => {
      const [tx, ty] = px([lon, lat]);
      const left = tx > W - 80;
      const dx = x - tx;
      return Math.abs(y - ty) < 16 && (left ? dx > -84 && dx < 14 : dx > -14 && dx < 84);
    });
  };
  // Where an area's number goes: the middle of the points of a grid that fall inside it, so a long or bitten area
  // still gets its number inside.
  const labelAt = (id: string): [number, number] | null => {
    const inside: [number, number][] = [];
    for (let i = 1; i < 40; i++)
      for (let j = 1; j < 40; j++) {
        const at: [number, number] = [
          w + ((e - w) * i) / 40,
          s + ((n - s) * j) / 40,
        ];
        if (covers(id, at, areas)) inside.push(at);
      }
    if (!inside.length) return null;
    const clear = inside.filter((at) => !onTown(at));
    if (clear.length) inside.splice(0, inside.length, ...clear);
    const mean = [
      inside.reduce((t, p) => t + p[0], 0) / inside.length,
      inside.reduce((t, p) => t + p[1], 0) / inside.length,
    ];
    return inside.reduce((best, p) =>
      Math.hypot(p[0] - mean[0], p[1] - mean[1]) <
      Math.hypot(best[0] - mean[0], best[1] - mean[1])
        ? p
        : best,
    );
  };
  return (
    <svg
      className="region-pack-map"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={PACK_MAP_LABEL}
    >
      {shown.map(([id, a]) => (
        <path
          key={id}
          d={path(a.shape)}
          fillRule="evenodd"
          className={`area-${number(id)}${kept.has(id) ? " kept" : ""}`}
        />
      ))}
      {towns.map(([name, lon, lat]) => {
        const [x, y] = xy([lon, lat]).split(",").map(Number);
        // A town near the right edge has its name on its left.
        const left = x > W - 80;
        return (
          <g key={name} className="region-pack-town" aria-hidden="true">
            <circle cx={x} cy={y} r="2.5" />
            <text x={left ? x - 4 : x + 4} y={y + 4} textAnchor={left ? "end" : "start"}>
              {name}
            </text>
          </g>
        );
      })}
      {shown.map(([id]) => {
        const at = labelAt(id);
        if (!at) return null;
        const [x, y] = xy(at).split(",").map(Number);
        return (
          <g
            key={`n-${id}`}
            className={`region-pack-number area-${number(id)}`}
            aria-hidden="true"
          >
            <circle cx={x} cy={y} r="10" />
            <text x={x} y={y + 4.5} textAnchor="middle">
              {number(id)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
