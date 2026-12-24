/**
 * Load route's Add GPX (the design of 2026-12-24): the files picked are read in this browser, and once Save to my routes
 * is pressed each is sent as a saved route, its text as it came. Nothing is sent before that press. A file cannot be
 * kept planned here (no route is asked for), so its row has no climb or quiet share, and it is planned when opened, on
 * the ride type and followed as chosen (lib/loadRoute.ts withFollow and keptChoice).
 */
import { rideAfterImport } from "./gpxEdit.ts";
import { gpxWorker, importGpx } from "./gpxImport.ts";
import type { ImportedPlan } from "./gpxPlan.ts";
import { startDials } from "./dials.ts";
import { encodePlan } from "./planHash.ts";
import { importedKinds } from "./pointKinds.ts";
import { FULL_HEADING, MADE_ROOM_SAID, MAX_SAVED, NAME_MAX, SAVE_FAILED, gpxSave, saveRoute, type SaveBody, type SavedSummary } from "./savedRoutes.ts";
import { withFollow, withGpxChoice, type GpxChoice } from "./loadRoute.ts";
import { t } from "./i18n.ts";

/** Most a save may weigh, its file's text and line together (core.accounts.ROUTE_MAX_BYTES). */
export const SAVE_MAX_BYTES = 4 * 1024 * 1024;

/** A file read: its row's name, and its plan. */
export interface GpxFileRead {
  file: File;
  name: string;
  plan: ImportedPlan;
}

/** A row's name: the title the file gives itself or its track, else the file's own name. */
export function gpxRowName(file: Pick<File, "name">, plan: Pick<ImportedPlan, "name">): string {
  const clean = (text: string | undefined) => (text ?? "").replace(/\s+/g, " ").trim().slice(0, NAME_MAX).trim();
  return clean(plan.name) || clean(file.name.replace(/\.gpx$/i, "")) || "GPX";
}

/** Why a file could not be read: the one line said, and the reader's own sentence. */
export interface GpxFileBad {
  said: string;
  why: string;
}

/** Reads the files one after another. */
export async function readGpxFiles(files: readonly File[]): Promise<(GpxFileRead | GpxFileBad)[]> {
  const out: (GpxFileRead | GpxFileBad)[] = [];
  for (const file of files) {
    const read = await importGpx(file, typeof Worker === "function" ? gpxWorker : null);
    out.push(read.ok ? { file, name: gpxRowName(file, read.plan), plan: read.plan } : { said: t("Can't open {name}.", { name: file.name }), why: read.message });
  }
  return out;
}

/** The save of one file, on the ride type and followed as chosen. Its link names the file's own points and nothing of
 * the plan now on the page. */
export function addBody(read: GpxFileRead, choice: GpxChoice): SaveBody {
  const { points, pointNames, verbatim } = read.plan;
  const { preset, dials } = rideAfterImport(withGpxChoice(read.plan, choice), { preset: choice.preset, dials: startDials(choice.preset) });
  const kinds = importedKinds(pointNames, points.length);
  const body = gpxSave(read.name, verbatim?.text ?? "", verbatim?.track ?? [], points, preset, dials);
  const hash = encodePlan(points, preset, dials, kinds.vias, [], kinds.names, "q", [], new Map(), read.plan.pointDetails ?? new Map(), []);
  return { ...body, inputs: { ...body.inputs, hash: withFollow(hash, choice.exact) } };
}

/** Why a file cannot be saved at all, in one line; "" where it can. */
function cannotSave(name: string, body: SaveBody): string {
  if (body.line.length < 2) return t("{name} has no line to save.", { name });
  return new Blob([JSON.stringify(body)]).size > SAVE_MAX_BYTES ? t("{name} is too big to save.", { name }) : "";
}

/** A saved file of the same name and the same length to a metre: most likely this one. The list holds no more of a
 * file than that, and reading each whole file to compare would download them all. */
export function looksSaved<R extends Pick<SavedSummary, "name" | "source" | "distance_m">>(body: Pick<SaveBody, "name" | "distance_m">, saved: readonly R[]): R | null {
  return saved.find((r) => r.source === "gpx" && r.name === body.name && Math.abs(r.distance_m - body.distance_m) <= 1) ?? null;
}

export interface Sorted {
  /** The files that can be saved, in the order picked. */
  ready: GpxFileRead[];
  /** One line for each that cannot, or for them all where they do not fit. */
  notes: string[];
  /** The saved route the first one left out looks like. */
  like: SavedSummary | null;
}

/** Which of the files can be saved beside the routes the account has. All or none where they do not all fit: a save past
 * the cap deletes an archived route, which is never done for a batch. */
export function sortFiles(reads: readonly GpxFileRead[], saved: readonly SavedSummary[], choice: GpxChoice, max = MAX_SAVED): Sorted {
  const ready: GpxFileRead[] = [];
  const notes: string[] = [];
  let like: SavedSummary | null = null;
  const taken: Pick<SaveBody, "name" | "distance_m" | "source">[] = [];
  for (const read of reads) {
    const body = addBody(read, choice);
    const why = cannotSave(read.name, body);
    if (why) {
      notes.push(why);
      continue;
    }
    const { name, distance_m, source } = body;
    const same = looksSaved(body, saved);
    if (same || looksSaved(body, taken)) {
      like ??= same;
      notes.push(t("{name} looks already saved.", { name: same?.archived_at ? `${name} (${t("Archived")})` : name }));
      continue;
    }
    taken.push({ name, distance_m, source });
    ready.push(read);
  }
  const room = Math.max(0, max - saved.length);
  if (ready.length > room) {
    notes.push(room === 0 ? `${FULL_HEADING()}.` : t("Only {n} more fit. None were saved.", { n: room }));
    return { ready: [], notes, like };
  }
  return { ready, notes, like };
}

export interface Added {
  routes: SavedSummary[];
  /** The files not saved, for another try. */
  left: GpxFileRead[];
  notes: string[];
}

/**
 * Sends the files one at a time, the last first, so the first one picked ends on top of the list. Stops when the
 * server cannot be reached or the account fills up, and when `live` says the rider has left.
 */
export async function saveFiles(origin: string, reads: readonly GpxFileRead[], choice: GpxChoice, on: { live: () => boolean; saving: (name: string) => void; saved: (route: SavedSummary) => void }): Promise<Added> {
  const out: Added = { routes: [], left: [], notes: [] };
  let stopped = false;
  for (const read of [...reads].reverse()) {
    if (stopped || !on.live()) {
      out.left.unshift(read);
      continue;
    }
    on.saving(read.name);
    const outcome = await saveRoute(origin, addBody(read, choice));
    if (outcome.ok) {
      out.routes.unshift(outcome.route);
      on.saved(outcome.route);
      // Filled up meanwhile in another tab: said, and no second archived route goes for this batch.
      if (outcome.route.made_room) {
        out.notes.push(MADE_ROOM_SAID(outcome.route.made_room.name));
        stopped = true;
      }
      continue;
    }
    out.left.unshift(read);
    stopped = outcome.full || outcome.message === SAVE_FAILED();
    if (!out.notes.includes(outcome.message)) out.notes.push(outcome.message);
  }
  if (out.routes.length > 0) out.notes.push(...out.left.map((read) => t("{name} was not saved.", { name: read.name })));
  return out;
}

/** "Added Sunday loop." or "Added 3 routes." */
export function addedSaid(routes: readonly Pick<SavedSummary, "name">[]): string {
  return routes.length === 1 ? t("Added {name}.", { name: routes[0].name }) : t("Added {n} routes.", { n: routes.length });
}

/** What the questions are about: the file's name, or how many. */
export function filesTitle(reads: readonly GpxFileRead[]): string {
  return reads.length === 1 ? reads[0].name : t("{n} files", { n: reads.length });
}
