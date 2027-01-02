/**
 * Load route's popup (lib/loadRoute.ts): the platform's modal <dialog>, as Start ride's computer question is. Its name,
 * the search and Add GPX stay at the top while the list scrolls; signed out, Sign in with Discord comes first (the
 * owner, 2026-10-22: "If not signed in to discord prompt that too"). Below are the rider's routes, one tap each (rows
 * and search: lib/loadRows.ts). Escape or Close goes back to the control that opened it (Plan's Load route, or Go's).
 *
 * Organizing (the owner, 2026-11-07: "Load route is getting too unwieldy. Maybe add the ability to add tags ... as well
 * as ways to find and organize them. Put an 'archive' button on the view"): a row of the tags in use filters the list in
 * one tap; each saved route has an Archive button, with Undo in its row's place for a few seconds, the list staying
 * where it was; and "Archived (n)" under the list opens the archived ones, each openable and with Restore.
 *
 * An assistant's drafts (lib/drafts.ts; the owner, 2026-11-09: "They should be listed just like saved routes, just ones
 * that disappear") are rows of the same list, marked with the days they have left, each with Save in Archive's place.
 * The one last opened or made is on top ("most recent on top").
 *
 * Three or more routes of one trip (the owner, 2026-12-24: "I like the version idea") are one row, the most recent, with
 * "3 more, same start and end" under it, which opens the others in place (lib/loadRows.ts foldTrips). A search or a tag
 * lists every match. While the popup is open a trip keeps its place, whatever is archived from it; one down to two routes
 * lists both there, with no button.
 *
 * Add GPX (2026-12-24; lib/gpxAdd.ts) picks files, asks its two questions (LoadRouteGpx.tsx) and puts them in the list.
 */
import { Fragment, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { DiscordLogo } from "./DiscordLogo.tsx";
import { signInHref, signInLabel } from "./lib/signIn.ts";
import { signInHasChoice } from "./lib/stressEditor.ts";
import { Icon } from "./Icon.tsx";
import { LoadRouteGpx } from "./LoadRouteGpx.tsx";
import { LOAD_ROUTE, type GpxChoice } from "./lib/loadRoute.ts";
import {
  GPX_ADD,
  GPX_OPEN_FILE,
  LOAD_ALL,
  LOAD_ARCHIVE,
  LOAD_ARCHIVED_TITLE,
  LOAD_ARCHIVED_WHY,
  LOAD_BACK,
  LOAD_CLOSE,
  LOAD_CLOSURE,
  LOAD_FAILED,
  LOAD_NONE,
  LOAD_RESTORE,
  LOAD_SEARCH,
  LOAD_SIGN_IN,
  LOAD_UNDO,
  SEARCH_FROM,
  TRIP_FROM,
  archivedLink,
  archivedMatch,
  archivedSaid,
  findRows,
  foldTrips,
  gpxStartRide,
  hideTrip,
  loadRows,
  moreOfTrip,
  onStreet,
  searchHint,
  tripRows,
  withTag,
  type Found,
  type LoadRow,
  type Trip,
} from "./lib/loadRows.ts";
import { addedSaid, filesTitle, maybeSaved, notSaved, readGpxFiles, saveFiles, sortFiles, type GpxFileRead, type Sorted } from "./lib/gpxAdd.ts";
import { gpxAccept } from "./lib/gpxImport.ts";
import { listKept } from "./lib/offlineRouteStore.ts";
import { sortKept, type KeptRoute } from "./lib/offlineRoutes.ts";
import { matchSaid } from "./lib/routeSearch.ts";
import type { PresetId } from "./lib/presets.ts";
import { SAVED_SAID, SAVE_FAILED, SAVE_SHORT, changeRoute, defaultRouteName, listRoutes, readRoute, tagsInUse, type SavedRoute, type SavedSummary } from "./lib/savedRoutes.ts";
import { DRAFT_DELETE, DRAFT_UNREACHABLE, deleteDraft, draftDeleteLabel, draftDeletedSaid, draftSaveLabel, listDrafts, saveDraft, type DraftSummary } from "./lib/drafts.ts";
import { cancelTrip, listTrips, readTripRoute, type LongTrip } from "./lib/longTrips.ts";
import { readShared, type SharedRoute } from "./lib/sharedRoutes.ts";
import { t, tEs } from "./lib/i18n.ts";
import { RouteSketch } from "./RouteSketch.tsx";

/** What Delete took, until Undo's time is up: a draft, or a finished trip over 124 mi, which stays in its list. */
type Gone = { draft: DraftSummary; trip?: undefined } | { trip: LongTrip; draft?: undefined };

/** How long Undo stays after Archive. */
const UNDO_MS = 8000;

/** The top stays in view while the list scrolls only where it takes at most this share of the window: not with large
 * text, nor on a phone held sideways (our default). */
const PINNED_SHARE = 0.2;

/** The files picked, once read: what the questions are about. */
interface Asked {
  reads: GpxFileRead[];
  choice: GpxChoice;
  notes: string[];
  /** Why the last press of Save saved nothing; gone with the next. */
  failed: string[];
  /** Signed in, and something here can be saved. */
  canSave: boolean;
  /** Said while the one file looks saved already; "" where it does not. */
  like: string;
}

export interface LoadRouteDialogProps {
  open: boolean;
  onClose: () => void;
  signedIn: boolean;
  /** Signed out, where the server signs riders in: keeps the plan across the round trip. Null where it does not. */
  signIn: ((event: MouseEvent<HTMLAnchorElement>) => void) | null;
  /** The server plans trips over 124 mi (GET /api/me): asked for only then. */
  tripsOn?: boolean;
  /** The page's ride type, offered first for a file. */
  preset: PresetId;
  /** Opened in Go, which always keeps a file to the roads: how to follow it is not asked. */
  inGo?: boolean;
  /** Opens a file on the map without saving it, as Save & load's Open GPX… does, as chosen here. */
  onGpx: (choice: GpxChoice, file: File) => void;
  /** Files were added to My routes here. */
  onAdded?: () => void;
  onOpenSaved: (route: SavedRoute) => void;
  /** An assistant's draft, opened as its link opens it. */
  onOpenDraft: (route: SharedRoute) => void;
  /** A draft saved here (by its link's id). */
  onDraftSaved?: (id: string) => void;
  /** A draft deleted here (by its link's id). */
  onDraftDeleted?: (id: string) => void;
  onOpenKept: (route: KeptRoute) => void;
  /** A finished trip over 124 mi, opened as a fixed route. */
  onOpenTrip?: (route: SavedRoute, names: readonly string[]) => void;
  /** One still under way: its card in Plan. */
  onTrip?: (id: string, names: readonly string[]) => void;
}

/** Before a row's facts, and before the count of the routes folded under it where one of those has a closure. */
const closureFirst = (
  <>
    <strong className="load-route-closure">{LOAD_CLOSURE}</strong>
    {"\u00a0· "}
  </>
);

export function LoadRouteDialog({ open, onClose, signedIn, signIn, tripsOn = false, preset, inGo = false, onGpx, onAdded = () => {}, onOpenSaved, onOpenDraft, onDraftSaved = () => {}, onDraftDeleted = () => {}, onOpenKept, onOpenTrip = () => {}, onTrip = () => {} }: LoadRouteDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);
  const headingId = useId();
  const [saved, setSaved] = useState<SavedSummary[] | null>(null);
  // Read again since the popup opened (saveAsked): the opening's own read, answering late, is older.
  const readAgain = useRef(false);
  const [drafts, setDrafts] = useState<DraftSummary[]>([]);
  // Trips over 124 mi, on top; none where the server plans none.
  const [longTrips, setLongTrips] = useState<LongTrip[]>([]);
  // The draft whose Save is under way: pressed once.
  const [saving, setSaving] = useState<string | null>(null);
  // A draft or a finished trip just deleted: hidden at once, deleted on the server once Undo's time is up or the popup closes.
  const [gone, setGone] = useState<Gone | null>(null);
  const goneRef = useRef<Gone | null>(null);
  const goneTimer = useRef<number | undefined>(undefined);
  const goneUndo = useRef<HTMLButtonElement>(null);
  const takeGone = () => {
    window.clearTimeout(goneTimer.current);
    const draft = goneRef.current;
    goneRef.current = null;
    setGone(null);
    return draft;
  };
  const flushGone = () => {
    const was = takeGone();
    if (!was) return;
    const notDone = () => setSaid(t("That could not be changed; try again shortly."));
    if (was.trip) {
      const { trip } = was;
      setLongTrips((all) => all.filter((one) => one.id !== trip.id));
      void cancelTrip(trip.id).then((answered) => {
        if (answered.ok || answered.code === "gone") return;
        setLongTrips((all) => [trip, ...all]);
        notDone();
      });
      return;
    }
    const { draft } = was;
    onDraftDeleted(draft.id);
    void deleteDraft(window.location.origin, draft.id).then((ok) => {
      if (ok) return;
      // Not deleted (offline, say): listed again, and said.
      setDrafts((all) => [...all, draft]);
      notDone();
    });
  };
  // The latest route picked: one that answers after another was picked, or after the popup closed, opens nothing.
  const latestPick = useRef(0);
  // Closed (or gone from the page) with Undo still offered: the delete goes through.
  useEffect(() => {
    if (!open) {
      flushGone();
      latestPick.current += 1;
      gpxTurn.current += 1;
    }
  }, [open]);
  useEffect(() => () => flushGone(), []);
  const [failed, setFailed] = useState(false);
  const [kept, setKept] = useState<KeptRoute[]>([]);
  const [filter, setFilter] = useState("");
  const [said, setSaid] = useState("");
  // One tag picked from the chips (null: All), the archived list shown or not, and the route just archived (Undo).
  const [tag, setTag] = useState<string | null>(null);
  const [archivedView, setArchivedView] = useState(false);
  const [undo, setUndo] = useState<{ id: number; name: string } | null>(null);
  // The routes archived and the drafts gone since the popup opened: they hold their trip's place in the list.
  const [archivedHere, setArchivedHere] = useState<ReadonlySet<number>>(new Set());
  const [draftsHere, setDraftsHere] = useState<readonly DraftSummary[]>([]);
  // The trips opened to all their routes, as the keys of their rows, so one stays open when its top row is archived: a
  // trip is open where a row under its top one is here.
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const isOpen = (trip: Trip) => trip.rest.some((row) => opened.has(row.key));
  /** These rows shown wherever they are, their trip opened if need be. */
  const showRows = (keys: readonly string[]) => setOpened((was) => new Set([...was, ...keys]));
  const undoTimer = useRef<number | undefined>(undefined);
  // Each route's latest change, sent once the one before it is answered, so Archive and a quick Undo reach the server in
  // that order; it resolves to the route as the server has it. Only the latest one's answer is shown.
  const changes = useRef(new Map<number, Promise<SavedSummary>>());
  const undoRef = useRef<HTMLButtonElement>(null);
  const backRef = useRef<HTMLButtonElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const archivedLinkRef = useRef<HTMLButtonElement>(null);
  const addRef = useRef<HTMLButtonElement>(null);
  // Where the focus goes once the pressed control has left: an element's own key below, a row ("row s7"), its Archive
  // ("archive s7"), or the row that takes the place of one that left ("next s7"). Only "row" scrolls into view: the rest
  // are where the press was.
  const [refocus, setRefocus] = useState<string | null>(null);
  useEffect(() => {
    if (refocus === null) return;
    const [what, key] = refocus.split(" ");
    // A row that went back into a trip the rider closed: its trip's button.
    const inRow = (part: string) => dialogRef.current?.querySelector<HTMLElement>(`[data-row="${key}"] ${part}`) ?? dialogRef.current?.querySelector<HTMLElement>(`[data-trip~="${key}"]`);
    const to =
      what === "row" ? inRow(".load-route-row")
      : what === "next" ? inRow("button")
      : what === "archive" ? inRow(".load-route-archive")
      : { undo: undoRef, goneUndo, back: backRef, archived: archivedLinkRef, add: addRef }[what]?.current;
    (to ?? headingRef.current)?.focus({ preventScroll: what !== "row" });
    setRefocus(null);
  }, [refocus]);
  const itemOf = (el: Element | null | undefined) => el?.closest<HTMLElement>("[data-row]") ?? null;
  // The row after this one as listed, or the one before the last.
  const besides = (item: Element) => {
    const all = [...(dialogRef.current?.querySelectorAll<HTMLElement>("[data-row]") ?? [])];
    const at = all.indexOf(item as HTMLElement);
    return all[at + 1] ?? all[at - 1] ?? null;
  };
  // A row taken out or put back leaves the one pressed where it was on the screen, not the list at its top.
  const held = useRef<{ row: string; top: number } | null>(null);
  function holdPlace(from: Element | null | undefined) {
    const item = itemOf(from);
    if (item) held.current = { row: item.dataset.row!, top: item.getBoundingClientRect().top };
  }
  useLayoutEffect(() => {
    const was = held.current;
    held.current = null;
    const item = was && dialogRef.current?.querySelector(`[data-row="${was.row}"]`);
    if (!item) return;
    const moved = item.getBoundingClientRect().top - was.top;
    if (moved !== 0) dialogRef.current!.scrollTop += moved;
  });
  // A button of the list whose row moved into or out of a trip (the trip's top row archived, a trip down to two) is
  // drawn anew elsewhere: the focus goes with it. A row's button by its place in the row, a trip's by its rows.
  const focused = useRef<{ button: Element; rows: string[]; at: number } | null>(null);
  const noteFocus = (button: Element) => {
    const item = itemOf(button);
    const rows = item?.dataset.row ?? (button as HTMLElement).dataset.trip;
    focused.current = rows ? { button, rows: rows.split(" "), at: item ? [...item.querySelectorAll("button")].indexOf(button as HTMLButtonElement) : -1 } : null;
  };
  useLayoutEffect(() => {
    const was = focused.current;
    if (!was || was.button.isConnected) return;
    focused.current = null;
    if (refocus !== null || (document.activeElement && document.activeElement !== document.body)) return;
    const find = (selector: string) => dialogRef.current?.querySelector<HTMLElement>(selector);
    const inRow = (key: string) => dialogRef.current?.querySelector(`[data-row="${key}"]`)?.querySelectorAll("button");
    const to = was.rows.map((key) => (was.at < 0 ? find(`[data-trip~="${key}"]`) : (inRow(key)?.[was.at] ?? null))).find(Boolean) ?? was.rows.map((key) => inRow(key)?.[0] ?? find(`[data-trip~="${key}"]`)).find(Boolean);
    to?.focus({ preventScroll: true });
  });
  // An Undo about to go. At the top of a trip, the trip's next route takes its place, and else the row after it does:
  // that one gets the focus the Undo had. With the Undo above what is on screen, the first row on screen stays put.
  const leaveUndo = (button: HTMLButtonElement | null) => {
    const item = itemOf(button);
    if (!item) return;
    const after = besides(item);
    const next = item.dataset.next ?? after?.dataset.row;
    if (document.activeElement === button) setRefocus(next ? `next ${next}` : "heading");
    const { top, bottom } = item.getBoundingClientRect();
    // Below the search row, where that is pinned.
    const seen = Math.max(dialogRef.current!.getBoundingClientRect().top, topRef.current?.getBoundingClientRect().bottom ?? 0);
    if (bottom <= seen) holdPlace([...dialogRef.current!.querySelectorAll("[data-row]")].find((row) => row.getBoundingClientRect().bottom > seen) ?? after);
    else if (item.dataset.next) held.current = { row: item.dataset.next, top };
    else holdPlace(after);
  };
  // A row about to go (its draft gone, its change refused) with the focus in it, or nowhere: the focus to the row that
  // takes its place. Not once the rider has moved on.
  const leaveRow = (key: string) => {
    const item = dialogRef.current?.querySelector<HTMLElement>(`[data-row="${key}"]`);
    const at = document.activeElement;
    if (!item || (at && at !== document.body && !item.contains(at))) return null;
    return () => {
      const next = item.dataset.next ?? besides(item)?.dataset.row;
      setRefocus(next ? `row ${next}` : "heading");
    };
  };
  // Add GPX: the files' questions, once picked and read. A later pick, Back or closing makes an earlier one's answers
  // late (`gpxTurn`): they ask and add nothing more.
  const fileRef = useRef<HTMLInputElement>(null);
  const gpxTurn = useRef(0);
  // The turn that Back began: while it is still the latest, the list is where a save left running says how it ended.
  const steppedBack = useRef(-1);
  const [asked, setAsked] = useState<Asked | null>(null);
  const [adding, setAdding] = useState(false);
  const [notes, setNotes] = useState<string[]>([]);
  const [pinned, setPinned] = useState(true);
  const topRef = useRef<HTMLDivElement>(null);
  const asking = asked !== null;
  useEffect(() => {
    const top = topRef.current;
    if (!open || asking || !top) return;
    const measure = () => {
      setPinned(top.offsetHeight <= window.innerHeight * PINNED_SHARE);
      dialogRef.current?.style.setProperty("--load-top", `${top.offsetHeight}px`);
    };
    measure();
    window.addEventListener("resize", measure);
    const watch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    watch?.observe(top);
    return () => {
      window.removeEventListener("resize", measure);
      watch?.disconnect();
    };
  }, [open, asking]);
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      dialog.showModal?.();
      // Its name: on the search box a phone's keyboard would cover the list.
      headingRef.current?.focus();
    } else if (!open && opener.current) {
      if (dialog.open) dialog.close();
      if (opener.current instanceof HTMLElement && opener.current.isConnected) opener.current.focus();
      opener.current = null;
    }
  }, [open]);
  // Read each time it opens: a route saved or kept since is listed.
  useEffect(() => {
    if (!open) return;
    let live = true;
    setFilter("");
    setSaid("");
    setAsked(null);
    setAdding(false);
    setNotes([]);
    setTag(null);
    setOpened(new Set());
    setArchivedHere(new Set());
    setDraftsHere([]);
    setArchivedView(false);
    setUndo(null);
    setFailed(false);
    setSaved(signedIn ? null : []);
    readAgain.current = false;
    setDrafts([]);
    setLongTrips([]);
    setSaving(null);
    if (signedIn) {
      void listRoutes(window.location.origin).then((found) => {
        if (!live || readAgain.current) return;
        setFailed(found === null);
        // A draft saved here meanwhile stays as it is now: this read is older.
        setSaved((was) => [...(was ?? []), ...(found ?? []).filter((f) => !was?.some((r) => r.id === f.id))]);
      });
      // A list that could not be read leaves only the saved routes: the drafts are also in the assistant's chat.
      void listDrafts(window.location.origin).then((found) => live && setDrafts(found ?? []));
      // An assistant's finished trip is its draft's row, or the route saved from it.
      if (tripsOn) void listTrips().then((found) => live && found.ok && setLongTrips(found.got.filter((trip) => !trip.drafted)));
    }
    void listKept().then((all) => live && setKept(sortKept(all)));
    return () => {
      live = false;
    };
  }, [open, signedIn, tripsOn]);
  useEffect(() => () => window.clearTimeout(undoTimer.current), []);
  // The route just archived and the draft just deleted keep their place in the list, as their Undo.
  const listed = useMemo(() => (undo ? (saved ?? []).map((r) => (r.id === undo.id ? { ...r, archived_at: null } : r)) : (saved ?? [])), [saved, undo]);
  const live = listed.filter((r) => !r.archived_at);
  const archivedCount = (saved ?? []).filter((r) => r.archived_at).length;
  const tags = tagsInUse(live);
  // A tag no route carries any more (its last one archived) lets go, back to All.
  const picked = tag !== null && tags.some((x) => x.toLocaleLowerCase() === tag.toLocaleLowerCase()) ? tag : null;
  const liveRows = useMemo(() => [...tripRows(longTrips), ...loadRows(listed, kept, false, gone?.draft ? [...drafts, gone.draft] : drafts)], [longTrips, listed, kept, drafts, gone]);
  const archivedRows = useMemo(() => loadRows(saved ?? [], [], true), [saved]);
  const rows = archivedView ? archivedRows : liveRows;
  const shown = findRows(withTag(rows, archivedView ? null : picked), filter);
  // The list with the rows that left since the popup opened, which hold their trips' places; and none of the rest moves
  // because the list grew short.
  const placed = useMemo(() => {
    const here = new Set(liveRows.map((row) => row.key));
    const all = [...tripRows(longTrips), ...loadRows(listed.map((r) => (archivedHere.has(r.id) ? { ...r, archived_at: null } : r)), kept, false, [...drafts, ...draftsHere.filter((d) => !drafts.some((x) => x.id === d.id))])];
    return { trips: foldTrips(all, new Set(all.map((row) => row.key).filter((key) => !here.has(key)))), long: all.length > SEARCH_FROM };
  }, [liveRows, longTrips, listed, archivedHere, kept, drafts, draftsHere]);
  const long = archivedView ? rows.length > SEARCH_FROM : placed.long;
  // A search or a tag lists every match on its own, so no name is out of its reach.
  const trips = !archivedView && picked === null && !filter.trim() && long ? placed.trips : null;
  const undoOf = (row: LoadRow): "archive" | "delete" | null =>
    archivedView ? null : row.kind === "saved" && row.id === undo?.id ? "archive" : gone && (row.kind === "draft" ? row.id === gone.draft?.id : row.kind === "trip" && row.id === gone.trip?.id) ? "delete" : null;
  const count = (all: readonly LoadRow[]) => all.filter((row) => undoOf(row) === null).length;
  /** A row of a trip about to give its place to Undo: the trip opens where the row is under its top one, so Undo is in
   * sight, and where two routes are left, which are both listed from then on. */
  const openFor = (row: LoadRow) => {
    const trip = placed.trips.find(({ keys }) => keys.includes(row.key));
    if (trip && (trip.top.key !== row.key || count(trip.rest) < TRIP_FROM)) showRows(trip.rest.map((r) => r.key));
  };
  const archivedFound = !archivedView && filter.trim() ? findRows(archivedRows, filter).filter((f) => f.row.kind !== "saved" || f.row.id !== undo?.id).length : null;
  /** The route as the server now has it, in the list; null puts back what it was (a failed change). */
  const replaceSaved = (next: SavedSummary) => setSaved((all) => (all ?? []).map((r) => (r.id === next.id ? next : r)));
  const setArchived = (row: Extract<LoadRow, { kind: "saved" }>, archived: boolean) => {
    const before = (saved ?? []).find((r) => r.id === row.id);
    if (!before) return;
    holdPlace(dialogRef.current?.querySelector(`[data-row="${row.key}"] button`));
    if (archived) {
      openFor(row);
      setArchivedHere((was) => new Set([...was, row.id]));
    }
    // At once, as the mockup the owner approved shows it; put back if the server says no.
    replaceSaved({ ...before, archived_at: archived ? new Date().toISOString() : null, replaced_by: archived ? before.replaced_by : null });
    window.clearTimeout(undoTimer.current);
    setUndo(archived ? { id: row.id, name: row.name } : null);
    if (archived)
      undoTimer.current = window.setTimeout(() => {
        leaveUndo(undoRef.current);
        setUndo(null);
      }, UNDO_MS);
    setNotes([]);
    setSaid(archived ? "" : t("Restored {name}.", { name: row.name }));
    setRefocus(archived ? "undo" : archivedView ? "back" : `archive ${row.key}`);
    const change = (changes.current.get(row.id) ?? Promise.resolve(before)).then(async (was) => {
      const now = await changeRoute(window.location.origin, row.id, { archived });
      if (changes.current.get(row.id) !== change) return now ?? was;
      changes.current.delete(row.id);
      if (now) replaceSaved(now);
      else {
        const leave = leaveRow(row.key);
        replaceSaved(was);
        setUndo(null);
        setSaid(t("That could not be changed; try again shortly."));
        // An archive refused: its row is back, and the focus on its Archive. An Undo refused: the row goes.
        if (leave && was.archived_at) leave();
        else if (leave) setRefocus(`archive ${row.key}`);
      }
      return now ?? was;
    });
    changes.current.set(row.id, change);
  };
  const undoArchive = () => {
    const row = liveRows.find((r) => r.kind === "saved" && r.id === undo?.id);
    if (row?.kind === "saved") setArchived(row, false);
  };
  const deleteOne = (row: Extract<LoadRow, { kind: "draft" | "trip" }>) => {
    const draft = row.kind === "draft" ? drafts.find((d) => d.id === row.id) : undefined;
    const trip = row.kind === "trip" ? longTrips.find((one) => one.id === row.id) : undefined;
    const going: Gone | null = draft ? { draft } : trip ? { trip } : null;
    if (!going) return;
    flushGone();
    holdPlace(dialogRef.current?.querySelector(`[data-row="${row.key}"] button`));
    openFor(row);
    if (draft) {
      setDraftsHere((was) => [...was.filter((d) => d.id !== draft.id), draft]);
      setDrafts((all) => all.filter((d) => d.id !== row.id));
    }
    goneRef.current = going;
    setGone(going);
    setSaid("");
    goneTimer.current = window.setTimeout(() => {
      leaveUndo(goneUndo.current);
      flushGone();
    }, UNDO_MS);
    setRefocus("goneUndo");
  };
  const undoDelete = () => {
    const was = takeGone();
    if (!was) return;
    if (was.draft) setDrafts((all) => [...all, was.draft]);
    setRefocus(was.draft ? `row d${was.draft.id}` : `row t${was.trip.id}`);
  };
  const draftGone = (row: Extract<LoadRow, { kind: "draft" }>) => {
    leaveRow(row.key)?.();
    setDraftsHere((was) => [...was.filter((d) => d.id !== row.id), ...drafts.filter((d) => d.id === row.id)]);
    setDrafts((all) => all.filter((d) => d.id !== row.id));
    setSaid(t("That draft is gone."));
  };
  const saveOne = (row: Extract<LoadRow, { kind: "draft" }>) => {
    if (saving) return;
    setSaving(row.id);
    setSaid(t("Saving {name}…", { name: row.name }));
    const trip = placed.trips.find(({ keys }) => keys.includes(row.key));
    void saveDraft(window.location.origin, row.id).then((outcome) => {
      setSaving(null);
      if (outcome === "unreachable") {
        setSaid(DRAFT_UNREACHABLE());
      } else if (outcome === null) {
        draftGone(row);
      } else if (outcome.ok) {
        setDrafts((all) => all.filter((d) => d.id !== row.id));
        setSaved((all) => [outcome.route, ...(all ?? [])]);
        // The saved route heads its trip, open still where the rider had it open.
        setOpened((was) => new Set([...was, `s${outcome.route.id}`, ...(trip?.rest.some((r) => was.has(r.key)) ? trip.keys : [])]));
        onDraftSaved(row.id);
        setSaid(SAVED_SAID(outcome.route.name));
        setRefocus(`archive s${outcome.route.id}`);
      } else {
        setSaid(outcome.message);
      }
    });
  };
  const pick = (row: LoadRow) => {
    const mine = ++latestPick.current;
    gpxTurn.current += 1;
    if (row.kind === "kept") {
      onOpenKept(row.kept);
      return;
    }
    if (row.kind === "draft") {
      setSaid(tEs("Opening {name}…", { name: row.name }));
      void readShared(window.location.origin, row.id).then((route) => {
        if (mine !== latestPick.current) return;
        if (route && route !== "gone" && route !== "revoked") onOpenDraft(route);
        else if (route === null) setSaid(DRAFT_UNREACHABLE());
        else draftGone(row);
      });
      return;
    }
    setSaid(tEs("Opening {name}…", { name: row.name }));
    if (row.kind === "trip") {
      if (!row.done) return onTrip(row.id, row.names);
      void readTripRoute(row.id).then((read) => {
        if (mine !== latestPick.current) return;
        if (read.ok) onOpenTrip(read.got, row.names);
        else if (read.code === "gone") {
          leaveRow(row.key)?.();
          setLongTrips((all) => all.filter((trip) => trip.id !== row.id));
          setSaid(tEs("That trip is gone."));
        } else setSaid(DRAFT_UNREACHABLE());
      });
      return;
    }
    void readRoute(window.location.origin, row.id).then((route) => {
      if (mine !== latestPick.current) return;
      if (route) onOpenSaved(route);
      else setSaid(DRAFT_UNREACHABLE());
    });
  };
  /** Back to the list from the questions, or never asked: what to say there, and where the focus goes. */
  const toList = (words: string, lines: string[], focus: string) => {
    setAsked(null);
    setAdding(false);
    setSaid(words);
    setNotes(lines);
    setRefocus(focus);
  };
  const back = () => {
    gpxTurn.current += 1;
    steppedBack.current = gpxTurn.current;
    toList("", [], "add");
  };
  /** Files none of which can be saved: one is still offered to open. */
  const noneToSave = (reads: GpxFileRead[], choice: GpxChoice, lines: string[], like: Sorted["like"]) => {
    if (reads.length === 1) {
      setSaid("");
      setAdding(false);
      setAsked({ reads, choice, notes: lines, failed: [], canSave: false, like: "" });
      return;
    }
    setFilter("");
    setTag(null);
    if (like) showRows([`s${like.id}`]);
    toList("", lines, like && !like.archived_at ? `row s${like.id}` : "add");
  };
  const readFiles = async (files: File[]) => {
    const mine = ++gpxTurn.current;
    setNotes([]);
    setSaid(t("Reading {name}…", { name: files.length === 1 ? files[0].name : t("{n} files", { n: files.length }) }));
    const read = await readGpxFiles(files);
    if (mine !== gpxTurn.current) return;
    setSaid("");
    const reads = read.flatMap((r) => ("plan" in r ? [r] : []));
    // The reader's own sentence says more where there is one file to say it of.
    const bad = read.flatMap((r) => ("plan" in r ? [] : [files.length === 1 ? `${r.said} ${r.why}` : r.said]));
    if (reads.length === 0) {
      setNotes(bad);
      return;
    }
    // Signed out one file is opened: the first.
    const taken = signedIn ? reads : reads.slice(0, 1);
    const choice = { preset: gpxStartRide(preset, taken.map((read) => read.plan)), exact: false };
    if (!signedIn) {
      setAsked({ reads: taken, choice, notes: [], failed: [], canSave: false, like: "" });
      return;
    }
    const sorted = sortFiles(reads, saved ?? [], choice);
    const lines = [...bad, ...sorted.notes];
    if (sorted.ready.length === 0) noneToSave(reads, choice, lines, sorted.like);
    else setAsked({ reads: sorted.ready, choice, notes: lines, failed: [], canSave: true, like: reads.length === 1 && sorted.like ? maybeSaved(sorted.like) : "" });
  };
  const saveAsked = async () => {
    if (!asked || adding) return;
    const mine = ++gpxTurn.current;
    const here = () => mine === gpxTurn.current;
    const { reads, choice } = asked;
    setAdding(true);
    setAsked({ ...asked, failed: [] });
    setSaid(t("Saving {name}…", { name: filesTitle(reads) }));
    // The account as it is now: another tab or phone may have filled it since the popup opened.
    const now = await listRoutes(window.location.origin);
    if (!here()) {
      if (gpxTurn.current === steppedBack.current) setNotes(notSaved(reads));
      return;
    }
    const stay = (lines: string[]) => {
      setAdding(false);
      setSaid("");
      setAsked((was) => was && { ...was, failed: lines });
    };
    if (now === null) return stay([SAVE_FAILED()]);
    readAgain.current = true;
    setSaved(now);
    setFailed(false);
    const sorted = sortFiles(reads, now, choice);
    if (sorted.ready.length === 0) return noneToSave(reads, choice, sorted.notes, sorted.like);
    if (reads.length === 1 && sorted.like && !asked.like) {
      // Saved since it was asked about (on another device, or by a press whose answer was lost): asked once more.
      const like = maybeSaved(sorted.like);
      setAsked((was) => was && { ...was, like });
      return stay([]);
    }
    const added = await saveFiles(window.location.origin, sorted.ready, choice, {
      live: here,
      saving: (name) => here() && setSaid(t("Saving {name}…", { name })),
      // Even once the rider has stepped back: it is saved, so it is in the list.
      saved: (route) => {
        setSaved((all) => [route, ...(all ?? []).filter((r) => r.id !== route.id && r.id !== route.made_room?.id)]);
        showRows([`s${route.id}`]);
        onAdded();
      },
    });
    if (!here()) {
      // Stepped back meanwhile: the list says what went in and what did not, the focus left where it is.
      if (gpxTurn.current === steppedBack.current) {
        setSaid(added.routes.length > 0 ? addedSaid(added.routes) : "");
        setNotes([...asked.notes, ...sorted.notes, ...added.notes]);
      }
      return;
    }
    if (added.routes.length === 0) return stay(added.notes);
    setFilter("");
    setTag(null);
    if (dialogRef.current) dialogRef.current.scrollTop = 0;
    toList(addedSaid(added.routes), [...asked.notes, ...sorted.notes, ...added.notes], `row s${added.routes[0].id}`);
  };
  const toggleTrip = (trip: Trip) => {
    holdPlace(dialogRef.current?.querySelector(`[data-row="${trip.top.key}"]`));
    if (!isOpen(trip)) showRows(trip.rest.map((row) => row.key));
    else setOpened((was) => new Set([...was].filter((key) => !trip.keys.includes(key))));
  };
  const showArchived = (on: boolean) => {
    setArchivedView(on);
    setSaid("");
    setNotes([]);
    if (dialogRef.current) dialogRef.current.scrollTop = 0;
    setRefocus(on ? "heading" : "archived");
  };
  /** A row, or its Undo. `next` is the route that takes its place when it goes, at the top of a trip. */
  const item = ({ row, street }: Found, next?: string) => {
    const undoing = undoOf(row);
    if (undoing)
      return (
        <div className="load-route-item load-route-undo" data-row={row.key} data-next={next}>
          <span id={`${headingId}-${undoing}`}>{undoing === "archive" ? archivedSaid(row.name) : draftDeletedSaid(row.name)}</span>
          <button type="button" className="link" ref={undoing === "archive" ? undoRef : goneUndo} aria-describedby={`${headingId}-${undoing}`} onClick={undoing === "archive" ? undoArchive : undoDelete}>
            {LOAD_UNDO}
          </button>
        </div>
      );
    return (
      <div className="load-route-item" data-row={row.key} data-next={next}>
        <button type="button" className="load-route-row" onClick={() => pick(row)}>
          <RouteSketch figures={row.kind === "saved" ? row.figures : null} />
          <span className="load-route-name">{row.name}</span>
          <span className="load-route-detail">
            {row.closure && closureFirst}
            {street && `${onStreet(street)}\u00a0· `}
            {row.facts.map((fact, i) => {
              // The dot stays with the fact before it, so none begins a line.
              const dot = i < row.facts.length - 1 ? " ·" : "";
              return (
                <Fragment key={fact.shown}>
                  {i > 0 && " "}
                  {/* Short on the screen (an arrow for the climb, a bare date), in words for a screen reader. */}
                  <span className="load-route-fact" aria-hidden={fact.said ? true : undefined}>
                    {/* <bdi>: a figure keeps its own order on a right-to-left page. */}
                    <bdi>{fact.shown}</bdi>
                    {dot}
                  </span>
                  {fact.said && <span className="visually-hidden">{fact.said + dot}</span>}
                </Fragment>
              );
            })}
            {row.kind === "saved" && row.replacedBy && ` · ${t("replaced by {name}", { name: row.replacedBy })}`}
          </span>
        </button>
        {row.kind === "draft" && (
          <>
            <button type="button" className="load-route-icon" aria-label={draftSaveLabel(row.name)} title={SAVE_SHORT()} aria-disabled={saving === row.id || undefined} onClick={() => saveOne(row)}>
              <Icon name="save" size={22} />
            </button>
            <button type="button" className="load-route-icon" aria-label={draftDeleteLabel(row.name)} title={DRAFT_DELETE} onClick={() => deleteOne(row)}>
              <Icon name="trash" size={22} />
            </button>
          </>
        )}
        {row.kind === "trip" && row.done && (
          <button type="button" className="load-route-icon" aria-label={draftDeleteLabel(row.name)} title={DRAFT_DELETE} onClick={() => deleteOne(row)}>
            <Icon name="trash" size={22} />
          </button>
        )}
        {row.kind === "saved" &&
          (row.archived ? (
            <button type="button" className="secondary load-route-restore" aria-label={t("Restore {name}", { name: row.name })} onClick={() => setArchived(row, false)}>
              {LOAD_RESTORE}
            </button>
          ) : (
            <button type="button" className="load-route-icon load-route-archive" aria-label={t("Archive {name}", { name: row.name })} title={LOAD_ARCHIVE} onClick={() => setArchived(row, true)}>
              <Icon name="archive" size={22} />
            </button>
          ))}
      </div>
    );
  };
  return (
    <dialog
      ref={dialogRef}
      className="load-route-dialog"
      aria-labelledby={headingId}
      onCancel={(event) => {
        // The file picker closed with nothing picked says "cancel" too, from its input: the popup stays as it was.
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        if (asked) back();
        else onClose();
      }}
    >
      {open && asked && (
        <LoadRouteGpx
          headingId={headingId}
          title={filesTitle(asked.reads)}
          choice={asked.choice}
          onChoice={(choice) => setAsked({ ...asked, choice })}
          askHow={!inGo}
          notes={[...asked.notes, ...(asked.like ? [asked.like] : []), ...asked.failed]}
          said={said}
          onSave={asked.canSave ? () => void saveAsked() : null}
          saving={adding}
          onOpen={asked.reads.length === 1 ? () => onGpx(asked.choice, asked.reads[0].file) : null}
          onBack={back}
        />
      )}
      {open && !asked && (
        <>
          <div className="load-route-top" data-pinned={pinned || undefined} ref={topRef}>
            <div className="load-route-title">
              <h2 id={headingId} ref={headingRef} tabIndex={-1}>
                {archivedView ? LOAD_ARCHIVED_TITLE : LOAD_ROUTE}
              </h2>
              <button type="button" className="load-route-icon" aria-label={LOAD_CLOSE} title={LOAD_CLOSE} onClick={onClose}>
                <Icon name="x" size={22} />
              </button>
            </div>
            {!archivedView && !signedIn && signIn && (
              <>
                <a className="button save-route-sign-in load-route-sign-in" href={signInHref("/auth/login")} onClick={signIn}>
                  {!signInHasChoice() && <DiscordLogo />}
                  {signInLabel()}
                </a>
                <p className="hint load-route-why">{LOAD_SIGN_IN}.</p>
              </>
            )}
            <div className="load-route-find">
              {(long || filter !== "") && (
                <input type="search" className="route-search" aria-label={LOAD_SEARCH} placeholder={searchHint()} enterKeyHint="search" value={filter} onChange={(event) => setFilter(event.target.value)} />
              )}
              {archivedView ? (
                <button type="button" className="secondary" ref={backRef} onClick={() => showArchived(false)}>
                  {LOAD_BACK}
                </button>
              ) : (
                // The picker opens within the press, which a phone's browser asks for.
                <button type="button" className="secondary load-route-gpx" ref={addRef} onClick={() => fileRef.current?.click()}>
                  <Icon name={signedIn ? "plus" : "file"} size={20} />
                  {signedIn ? GPX_ADD : GPX_OPEN_FILE}
                </button>
              )}
              <input
                ref={fileRef}
                type="file"
                accept={gpxAccept()}
                multiple={signedIn}
                hidden
                onChange={(event) => {
                  const files = [...(event.target.files ?? [])];
                  // The same file can be picked again.
                  event.target.value = "";
                  if (files.length > 0) void readFiles(files);
                }}
              />
            </div>
          </div>
          {archivedView && <p className="hint">{LOAD_ARCHIVED_WHY}</p>}
          {!archivedView && tags.length > 0 && (
            <div className="load-route-tags" role="group" aria-label={t("Tags")}>
              {[null, ...tags].map((x) => (
                <button key={x ?? ""} type="button" className="load-route-tag" aria-pressed={picked === x} onClick={() => setTag(x)}>
                  {x ?? LOAD_ALL}
                </button>
              ))}
            </div>
          )}
          <div role="status" aria-live="polite">
            {failed && <p className="notice">{LOAD_FAILED}</p>}
            {signedIn && saved === null && <p className="loading">{t("Reading your routes…")}</p>}
            {signedIn && saved !== null && !failed && !archivedView && rows.length === 0 && archivedCount === 0 && <p className="hint">{LOAD_NONE}</p>}
            {filter && <p className="hint">{matchSaid(count(shown.map((f) => f.row)), count(rows), filter)}</p>}
            {said && <p className="hint">{said}</p>}
            {notes.map((note) => (
              <p key={note} className="notice">
                {note}
              </p>
            ))}
            {/* Shown in the row's own place, below; said from here. */}
            {!archivedView && gone && <p className="visually-hidden">{draftDeletedSaid(gone.draft ? gone.draft.name : defaultRouteName(gone.trip.names[0], gone.trip.names[gone.trip.names.length - 1]))}</p>}
            {!archivedView && undo && <p className="visually-hidden">{archivedSaid(undo.name)}</p>}
          </div>
          {shown.length > 0 && (
            <ul role="list" className="load-route-list" aria-labelledby={headingId} onFocus={(event) => noteFocus(event.target)} onBlur={() => (focused.current = null)}>
              {trips === null
                ? shown.map((found) => <li key={found.row.key}>{item(found)}</li>)
                : trips.flatMap((trip) => {
                    const all = [trip.top, ...trip.rest];
                    if (count(all) < TRIP_FROM) return all.map((row) => <li key={row.key}>{item({ row, street: null })}</li>);
                    const wide = isOpen(trip);
                    // A row's Undo is in sight even in a closed trip.
                    const under = wide ? trip.rest : trip.rest.filter((row) => undoOf(row) !== null);
                    const shut = !wide && trip.rest.some((row) => row.closure && undoOf(row) === null);
                    return [
                      <li key={trip.top.key}>
                        {item({ row: trip.top, street: null }, trip.rest[0].key)}
                        <button
                          type="button"
                          className="link load-route-more"
                          data-trip={all.map((row) => row.key).join(" ")}
                          aria-expanded={wide}
                          aria-label={wide ? hideTrip(trip.top.name) : `${shut ? `${LOAD_CLOSURE} · ` : ""}${moreOfTrip(count(trip.rest), trip.top.name)}`}
                          onClick={() => toggleTrip(trip)}
                        >
                          <Icon name={wide ? "up" : "down"} size={18} />
                          <span>
                            {shut && closureFirst}
                            {wide ? hideTrip() : moreOfTrip(count(trip.rest))}
                          </span>
                        </button>
                        {under.length > 0 && (
                          <ul role="list" className="load-route-versions">
                            {under.map((row) => (
                              <li key={row.key}>{item({ row, street: null })}</li>
                            ))}
                          </ul>
                        )}
                      </li>,
                    ];
                  })}
            </ul>
          )}
          {!archivedView && archivedCount > 0 && archivedFound !== 0 && (
            <button type="button" className="link load-route-archived" ref={archivedLinkRef} onClick={() => showArchived(true)}>
              {archivedFound === null ? archivedLink(archivedCount) : archivedMatch(archivedFound)}
            </button>
          )}
        </>
      )}
    </dialog>
  );
}
