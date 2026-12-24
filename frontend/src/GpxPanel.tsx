import { useEffect, useMemo, useRef, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import type { RouteResponse } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";
import { writeGpx } from "./lib/gpx.ts";
import { REFINE_ROUNDS, nextFitStep, prunedCount, startFit, type Fit, type ImportedPlan } from "./lib/gpxPlan.ts";
import { OPENS_WHAT, gpxAccept, gpxWorker, importGpx } from "./lib/gpxImport.ts";
import {
  againstTrafficNotice,
  exportFileName,
  exportOf,
  fidelityNotice,
  FOLLOW_EXACT_HINT,
  FOLLOW_EXACT_SAID,
  importSentences,
  presetNotice,
  prunedNotice,
} from "./lib/gpxText.ts";
import { showReference, showWaypoints } from "./lib/referenceLayer.ts";
import { MATCHING_SAID, MATCH_ACTION, MATCH_HINT, fitLine, matchFailedSaid, matchTrack, matchedPlan, matchedSaid, type MatchRide } from "./lib/gpxMatch.ts";
import { VIA_MARKS, stopDetails, stopNames, viaIndices } from "./lib/pointKinds.ts";
import { fidelity } from "./lib/trackMatch.ts";
import type { FileDownload } from "./lib/gpxVerbatim.ts";
import type { CourseFormat } from "./lib/course.ts";
import { DEFAULT_PROFILE, DEVICE_PROFILES, deviceProfile, type DeviceProfileId } from "./lib/deviceProfiles.ts";
import { SEND_LABEL, canSendToGarmin } from "./lib/sendToGarmin.ts";
import { SEND_LABEL as WAHOO_SEND_LABEL, readWahoo } from "./lib/wahooLink.ts";
import { preloadToo } from "./app/later.tsx";
import { InfoButton } from "./SettingRow.tsx";
import { t } from "./lib/i18n.ts";

/** The file line shown; the whole of it is behind its (i). */
export const FILE_PRIVACY_SHORT = t("Files are kept only if you save or share them.");

export type GpxPanelProps = Props;

interface Props {
  /** The route on screen, or null. */
  route: RouteResponse | null;
  /** The points that route was planned through. */
  routedPoints: LonLat[];
  /** That route was planned as a loop the rider chose (OWNER-DECISIONS 374), as its points were named then. */
  loop?: boolean;
  /** The plan's points now. */
  points: LonLat[];
  /** Where the planner is with them (App's status). */
  planStatus: "idle" | "loading" | "waiting" | "ok" | "error" | "confirm";
  /** The file opened last, until the plan is cleared. */
  imported: ImportedPlan | null;
  onImport: (plan: ImportedPlan) => void;
  /** Given what opens a file here: Load route's popup (LoadRouteDialog.tsx) picks one itself. One it cannot open shows here. */
  fileOpener?: (open: (file: File) => void) => void;
  onOpenFailed?: () => void;
  /** This panel's own Open GPX… pressed: a choice made in Load route's popup is not this file's. */
  onPick?: () => void;
  /** Replace the plan's points with a closer fit to the opened track. */
  onRefine: (points: LonLat[]) => void;
  /** Told when fitting the plan to an opened track starts and ends, so the page says the fitted route once (a11y-5). */
  onFitting?: (fitting: boolean) => void;
  getMap: () => MapLibreMap | null;
  /** A Mass Ride's federal-land lines, for the file's description (lib/federalStops.ts, item 239). */
  federal?: readonly string[];
  /**
   * Download GPX through the page (v0.7.0): closures are checked first, and an opened file not edited since
   * downloads as the file it came from. Without it, the route shown is written here.
   */
  onDownload?: (said: (line: string) => void) => void;
  /**
   * Download a FIT or TCX course or a PDF cue sheet through the page, closures checked first as for GPX; `said`
   * takes the line saying what was made. Given in Plan only: without it (Go) the section offers GPX alone.
   */
  onDownloadCourse?: (format: FileFormat, profile: DeviceProfileId, said: Said) => void;
  /** Send to Garmin (sendCourseToGarmin), closures checked first; in Go and Plan alike. */
  onSendToGarmin?: (said: Said) => void;
  /** Send to Wahoo (sendCourseToWahoo), closures checked first; shown only once the rider has connected Wahoo. */
  onSendToWahoo?: (said: Said) => void;
  /**
   * Plan only: snap an opened track to the map's ways (lib/gpxMatch.ts) on the ride type now chosen, and open
   * the plan that follows the snapped line (`onMatched`, one edit). Without it (Go) the action is not offered.
   */
  match?: MatchRide & {
    onMatched: (plan: ImportedPlan) => void;
    /**
     * "Follow the file exactly" (Stephen 2026-10-17, a road the police close for a parade): an opened file not edited
     * since is followed as ridden, rules or not (core/follow.py EXACT). Given only while it is not edited.
     */
    exact?: boolean;
    /** Offered whatever the route: a file the ice card planned (App's iceUndo), to follow it again. */
    offer?: boolean;
    onExact?: (on: boolean) => void;
  };
}

function samePoints(a: readonly LonLat[], b: readonly LonLat[]): boolean {
  return a.length === b.length && a.every((p, i) => p[0] === b[i][0] && p[1] === b[i][1]);
}

function bounds(line: readonly LonLat[]): [number, number, number, number] {
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [lon, lat] of line) {
    west = Math.min(west, lon);
    east = Math.max(east, lon);
    south = Math.min(south, lat);
    north = Math.max(north, lat);
  }
  return [west, south, east, north];
}

/**
 * The route shown as a GPX file, built here from it (gpx.ts): its text and file name. What Download GPX saves and
 * what Share attaches (v0.7.0, "share the identical route").
 */
export function routeGpxFile(route: RouteResponse, routedPoints: LonLat[], loop: boolean, federal: readonly string[] = []): FileDownload {
  const vias = viaIndices(routedPoints, VIA_MARKS.isVia);
  const names = stopNames(routedPoints, VIA_MARKS.nameOf, VIA_MARKS.isVia, loop);
  // And their details (2026-12-13), each its route point's description.
  const details = stopDetails(routedPoints, VIA_MARKS.detailsOf, VIA_MARKS.isVia, loop);
  return { text: writeGpx(exportOf(route, routedPoints, loop, federal, vias, names, details)), fileName: exportFileName(route) };
}

/**
 * Download the route shown as a GPX file (routeGpxFile). Shared by this panel's Download GPX and the sidebar's
 * pinned one (App.tsx, OWNER-DECISIONS 312).
 */
export function downloadGpx(route: RouteResponse, routedPoints: LonLat[], loop: boolean, federal: readonly string[] = []): void {
  const file = routeGpxFile(route, routedPoints, loop, federal);
  const blob = new Blob([file.text], { type: "application/gpx+xml" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = file.fileName;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Every file type but GPX: the courses and the PDF cue sheets. */
export type FileFormat = CourseFormat | "pdf-sheet" | "pdf-strip" | "png-lock" | "png-lock-dark";

/** The phone images, light or dark (the owner, 2026-11-10: "Let people export in either"). */
const isLock = (format: ExportFormat): format is "png-lock" | "png-lock-dark" => format === "png-lock" || format === "png-lock-dark";

/** Lock-screen images not yet saved: a browser saves only one file per press, so each further part waits for one. */
export interface PartQueue {
  blobs: Blob[];
  names: string[];
  /** The index of the next part to save. */
  next: number;
  cues: number;
  /** What the button says for that part. */
  button: string;
}

/** What a download says: a line, and for the lock-screen images any parts still to save. */
export type Made = string | { line: string; queue: PartQueue | null };
export type Said = (made: Made) => void;

/**
 * What makes and sends the files other than GPX (courseFiles.ts: courses, cue sheets, lock-screen images): loaded in the
 * background once the map has drawn, or on the first press (the first-load budget, 2026-12-24).
 */
type CourseFiles = typeof import("./courseFiles.ts");
const courseFiles = () => import("./courseFiles.ts");
preloadToo(courseFiles);

/** Its answer, or, where its code did not arrive (no connection, not installed), the line saying so; the next press asks again. */
export async function withCourseFiles<T>(run: (files: CourseFiles) => Promise<T>, load: () => Promise<CourseFiles> = courseFiles): Promise<T | string> {
  let files: CourseFiles;
  try {
    files = await load();
  } catch {
    return t("The request did not get through. Check your connection and try again.");
  }
  return run(files);
}

export const downloadCourse = (...args: Parameters<CourseFiles["downloadCourse"]>): Promise<Made> => withCourseFiles((files) => files.downloadCourse(...args));
export const sendCourseToGarmin = (...args: Parameters<CourseFiles["sendCourseToGarmin"]>): Promise<string> => withCourseFiles((files) => files.sendCourseToGarmin(...args));
export const sendCourseToWahoo = (...args: Parameters<CourseFiles["sendCourseToWahoo"]>): Promise<string> => withCourseFiles((files) => files.sendCourseToWahoo(...args));

export type ExportFormat = "gpx" | FileFormat;

/** What a GPX download says once it is saved: the route shown, the opened file as it came, or its track. */
export const GPX_SAID_ROUTE = t("GPX track: the route shown, with its credits.");
export const GPX_SAID_OPENED = t("GPX file: the file you opened, as it came.");
export const GPX_SAID_TRACK = t("GPX track: the opened file's track, rerouted round the closures.");

const FORMAT_LABELS: Record<ExportFormat, string> = {
  gpx: t("GPX track"),
  fit: t("FIT course, with turn cues"),
  "png-lock": t("Cue sheet image, for a phone lock screen"),
  tcx: t("TCX course, with turn cues"),
  "pdf-sheet": t("PDF cue sheet, to print"),
  "pdf-strip": t("PDF handlebar strip, to print"),
  "png-lock-dark": t("Cue sheet image, dark, for a ride at night"),
};
/** The three most riders want, listed first; the rest follow under "Other file types" (backlog 2026-11-12, Plan). */
const COMMON_FORMATS: readonly ExportFormat[] = ["gpx", "fit", "png-lock"];
const OTHER_FORMATS = (Object.keys(FORMAT_LABELS) as ExportFormat[]).filter((format) => !COMMON_FORMATS.includes(format));

/** What the button says it downloads. */
const FORMAT_WORDS: Record<ExportFormat, string> = { gpx: "GPX", fit: "FIT", tcx: "TCX", "pdf-sheet": "PDF", "pdf-strip": "PDF", "png-lock": t("image"), "png-lock-dark": t("image") };

const isCourse = (format: ExportFormat): format is CourseFormat => format === "fit" || format === "tcx";

/** The file type and device chosen last, on this device only (a convenience: the defaults stand without it). */
const CHOICE_KEY = "routemaker.exportChoice";

function readChoice(): { format: ExportFormat; profile: DeviceProfileId } {
  try {
    const saved = JSON.parse(localStorage.getItem(CHOICE_KEY) ?? "null") as { format?: string; profile?: string } | null;
    const format = saved?.format && Object.hasOwn(FORMAT_LABELS, saved.format) ? (saved.format as ExportFormat) : "gpx";
    return { format, profile: deviceProfile(saved?.profile).id };
  } catch {
    return { format: "gpx", profile: DEFAULT_PROFILE };
  }
}

function keepChoice(format: ExportFormat, profile: DeviceProfileId): void {
  try {
    localStorage.setItem(CHOICE_KEY, JSON.stringify({ format, profile }));
  } catch {
    // Storage refused: the choice lasts for this page only.
  }
}

type Reading = { kind: "idle" } | { kind: "reading"; name: string } | { kind: "error"; message: string };

/**
 * Open and download GPX, signed out. Both happen in this browser: the opened
 * file is read here (gpxImport.ts) and the download is built here from the
 * route on screen (gpx.ts). An opened file is not sent; its line is, to check for closures and to plan.
 */
export function GpxPanel(props: Props) {
  const { route, routedPoints, points, planStatus, imported, onImport, fileOpener, onOpenFailed, onPick, onRefine, onFitting, getMap, onDownload, onDownloadCourse, onSendToGarmin, onSendToWahoo, loop = false, federal = [] } = props;
  // Send to Wahoo is shown only to a rider who connected Wahoo (Settings > Account): nobody else sees a new control.
  const [wahooOn, setWahooOn] = useState(false);
  const wahooOffered = onSendToWahoo !== undefined;
  useEffect(() => {
    if (!wahooOffered) return;
    let live = true;
    void readWahoo(window.location.origin).then((state) => live && setWahooOn(state?.connected === true));
    return () => {
      live = false;
    };
  }, [wahooOffered]);
  const [kept, setChoice] = useState(readChoice);
  // Go adds no control (the owner's rule): there, the file type is GPX and no choice is shown.
  const courses = onDownloadCourse !== undefined;
  const choice = courses ? kept : { ...kept, format: "gpx" as ExportFormat };
  const choose = (next: Partial<typeof choice>) => {
    const made = { ...kept, ...next };
    setChoice(made);
    keepChoice(made.format, made.profile);
  };
  // What the last course download fitted to the device, said in the status region below; a new route, another
  // file type or another device clears it.
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const pdf = choice.format === "pdf-sheet" || choice.format === "pdf-strip";
  const formatShort = pdf
    ? t("A cue sheet to print: on letter paper, or a strip for the handlebar.")
    : isLock(choice.format)
      ? t("The cues as pictures for your phone's lock screen, in parts.")
      : isCourse(choice.format)
        ? t("A course for your device, with Ride's turn cues.")
        : null;
  const formatMore = pdf
    ? t("A cue sheet is the route shown with Ride's cues, to print: the sheet on letter paper, the strip at actual size to cut out for the handlebar. Its credits are at the foot of every page.")
    : isLock(choice.format)
      ? t("The cue sheet as a picture for your phone's lock screen, with the clock's space at the top left clear. It comes as Part 1, Part 2 and on, downloaded one after another: a new part at each stop when the cues don't fit on one, and the credits last, on a part of their own.")
      : isCourse(choice.format)
        ? t("A course is the route shown with Ride's turn cues, fitted to the device. TCX carries the credits in its notes; FIT has no place for them but its name, which has them where the device leaves room: route data © OpenStreetMap contributors (ODbL).")
        : null;
  const [courseSaid, setCourseSaid] = useState<{ text: string; count: number } | null>(null);
  // Lock-screen images still to save, one per press of the same button ("Download part 2 of 6").
  const [parts, setParts] = useState<PartQueue | null>(null);
  useEffect(() => {
    setCourseSaid(null);
    setParts(null);
  }, [route, choice.format, choice.profile]);
  const sayCourse: Said = (made) => {
    setParts(typeof made === "string" ? null : made.queue && made.queue.next < made.queue.blobs.length ? made.queue : null);
    const text = typeof made === "string" ? made : made.line;
    setCourseSaid((s) => ({ text, count: (s?.count ?? 0) + 1 }));
  };
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState<Reading>({ kind: "idle" });
  const [showTrack, setShowTrack] = useState(true);
  const [fit, setFit] = useState<Fit | null>(null);
  // Points fitting took out because the route looped round for them, said once fitting ends
  // and for as long as the plan is the points it ended with.
  const [pruned, setPruned] = useState<{ count: number; points: LonLat[] } | null>(null);

  // An opened track is fitted in steps (gpxPlan.ts, nextFitStep): when the
  // route for the fitted points arrives, points go where it missed the track,
  // then points it had to loop round for are taken out, and the planner
  // routes again each time; a step that leaves the fit no better is undone.
  // It stops when nothing is left to try, or the rider changes the plan
  // themselves - their change is never overwritten.
  useEffect(() => {
    if (!fit) return;
    // A refusal ends it too: the rider has the error to act on, not a loop.
    if (!imported || !samePoints(points, fit.points) || planStatus === "error") {
      setFit(null);
      return;
    }
    if (!route || !samePoints(routedPoints, fit.points)) return;
    // The route is the file's own line (core/follow.py): there is nothing to fit.
    if (route.follows_file) {
      setFit(null);
      return;
    }
    // Fitted to the snapped line once the track is snapped, else to the file's own.
    const next = nextFitStep(fitLine(imported), fit, route.geometry.coordinates, route.leg_ends);
    if (!next) {
      setPruned({ count: prunedCount(fit), points: fit.points });
      setFit(null);
      return;
    }
    setFit(next);
    onRefine(next.points);
  }, [fit, imported, points, planStatus, route, routedPoints, onRefine]);
  const fitting = fit !== null;
  useEffect(() => {
    onFitting?.(fitting);
    // Gone mid-fit: the page is not left holding the route's sentence back.
    return () => onFitting?.(false);
  }, [fitting, onFitting]);

  // The file's own line, faint, under the route.
  const reference = imported && showTrack && imported.reference.length >= 2 ? imported.reference : null;
  useEffect(() => {
    const map = getMap();
    if (map) showReference(map, reference);
  }, [reference, getMap]);
  // Its named waypoints, with its line (the same switch), or on their own when it has no line to show.
  const marks = imported?.marks && (showTrack || imported.reference.length < 2) ? imported.marks : null;
  useEffect(() => {
    const map = getMap();
    if (map) showWaypoints(map, marks);
  }, [marks, getMap]);

  // Snapping the opened track to the map's ways (lib/gpxMatch.ts): said in the status region below. A new file
  // clears what was said about the last one.
  const snap = props.match;
  const importedRef = useRef(imported);
  importedRef.current = imported;
  const [snapping, setSnapping] = useState<{ kind: "running" } | { kind: "failed"; text: string } | null>(null);
  // Another file (its own text and line): the last one's line goes. The snapped plan keeps the file's.
  useEffect(() => setSnapping(null), [imported?.verbatim]);
  // Not while the route follows the file's line: that is already snapped to the map's ways (core/follow.py).
  const snappable = snap && imported?.source === "track" && imported.reference.length >= 2 && !imported.matched && !route?.follows_file;
  const snapTrack = async () => {
    if (!snap || !imported || snapping?.kind === "running") return;
    const file = imported;
    setSnapping({ kind: "running" });
    const outcome = await matchTrack(window.location.origin, file.reference, snap);
    // Another file opened meanwhile: this answer is about the last one.
    if (importedRef.current?.verbatim !== file.verbatim) return;
    if (!outcome.ok) {
      setSnapping({ kind: "failed", text: matchFailedSaid(outcome.message) });
      return;
    }
    setSnapping(null);
    const next = matchedPlan(file, outcome.line, outcome.share);
    setPruned(null);
    setFit(startFit(next.points));
    // The action goes once the track is snapped: the focus it had moves to the track's switch beside it.
    if (document.activeElement === snapRef.current) trackSwitchRef.current?.focus();
    snap.onMatched(next);
  };
  const snapRef = useRef<HTMLButtonElement>(null);
  const trackSwitchRef = useRef<HTMLInputElement>(null);

  const match = useMemo(() => {
    if (!imported || imported.reference.length < 2 || !route || fit) return null;
    return fidelityNotice(fidelity(imported.reference, route.geometry.coordinates), route.follows_file ? route.preset : undefined, route.follows_exactly === true);
  }, [imported, route, fit]);

  const open = async (file: File) => {
    setReading({ kind: "reading", name: file.name });
    const outcome = await importGpx(file, typeof Worker === "function" ? gpxWorker : null);
    if (outcome.ok) {
      setReading({ kind: "idle" });
      setShowTrack(true);
      setFit(outcome.plan.source === "track" ? startFit(outcome.plan.points) : null);
      setPruned(null);
      onImport(outcome.plan);
      frame(outcome.plan);
    } else {
      setReading({ kind: "error", message: outcome.message });
      onOpenFailed?.();
    }
  };

  // As this render has it, each time: App calls it later, from a press.
  useEffect(() => fileOpener?.((file) => void open(file)));

  // An opened file is shown whole, beside the panel rather than under it.
  // MapView moves only when a route leaves the view, and a file opened over
  // a wider view would otherwise be a speck in it.
  const frame = (plan: ImportedPlan) => {
    const map = getMap();
    const line = plan.reference.length >= 2 ? plan.reference : plan.points;
    if (!map || line.length < 2) return;
    const panel = document.querySelector(".panel")?.getBoundingClientRect();
    const narrow = window.matchMedia("(max-width: 720px)").matches;
    const padding = narrow
      ? { top: 40, left: 30, right: 30, bottom: (panel?.height ?? 0) + 90 }
      : { top: 60, bottom: 60, right: 60, left: (panel?.right ?? 0) + 40 };
    const [west, south, east, north] = bounds(line);
    map.fitBounds(
      [
        [west, south],
        [east, north],
      ],
      { padding, maxZoom: 15, duration: 600 },
    );
  };

  const download = () => {
    // The route was checked when part 1 was made; each further part is saved as it is.
    if (parts && isLock(choice.format)) {
      void withCourseFiles((files) => files.saveNextPart(parts)).then(sayCourse);
      return;
    }
    if (choice.format !== "gpx") {
      onDownloadCourse?.(choice.format, choice.profile, sayCourse);
      return;
    }
    if (onDownload) onDownload(sayCourse);
    else if (route) {
      downloadGpx(route, routedPoints, loop, federal);
      sayCourse(GPX_SAID_ROUTE);
    }
  };

  return (
    <section aria-labelledby="gpx-heading" className="gpx">
      {/* The GPX sheet's own heading names it (App.tsx); this one stays for the section's name. */}
      <h3 id="gpx-heading" className="visually-hidden">
        {t("Route file")}
      </h3>
      {courses && (
        <div className="gpx-format">
          <label className="select-setting">
            {t("File type")}
            <select value={choice.format} onChange={(event) => choose({ format: event.target.value as ExportFormat })}>
              {COMMON_FORMATS.map((format) => (
                <option key={format} value={format}>
                  {FORMAT_LABELS[format]}
                </option>
              ))}
              <optgroup label={t("Other file types")}>
                {OTHER_FORMATS.map((format) => (
                  <option key={format} value={format}>
                    {FORMAT_LABELS[format]}
                  </option>
                ))}
              </optgroup>
            </select>
          </label>
          {isCourse(choice.format) && (
            <label className="select-setting">
              {t("Device")}
              <select value={choice.profile} onChange={(event) => choose({ profile: event.target.value as DeviceProfileId })}>
                {DEVICE_PROFILES.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      <div className="actions">
        {/* aria-disabled, not disabled: the focus the file picker gives back stays here while the file
            is read, and a press then does nothing (review a11y-9). */}
        <button
          type="button"
          onClick={() => {
            if (reading.kind !== "reading") onPick?.();
            if (reading.kind !== "reading") input.current?.click();
          }}
          aria-disabled={reading.kind === "reading" || undefined}
        >
          {t("Open GPX…")}
        </button>
        <button type="button" onClick={download} disabled={choice.format === "gpx" ? !route && !imported?.verbatim : !route}>
          {parts ? parts.button : t("Download {format}", { format: FORMAT_WORDS[choice.format] })}
        </button>
        {onSendToGarmin && canSendToGarmin() && (
          <button type="button" onClick={() => onSendToGarmin(sayCourse)} disabled={!route}>
            {SEND_LABEL}
          </button>
        )}
        {onSendToWahoo && wahooOn && (
          <button type="button" onClick={() => onSendToWahoo(sayCourse)} disabled={!route}>
            {WAHOO_SEND_LABEL}
          </button>
        )}
      </div>
      <input
        ref={input}
        type="file"
        accept={gpxAccept()}
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          // The same file can be opened again after a change.
          event.target.value = "";
          if (file) void open(file);
        }}
      />
      <div role="status" aria-live="polite">
        {courseSaid && (
          <p key={courseSaid.count} className="hint gpx-course">
            {courseSaid.text}
          </p>
        )}
        {reading.kind === "reading" && <p className="loading">{t("Reading {name}…", { name: reading.name })}</p>}
        {reading.kind === "error" && (
          <p className="notice gpx-error">
            <strong>{t("Can't open that file.")}</strong> {reading.message.replace(OPENS_WHAT, t(OPENS_WHAT))}
          </p>
        )}
        {reading.kind === "idle" && imported && (
          <div className="gpx-import">
            {presetNotice(imported) && <p className="notice gpx-preset-gone">{presetNotice(imported)}</p>}
            {importSentences(imported).map((sentence) => (
              <p key={sentence} className="hint">
                {sentence}
              </p>
            ))}
            {match && pruned && pruned.count > 0 && samePoints(points, pruned.points) && (
              <p className="hint gpx-pruned">{prunedNotice(pruned.count)}</p>
            )}
            {match && <p className={match.warn ? "notice gpx-deviation" : "hint gpx-fidelity"}>{match.text}</p>}
            {match && route?.follows_file && againstTrafficNotice(route.against_traffic, route.follows_exactly === true) && (
              <p className="notice gpx-against">{againstTrafficNotice(route.against_traffic, route.follows_exactly === true)}</p>
            )}
            {snapping?.kind === "running" && <p className="loading gpx-snapping">{MATCHING_SAID}</p>}
            {snapping?.kind === "failed" && <p className="notice gpx-snap-failed">{snapping.text}</p>}
            {imported.matched && <p className="hint gpx-snapped">{matchedSaid(imported.matched)}</p>}
          </div>
        )}
      </div>
      {/* Fitting's progress, shown but out of the status region: each round is not read out, only the route it ends
          with (App holds the route's sentence back while it runs; the a11y review's a11y-5). */}
      {reading.kind === "idle" && imported && fit && ["loading", "waiting", "ok"].includes(planStatus) && (
        <p className="loading gpx-fitting">
          {fit.phase === "prune"
            ? t("Checking for points the route loops round to reach…")
            : fit.rounds === 0
              ? t("Routing the plan along the file's track…")
              : t("Adding points where the route left the track (round {round} of up to {rounds})…", { round: fit.rounds, rounds: REFINE_ROUNDS })}
        </p>
      )}
      {imported && imported.reference.length >= 2 && (
        <label className="toggle">
          <input ref={trackSwitchRef} type="checkbox" checked={showTrack} onChange={(event) => setShowTrack(event.target.checked)} />
          {t("Show the file's track on the map")}
        </label>
      )}
      {/* Offered only where the route parts from the file (or once on), so a file that follows cleanly shows nothing more. */}
      {snap?.onExact && imported && imported.reference.length >= 2 && (snap.exact || snap.offer || match?.warn || (route?.against_traffic?.length ?? 0) > 0) && (
        <>
          <label className="toggle">
            <input type="checkbox" checked={snap.exact === true} onChange={(event) => snap.onExact?.(event.target.checked)} />
            {FOLLOW_EXACT_SAID}
          </label>
          {snap.exact && <p className="hint gpx-exact">{FOLLOW_EXACT_HINT}</p>}
        </>
      )}
      {snappable && (
        <div className="actions gpx-snap">
          {/* aria-disabled while it runs, so the focus stays here (as Open GPX… does). */}
          <button ref={snapRef} type="button" className="secondary" onClick={() => void snapTrack()} aria-disabled={snapping?.kind === "running" || undefined} aria-describedby="gpx-snap-hint">
            {MATCH_ACTION}
          </button>
          <p id="gpx-snap-hint" className="hint">
            {MATCH_HINT}
          </p>
        </div>
      )}
      {/* One line, the rest behind an (i) (the owner, 2026-10-18: "still a wall of text"). */}
      <div className="setting-line gpx-privacy">
        <p className="hint">{FILE_PRIVACY_SHORT}</p>
        <InfoButton open={privacyOpen} onToggle={() => setPrivacyOpen((was) => !was)} controls="gpx-privacy-info" about="route files" />
      </div>
      {/* The file type's one line; its full words are behind the same (i) (backlog 2026-11-12, Plan: was 40 to 60 words). */}
      {formatShort && <p className="hint gpx-format-line">{formatShort}</p>}
      <div className="hint setting-info" id="gpx-privacy-info" hidden={!privacyOpen}>
        <p>{t("Files are read in this browser. The line is sent to check closures and plan; the file only if you save or share it. Opened and not edited, the download is that file as it came; otherwise it is the route shown, with its credits: © OpenStreetMap contributors (ODbL) and the traffic and elevation sources.")}</p>
        {formatMore && <p>{formatMore}</p>}
      </div>
    </section>
  );
}
