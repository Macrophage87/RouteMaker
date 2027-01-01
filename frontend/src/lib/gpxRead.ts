/** What reads a GPX file's bytes into a plan, on the page or in the worker (gpxImport.ts loads it on first use). */
import { MAX_GPX_BYTES } from "./gpx.ts";
import { GpxError, filled, parseGpx, type Phrase } from "./gpxParse.ts";
import { setCoverageRings } from "./geo.ts";
import { OPENS_WHAT, type ImportJob, type ImportOutcome } from "./gpxImport.ts";
import { ImportError, planFromGpx, verbatimTrack } from "./gpxPlan.ts";

/** Why the file was not opened, for the page to word (gpxImport.ts worded): a worker has no catalog. */
const unread = (...phrases: Phrase[]): ImportOutcome => ({ ok: false, message: phrases.map(filled).join(" "), phrases });

/** Anything unexpected is still a sentence, not a stack trace. */
function failure(error: unknown): ImportOutcome {
  if (error instanceof GpxError && error.code === "not-gpx") return unread(error.phrase, { english: OPENS_WHAT });
  if (error instanceof GpxError || error instanceof ImportError) return unread(error.phrase);
  return unread({ english: "The file could not be read as GPX." }, { english: OPENS_WHAT });
}

export async function readGpx(file: Blob): Promise<ImportOutcome> {
  if (file.size > MAX_GPX_BYTES) return unread({ english: "The file is larger than 20 MB." });
  try {
    const text = await file.text();
    const parsed = parseGpx(text);
    // The file itself is kept beside the plan, for a verbatim export and a saved route.
    return { ok: true, plan: { ...planFromGpx(parsed), verbatim: { text, track: verbatimTrack(parsed) } } };
  } catch (error) {
    return failure(error);
  }
}

/** The worker's side: the file read with the page's areas. */
export function importJob({ file, areas }: ImportJob): Promise<ImportOutcome> {
  if (areas) setCoverageRings(areas);
  return readGpx(file);
}
