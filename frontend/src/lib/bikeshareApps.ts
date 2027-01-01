/**
 * Each bikeshare's own app, for its button at the dock (Stephen, 2026-12-27: "patch that in", and "Add in each time we
 * add a bikeshare"). The feeds' own links (GBFS `rental_uris`) are not used: Lyft's (Capital Bikeshare,
 * Citi Bike, Bluebikes) are the ones below at every dock, Indego's lead only to a BCycle web page, the others have none.
 *
 * Two companies each list an app for Richmond: this is the one its own site gives (Stephen looked, 2026-12-27).
 *
 * The app is named as the rider's phone names it. Each is the one the operator's own page tells riders to get
 * (docs/SOURCES.md, "Apps at the dock"). A shop's page has an Open button where the app is installed; Movatic's link is
 * its own, which its site declares for the app on both phones, and leads to the shop without it.
 *
 * Kept out of KNOWN_OPERATORS: only a ride needs these, and that list is in the first load.
 */
import { isIos } from "./installOffer.ts";
import { nativeBridge, type CapacitorBridge } from "./nativeShell.ts";

/** A phone opens its own kind's link, else the web's; a computer, which has no app, the web's. */
export interface BikeshareApp {
  name: string;
  web: string;
  /** Its Android package, also named in our Android app's manifest (<queries>). Not Lyft's: their links open the scanner. */
  android?: string;
  ios?: string;
  /** `web` is the app's own link, better than its shop page in a browser on Android. */
  ownLink?: boolean;
}

const shops = (name: string, android: string, ios: number, web: string): BikeshareApp => ({
  name,
  web,
  android,
  ios: `https://apps.apple.com/us/app/id${ios}`,
});

/** Run by Tandem Mobility, whose systems all use this app. */
const MOVATIC: BikeshareApp = { name: "Movatic", web: "https://qr.movatic.co/movatic", android: "com.movatic.userapp", ownLink: true };

export const BIKESHARE_APPS: Readonly<Record<string, BikeshareApp>> = {
  // Opens its unlock scanner, or its website without the app (Stephen's Android phone, 2026-12-25).
  cabi: { name: "Capital Bikeshare", web: "https://dc.lft.to/lastmile_qr_scan" },
  pogoh: shops("PBSC", "pbsc.bikes", 557237724, "https://pogoh.com/how-it-works/"),
  rva: shops("RVA Bike Share", "com.bewegen.richmond", 1457731848, "https://rvabikes.com/map"),
  indego: shops("Indego", "com.bicycletransit.indego", 1071466134, "https://www.rideindego.com/how-it-works/"),
  danville: MOVATIC,
  chestertown: MOVATIC,
  susquecycle: MOVATIC,
  hershey: MOVATIC,
  lancaster: MOVATIC,
  wyoways: MOVATIC,
  meadville: shops("Koloni", "com.kolonishare", 1265110043, "https://www.catabus.org/bike-share"),
  // Run by Lyft, as Capital Bikeshare is: each feed's own link at every dock, the same scanner's.
  citibike: { name: "Citi Bike", web: "https://bkn.lft.to/lastmile_qr_scan" },
  bluebikes: { name: "Bluebikes", web: "https://bos.lft.to/lastmile_qr_scan" },
  wolfride: shops("PBSC", "pbsc.bikes", 557237724, "https://www.stonybrook.edu/mobility-and-parking/transportation/sustainability/bike-share.html"),
  mover: shops("Project MOVER", "com.dropmobility.projectmover", 6556875503, "https://www.projectmover.com/"),
  newhaven: shops("Ride New Haven", "com.dropmobility.newhaven", 6504540818, "https://ridenewhaven.com/"),
  // Its own site's address led nowhere on 2027-01-01.
  valleybike: shops("ValleyBike", "com.dropmobility.pioneervalley", 6499554314, "https://play.google.com/store/apps/details?id=com.dropmobility.pioneervalley"),
  cdphp: shops("CDPHP Cycle!", "com.dropmobility.cdphp", 1659089659, "https://www.cdphpcycle.org/"),
  ithaca: shops("Ithaca Bikeshare", "com.dropmobility.ithaca", 1621136867, "https://ithacabikeshare.org/"),
  minuteman: MOVATIC,
  port: MOVATIC,
  portland: MOVATIC,
  reddy: shops("Social Bicycles", "com.socialbicycles.app", 641497286, "https://reddybikeshare.socialbicycles.com/"),
};

type Device = Pick<Navigator, "userAgent"> & Partial<Pick<Navigator, "platform" | "maxTouchPoints">>;

export function appLinkFor(app: BikeshareApp, device: Device = navigator): string {
  if (isIos(device.userAgent, device.platform, device.maxTouchPoints)) return app.ios ?? app.web;
  if (app.android && !app.ownLink && /Android/i.test(device.userAgent)) return `https://play.google.com/store/apps/details?id=${app.android}`;
  return app.web;
}

/** The Android app's plugin (mobile/android/.../AppsPlugin.java). An older app has none. */
export const APPS_PLUGIN = "RouteMakerApps";

/**
 * In our Android app, opens the bikeshare's app itself, or its store page if it isn't installed (Stephen, 2026-12-27).
 * False where that can't be done, for the button's link to open as usual.
 */
export function openInstalled(app: BikeshareApp, bridge: CapacitorBridge | null = nativeBridge()): boolean {
  if (!app.android || bridge?.isPluginAvailable?.(APPS_PLUGIN) !== true) return false;
  void bridge.nativePromise(APPS_PLUGIN, "open", { app: app.android }).catch(() => window.open(appLinkFor(app), "_blank", "noopener"));
  return true;
}
