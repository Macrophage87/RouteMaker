/**
 * Copy embed code (the owner, 2026-12-26: "Can our drawn maps be embedded in other websites?"), a choice of Plan's
 * Share: the exact line is kept as Share keeps it (lib/sharedRoutes.ts), and an <iframe> of its map page
 * (core/route_embed.py, `/embed/<id>`) is copied, for the rider to paste into a page of their own. The link's fragment,
 * with the plan's inputs or a Group Ride's secret, is never in it.
 *
 * The page names the shared link, which opens the whole line, so a route that starts, ends or stops at Home is refused
 * rather than cut, as Share as image refuses its QR code.
 */
import { formatDistance } from "./format.ts";
import { t } from "./i18n.ts";
import type { Home } from "./myGo.ts";
import type { SaveBody } from "./savedRoutes.ts";
import { previewImageOk } from "./sharedRoutes.ts";

export const EMBED_LABEL = (): string => t("Copy embed code");
export const EMBED_HINT = (): string => t("A live map for your website.");
export const EMBED_COPIED = (): string => t("Embed code copied. Paste it into your page's HTML.");
export const EMBED_COPY_FAILED = (): string => t("Could not copy the code. Select it below and copy it.");
export const EMBED_WAIT = (): string => t("Not ready yet. Try again once the route shows.");
export const EMBED_HOME = (): string => t("This route starts, ends or stops at Home, so it can't be embedded.");
export const EMBED_NOT_KEPT = (): string => t("Could not save the route, so the code won't work. Try again.");

/** The code: full width, and loaded only once a reader scrolls near it. Its title is what a screen reader says. */
export function embedCode(origin: string, id: string, distanceM: number): string {
  return `<iframe src="${origin}/embed/${id}" title="Route map, ${formatDistance(distanceM)}" width="100%" height="450" style="border:0" loading="lazy"></iframe>`;
}

export const isEmbedCode = (text: string): boolean => text.startsWith("<iframe ");

export interface EmbedPress {
  origin: string;
  /** What Share would keep now, or null while the route is not settled. */
  save: Pick<SaveBody, "line" | "inputs" | "distance_m"> | null;
  home: Home | null;
  /** Sends the line to be kept (once per line); null where it cannot be (too large). */
  keep: () => { id: string; kept: Promise<boolean> } | null;
  /** The line was not kept: the next press sends it again. */
  notKept: () => void;
  copy: (text: string) => Promise<boolean>;
}

/** The press: what to say, and the code to show for copying by hand ("" with none). */
export async function embedPressed({ origin, save, home, keep, notKept, copy }: EmbedPress): Promise<{ said: string; box: string }> {
  if (!save) return { said: EMBED_WAIT(), box: "" };
  // As if signed out, so Home is checked here as well as by the server.
  if (!previewImageOk(save.line, save.inputs.points, home, false)) return { said: EMBED_HOME(), box: "" };
  const line = keep();
  if (!line) return { said: EMBED_NOT_KEPT(), box: "" };
  const code = embedCode(origin, line.id, save.distance_m);
  // Inside the press, before the line is known to be kept: a browser refuses the clipboard after a wait.
  const copied = await copy(code);
  if (!(await line.kept)) {
    notKept();
    return { said: EMBED_NOT_KEPT(), box: "" };
  }
  return copied ? { said: EMBED_COPIED(), box: "" } : { said: EMBED_COPY_FAILED(), box: code };
}
