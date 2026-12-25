/**
 * The route's files other than GPX, and Send to Garmin and Send to Wahoo: FIT and TCX courses, PDF cue sheets and
 * lock-screen images, made in this browser. Loaded on first use (GpxPanel.tsx courseFiles), as its writers are only
 * needed after a press; the Featured routes post's page (src/post/postPage.tsx) imports it at once.
 */
import type { RouteResponse } from "./lib/api.ts";
import type { LonLat } from "./lib/geo.ts";
import type { FileFormat, Made, PartQueue } from "./GpxPanel.tsx";
import { elevationsAlong, exportName } from "./lib/gpxText.ts";
import { VIA_MARKS, stopNames, viaIndices } from "./lib/pointKinds.ts";
import { compileCourse, courseFileName, courseLine, courseParts, partsLine } from "./lib/course.ts";
import { deviceProfile, type DeviceProfileId } from "./lib/deviceProfiles.ts";
import { writeFit } from "./lib/fit.ts";
import { writeTcx } from "./lib/tcx.ts";
import { FILE_CHOOSER, browserSendEnv, courseTrimmed, handFile, sendCourse, toBase64 } from "./lib/sendToGarmin.ts";
import { SENDING, readGarmin, sendDirect } from "./lib/garminLink.ts";
import { SENDING as WAHOO_SENDING, handWahooFile, sendToWahoo } from "./lib/wahooLink.ts";
import { cueSheetFileName, cueSheetLine, type CueSheetKind } from "./lib/cueSheetPdf.ts";
import { lockCancelledLine, lockPartButton, lockPartLine, lockScreenFileNames, lockScreenLine, lockSharedLine } from "./lib/lockScreen.ts";
import { renderLockScreens } from "./app/lockScreenRender.ts";
import { t } from "./lib/i18n.ts";
import { nativeBridge } from "./lib/nativeShell.ts";

/** Save bytes or text as a file (the browser's download). */
function saveFile(body: BlobPart, type: string, fileName: string): void {
  const blob = new Blob([body], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/**
 * Save a file of the Plan file sheet: the browser's download, or in the phone app, where a download does nothing,
 * Android's "Open with" list (lib/sendToGarmin.ts handFile). Answers the line to say: what was made, after the hand
 * line in the app, or only why it was not handed, so nothing claims a file that was not saved.
 */
async function keepFile(body: Uint8Array<ArrayBuffer> | Blob | string, type: string, fileName: string, line: string): Promise<{ line: string; kept: boolean }> {
  const bytes = typeof body === "string" ? new TextEncoder().encode(body) : body instanceof Blob ? new Uint8Array(await body.arrayBuffer()) : body;
  const handed = await handFile(bytes, fileName);
  if (handed === null) {
    saveFile(body, type, fileName);
    return { line, kept: true };
  }
  return handed === FILE_CHOOSER ? { line: `${handed} ${line}`, kept: true } : { line: handed, kept: false };
}

/** The PDF cue sheets, by file type (lib/cueSheetPdf.ts). */
const PRINTS = { "pdf-sheet": "sheet", "pdf-strip": "strip" } as const satisfies Partial<Record<FileFormat, CueSheetKind>>;

/** Said where the lock-screen image could not be drawn (the canvas refused it). */
export const LOCK_IMAGE_FAILED = t("Could not make the cue sheet image. Try again, or use the PDF handlebar strip.");

/**
 * The lock-screen images: one is saved; several go to the share sheet together where the browser can share files
 * (a phone's, which is where they are wanted), and otherwise part 1 is saved and the button saves each next part.
 * The line says only what was actually saved or sent.
 */
async function downloadLockScreens(route: RouteResponse, vias: readonly number[], stops: ReadonlyMap<number, string>, dark = false): Promise<Made> {
  try {
    const { pages, blobs } = await renderLockScreens(route, vias, stops, dark);
    const names = lockScreenFileNames(route, blobs.length);
    if (blobs.length === 1) return (await keepFile(blobs[0], "image/png", names[0], lockScreenLine(pages))).line;
    const cues = pages.reduce((n, p) => n + p.cues, 0);
    const queue = (next: number): PartQueue => ({ blobs, names, next, cues, button: lockPartButton(next, blobs.length) });
    // The phone app: part 1 to the "Open with" list, and the button hands each next part (a WebView shares no files).
    if (nativeBridge()) {
      const first = await keepFile(blobs[0], "image/png", names[0], lockPartLine(1, blobs.length, cues));
      return { line: first.line, queue: first.kept ? queue(1) : null };
    }
    const files = blobs.map((b, i) => new File([b], names[i], { type: "image/png" }));
    if (typeof navigator.canShare === "function" && navigator.canShare({ files })) {
      try {
        await navigator.share({ files });
        return { line: lockSharedLine(blobs.length, cues), queue: null };
      } catch (error) {
        if ((error as Error)?.name === "AbortError") return { line: lockCancelledLine(blobs.length), queue: queue(0) };
        // Refused (no gesture left after drawing, say): saved one at a time instead.
      }
    }
    saveFile(blobs[0], "image/png", names[0]);
    return { line: lockPartLine(1, blobs.length, cues), queue: queue(1) };
  } catch {
    return LOCK_IMAGE_FAILED;
  }
}

/** Save a queue's next part (Download part 2 of 6). Not handed (the phone app could not): the same part is offered again. */
export async function saveNextPart(queue: PartQueue): Promise<Made> {
  const saved = queue.next + 1;
  const made = await keepFile(queue.blobs[queue.next], "image/png", queue.names[queue.next], lockPartLine(saved, queue.blobs.length, queue.cues));
  const next = made.kept ? saved : queue.next;
  return { line: made.line, queue: { ...queue, next, button: lockPartButton(next, queue.blobs.length) } };
}

/**
 * Download the route shown as a FIT or TCX course fitted to a device profile (lib/course.ts), or as a PDF cue sheet
 * (lib/cueSheetPdf.ts), and return the one line saying what was made. Its cues are Ride's; its via points are not
 * cues, as in Ride.
 */
export async function downloadCourse(route: RouteResponse, routedPoints: LonLat[], format: FileFormat, profile: DeviceProfileId): Promise<Made> {
  const vias = viaIndices(routedPoints, VIA_MARKS.isVia);
  // The stops' own names, on every export (the owner, 2026-11-10: "make sure stops are listed").
  const stops = stopNames(routedPoints, VIA_MARKS.nameOf, VIA_MARKS.isVia, route.loop != null);
  if (format === "png-lock" || format === "png-lock-dark") return downloadLockScreens(route, vias, stops, format === "png-lock-dark");
  if (format === "pdf-sheet" || format === "pdf-strip") {
    const kind = PRINTS[format];
    // The PDF writer is loaded only now (lib/cueSheetDocument.ts): it stays out of the first load (size budget).
    const { cueSheetDocument } = await import("./lib/cueSheetDocument.ts");
    const made = cueSheetDocument(route, kind, vias, stops);
    return (await keepFile(made.bytes, "application/pdf", cueSheetFileName(route, kind), cueSheetLine(route, kind, vias, made.pages, stops))).line;
  }
  const course = compileCourse(route, deviceProfile(profile), format, vias, stops);
  // More cues it must keep than the device shows: a file for each part that fits (courseParts).
  const parts = courseParts(course);
  const line = parts.length > 1 ? partsLine(parts) : courseLine(course);
  let kept = { line, kept: true };
  for (const part of parts) {
    const fileName = courseFileName(route, format, parts.length > 1 ? part.trim.part?.index : undefined);
    kept = format === "fit"
      ? await keepFile(writeFit(part), "application/vnd.ant.fit", fileName, line)
      : await keepFile(writeTcx(part), "application/vnd.garmin.tcx+xml", fileName, line);
    if (!kept.kept) break;
  }
  return kept.line;
}

/**
 * Send to Garmin. With Garmin connected in Settings (lib/garminLink.ts), the route's line goes to Garmin Connect
 * directly as a course, named as saved, and a saved route sent again updates its course; where Garmin refuses it,
 * cannot be reached, or is no longer connected, the file goes as below, after the reason. A second press while one send runs is ignored. Otherwise (lib/sendToGarmin.ts) it is a
 * FIT course for a Garmin Edge, handed to the phone for Garmin Connect; the line says what happened, with what
 * fitting it left out, if anything. A course with more cues it must keep than the unit shows is not handed on: its
 * line says to download the course, which comes in parts (courseParts).
 */
let sending = false;

export async function sendCourseToGarmin(
  route: RouteResponse,
  routedPoints: LonLat[],
  savedRoute: { id: number; name: string } | null = null,
  origin = window.location.origin,
): Promise<string> {
  if (sending) return SENDING;
  sending = true;
  try {
    return await sendOnce(route, routedPoints, savedRoute, origin);
  } finally {
    sending = false;
  }
}

async function sendOnce(route: RouteResponse, routedPoints: LonLat[], savedRoute: { id: number; name: string } | null, origin: string): Promise<string> {
  const state = await readGarmin(origin);
  let ended = "";
  if (state?.connected) {
    const outcome = await sendDirect(origin, { name: savedRoute?.name ?? exportName(route), preset: route.preset, line: lineWithHeights(route), saved_route: savedRoute?.id ?? null });
    if ("said" in outcome) return outcome.said;
    ended = `${outcome.asFile} `;
  }
  const course = compileCourse(route, deviceProfile("garmin-edge"), "fit", viaIndices(routedPoints, VIA_MARKS.isVia), stopNames(routedPoints, VIA_MARKS.nameOf, VIA_MARKS.isVia, route.loop != null));
  // Not handed on: the line says to download the course in parts, and nothing claims a file went.
  if (course.trim.protectedOver) return courseLine(course);
  const line = await sendCourse(writeFit(course), courseFileName(route, "fit"), browserSendEnv((bytes, type, name) => saveFile(bytes, type, name)));
  return ended + (courseTrimmed(course) ? `${line} ${courseLine(course)}` : line);
}

/** The route's line as [lon, lat, ele] where its height is known: what Garmin and Wahoo are sent beside the course. */
function lineWithHeights(route: RouteResponse): ([number, number] | [number, number, number])[] {
  const elevations = elevationsAlong(route.geometry.coordinates, route.profile);
  return route.geometry.coordinates.map(([lon, lat], i) => {
    const ele = elevations[i];
    return typeof ele === "number" && Number.isFinite(ele) ? [lon, lat, ele] : [lon, lat];
  });
}

/**
 * Send to Wahoo (lib/wahooLink.ts), offered once Wahoo is connected: the route as a FIT course fitted to the Wahoo
 * profile, with its turn cues, added to the rider's Wahoo app, named as saved; a saved route sent again updates
 * it. Where Wahoo refuses it, cannot be reached, or is no longer connected, the FIT course is saved instead, after
 * the reason, for the Wahoo app to open (in the phone app, handed to Android's "Open with" list). A course with more
 * cues it must keep than the unit shows is not sent: its line says to download the course, which comes in parts.
 */
let sendingWahoo = false;

/** The route as a FIT course for a Wahoo, with its stops named. */
function wahooCourse(route: RouteResponse, routedPoints: LonLat[]) {
  return compileCourse(route, deviceProfile("wahoo"), "fit", viaIndices(routedPoints, VIA_MARKS.isVia), stopNames(routedPoints, VIA_MARKS.nameOf, VIA_MARKS.isVia, route.loop != null));
}

export async function sendCourseToWahoo(
  route: RouteResponse,
  routedPoints: LonLat[],
  savedRoute: { id: number; name: string } | null = null,
  origin = window.location.origin,
): Promise<string> {
  if (sendingWahoo) return WAHOO_SENDING;
  sendingWahoo = true;
  try {
    const course = wahooCourse(route, routedPoints);
    if (course.trim.protectedOver) return courseLine(course);
    const bytes = writeFit(course);
    const outcome = await sendToWahoo(origin, { name: savedRoute?.name ?? exportName(route), line: lineWithHeights(route), fit: toBase64(bytes), saved_route: savedRoute?.id ?? null });
    const trimmed = courseTrimmed(course) ? ` ${courseLine(course)}` : "";
    if ("said" in outcome) return outcome.said + trimmed;
    // Saved in a browser; in the phone app, handed to Android's "Open with" list (a WebView downloads nothing).
    const asFile = await handWahooFile(bytes, courseFileName(route, "fit"), browserSendEnv((b, type, name) => saveFile(b, type, name)));
    return `${outcome.asFile} ${asFile}${trimmed}`;
  } finally {
    sendingWahoo = false;
  }
}

/**
 * The Wahoo FIT course handed on as a file alone: a Featured routes post's Send to Wahoo (src/post/postPage.tsx) when
 * no Wahoo account is connected, where sendCourseToWahoo would first ask Wahoo and fail.
 */
export async function handCourseToWahoo(route: RouteResponse, routedPoints: LonLat[]): Promise<string> {
  const course = wahooCourse(route, routedPoints);
  if (course.trim.protectedOver) return courseLine(course);
  const line = await handWahooFile(writeFit(course), courseFileName(route, "fit"), browserSendEnv((b, type, name) => saveFile(b, type, name)));
  return courseTrimmed(course) ? `${line} ${courseLine(course)}` : line;
}
