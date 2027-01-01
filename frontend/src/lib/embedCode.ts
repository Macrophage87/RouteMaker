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
import { t, tEs } from "./i18n.ts";
import type { Home } from "./myGo.ts";
import type { SaveBody } from "./savedRoutes.ts";
import { previewImageOk } from "./sharedRoutes.ts";

export const EMBED_LABEL = (): string => t("Copy embed code");
export const EMBED_HINT = (): string => t("For your website, with stress, trails and topo if on.");
export const EMBED_COPIED = (): string => t("Embed code copied. Paste it into your page's HTML.");
export const EMBED_COPY_FAILED = (): string => t("Could not copy the code. Select it below and copy it.");
export const EMBED_HOME = (): string => t("Routes that start, end or stop at Home can't be embedded.");
export const EMBED_NOT_KEPT = (): string => t("Route not saved, so the code won't work. Try again.");

/** The map layers an embed can show (post/embedLayers.ts), as its address names them. */
export const EMBED_LAYERS = ["stress", "mtb", "topo"] as const;
export type EmbedLayer = (typeof EMBED_LAYERS)[number];

/** The layers an embed's address asks for (`?layers=stress,topo`); anything else in it is left out. */
export function embedLayers(search: string): EmbedLayer[] {
  const asked = new URLSearchParams(search).get("layers")?.split(",") ?? [];
  return EMBED_LAYERS.filter((layer) => asked.includes(layer));
}

/** The code: full width, and loaded only once a reader scrolls near it. Its title is what a screen reader says. */
export function embedCode(origin: string, id: string, distanceM: number, layers: readonly EmbedLayer[] = []): string {
  const query = layers.length > 0 ? `?layers=${layers.join(",")}` : "";
  const title = tEs("Route map, {distance}", { distance: formatDistance(distanceM) });
  return `<iframe src="${origin}/embed/${id}${query}" title="${title}" width="100%" height="450" style="border:0" loading="lazy"></iframe>`;
}

export const isEmbedCode = (text: string): boolean => text.startsWith("<iframe ");

export interface EmbedPress {
  origin: string;
  /** What Share would keep now, or null while the route is not settled. */
  save: Pick<SaveBody, "line" | "inputs" | "distance_m"> | null;
  /** What to say while `save` is null (lib/planFirst.ts). */
  wait: string;
  home: Home | null;
  /** Those on in the rider's map now. */
  layers: readonly EmbedLayer[];
  /** Sends the line to be kept (once per line); null where it cannot be (too large). */
  keep: () => { id: string; kept: Promise<boolean> } | null;
  /** The line was not kept: the next press sends it again. */
  notKept: () => void;
  copy: (text: string) => Promise<boolean>;
}

/** The press: what to say, and the code to show for copying by hand ("" with none). */
export async function embedPressed({ origin, save, wait, home, layers, keep, notKept, copy }: EmbedPress): Promise<{ said: string; box: string }> {
  if (!save) return { said: wait, box: "" };
  // As if signed out, so Home is checked here as well as by the server.
  if (!previewImageOk(save.line, save.inputs.points, home, false)) return { said: EMBED_HOME(), box: "" };
  const line = keep();
  if (!line) return { said: EMBED_NOT_KEPT(), box: "" };
  const code = embedCode(origin, line.id, save.distance_m, layers);
  // Inside the press, before the line is known to be kept: a browser refuses the clipboard after a wait.
  const copied = await copy(code);
  if (!(await line.kept)) {
    notKept();
    return { said: EMBED_NOT_KEPT(), box: "" };
  }
  return copied ? { said: EMBED_COPIED(), box: "" } : { said: EMBED_COPY_FAILED(), box: code };
}
