/**
 * The link from a dock into its operator's own app (Stephen, 2026-12-25: "show a link to the respective bikeshare app
 * when they are at a dock"). It is the operator's, from its feed (GBFS `rental_uris`, core/gbfs.py app_links): on a
 * phone with the app it opens there (Capital Bikeshare's opens its unlock scanner), without it the operator's web page.
 * A system whose feed has no working link has its app in lib/bikeshareApps.ts. Outside data, so it is checked here too, and opened exactly as given:
 * nothing of the rider's is added to it.
 */
import { isIos } from "./installOffer.ts";

export interface AppLinks {
  android?: string;
  ios?: string;
  web?: string;
}

/** A plain https address with no sign-in or port in it, or undefined. */
function plainHttps(value: unknown): string | undefined {
  if (typeof value !== "string" || value.length > 500) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && !url.port ? url.href : undefined;
  } catch {
    return undefined;
  }
}

/** The answer's `app_links`, checked; undefined where none holds. */
export function appLinks(value: unknown): AppLinks | undefined {
  if (!value || typeof value !== "object") return undefined;
  const given = value as Record<string, unknown>;
  const links: AppLinks = { android: plainHttps(given.android), ios: plainHttps(given.ios), web: plainHttps(given.web) };
  return links.android || links.ios || links.web ? links : undefined;
}

type Device = Pick<Navigator, "userAgent"> & Partial<Pick<Navigator, "platform" | "maxTouchPoints">>;

/** This phone's link: its own kind, else the web's. A computer has no app: whichever there is opens the operator's page. */
export function appLinkFor(links: AppLinks | undefined, device: Device | undefined = globalThis.navigator): string | null {
  if (!links || !device) return null;
  if (isIos(device.userAgent, device.platform, device.maxTouchPoints)) return links.ios ?? links.web ?? null;
  if (/Android/i.test(device.userAgent)) return links.android ?? links.web ?? null;
  return links.web ?? links.android ?? links.ios ?? null;
}
