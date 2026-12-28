/**
 * Each bikeshare's own app, for its button at the dock (Stephen, 2026-12-27: "patch that in", and "Add in each time we
 * add a bikeshare"). The feeds' own links (GBFS `rental_uris`) are not used: Capital Bikeshare's is the one below at every
 * dock, Indego's lead only to a BCycle web page, and the others have none.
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

/** A phone opens its own kind's link, else the web's; a computer, which has no app, the web's. */
export interface BikeshareApp {
  name: string;
  web: string;
  android?: string;
  ios?: string;
}

const shops = (name: string, android: string, ios: number, web: string): BikeshareApp => ({
  name,
  web,
  android: `https://play.google.com/store/apps/details?id=${android}`,
  ios: `https://apps.apple.com/us/app/id${ios}`,
});

/** Run by Tandem Mobility, whose systems all use this app. */
const MOVATIC: BikeshareApp = { name: "Movatic", web: "https://qr.movatic.co/movatic" };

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
};

type Device = Pick<Navigator, "userAgent"> & Partial<Pick<Navigator, "platform" | "maxTouchPoints">>;

export function appLinkFor(app: BikeshareApp, device: Device = navigator): string {
  if (isIos(device.userAgent, device.platform, device.maxTouchPoints)) return app.ios ?? app.web;
  return (/Android/i.test(device.userAgent) && app.android) || app.web;
}
