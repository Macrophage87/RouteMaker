/**
 * Reading a GPX file: in this browser, in a Web Worker where there is one. Reading sends nothing: a track is a record of
 * where someone rides. Opened on the map, its line goes to the closure check and the planner; the file itself goes only
 * when it is saved or shared (lib/gpxAdd.ts, App's Save route and Share).
 */
import { tEs } from "./i18n.ts";
import { MAX_GPX_BYTES } from "./gpx.ts";
import { servedRings } from "./geo.ts";
import type { ImportedPlan } from "./gpxPlan.ts";
import type { Phrase } from "./gpxParse.ts";

export type ImportOutcome = { ok: true; plan: ImportedPlan } | { ok: false; message: string; phrases?: readonly Phrase[] };

/** An outcome in the page's language: the reader's sentences, which come in English with their places apart (gpxRead.ts). */
function worded(outcome: ImportOutcome): ImportOutcome {
  if (outcome.ok || !outcome.phrases) return outcome;
  return { ok: false, message: outcome.phrases.map(({ english, vars }) => tEs(english, vars)).join(" ") };
}

/** The file picker's filter, where it is used. */
export const GPX_ACCEPT = ".gpx,application/gpx+xml";

/**
 * The file picker's filter. Android's picker (the phone app's and Chrome's) filters by MIME type alone,
 * and a downloaded GPX file there is usually labelled application/octet-stream, so with the filter every
 * GPX file in Downloads is greyed out (the owner, 2026-10-23: "I can't open any GPX files on my phone").
 * On Android any file can be picked; readGpx says in a sentence when it is not GPX. A tablet in Chrome's
 * "Desktop site" mode does not say Android and keeps the filter.
 */
export function gpxAccept(userAgent: string = globalThis.navigator?.userAgent ?? ""): string | undefined {
  return /Android/i.test(userAgent) ? undefined : GPX_ACCEPT;
}

/**
 * What a wrong file is told it may be instead: on Android the picker has no filter (gpxAccept), so the sentence says
 * what is read (backlog 2026-11-12, Plan). TCX and FIT are not read yet.
 */
export const OPENS_WHAT = "RouteMaker opens GPX files (.gpx), such as a route or ride exported from another app.";

/** The whole import, from the file's bytes to a plan. The reader is loaded on first use (the first-load budget). */
export async function readGpx(file: Blob): Promise<ImportOutcome> {
  let reader: typeof import("./gpxRead.ts");
  try {
    reader = await import("./gpxRead.ts");
  } catch {
    return { ok: false, message: tEs("The file could not be opened. Reload the page and try again.") };
  }
  return worded(await reader.readGpx(file));
}

type WorkerLike = {
  onmessage: ((event: MessageEvent<ImportOutcome>) => void) | null;
  onerror: ((event: unknown) => void) | null;
  postMessage: (message: ImportJob) => void;
  terminate: () => void;
};

/** What the worker is sent: the file, and the map's areas, which it has no other way to know (null: not known yet). */
export interface ImportJob {
  file: Blob;
  areas: ReturnType<typeof servedRings>;
}

/**
 * Read `file` in a worker made by `makeWorker`, or here on the page when no
 * worker can be made or the worker fails.
 */
export async function importGpx(file: Blob, makeWorker: (() => WorkerLike) | null): Promise<ImportOutcome> {
  if (file.size > MAX_GPX_BYTES) return { ok: false, message: tEs("The file is larger than 20 MB.") };
  let worker: WorkerLike | null = null;
  try {
    worker = makeWorker ? makeWorker() : null;
  } catch {
    worker = null;
  }
  if (!worker) return readGpx(file);
  const running = worker;
  const answer = await new Promise<ImportOutcome | null>((resolve) => {
    running.onmessage = (event) => resolve(event.data);
    running.onerror = () => resolve(null);
    running.postMessage({ file, areas: servedRings() });
  });
  running.terminate();
  return answer ? worded(answer) : readGpx(file);
}

/** The browser's worker for this module's import, as Vite bundles it. */
export function gpxWorker(): WorkerLike {
  return new Worker(new URL("./gpxWorker.ts", import.meta.url), { type: "module" }) as unknown as WorkerLike;
}
