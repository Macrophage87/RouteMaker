/**
 * Reads an opened GPX file off the page's thread, so a 20 MB track does not
 * hold the map. The file comes from the rider's own disk and goes nowhere:
 * this worker makes no request.
 */
import type { ImportJob } from "./gpxImport.ts";
import { importJob } from "./gpxRead.ts";

self.onmessage = async (event: MessageEvent<ImportJob>) => {
  self.postMessage(await importJob(event.data));
};
