/**
 * Each bikeshare's own app, for its button at the dock (Stephen, 2026-12-27: "patch that in", and "Add in each time we
 * add a bikeshare"). Capital Bikeshare's is not here: its feed has each dock's link (lib/dockApp.ts). Indego's feed has
 * links too, but they lead only to a BCycle page, not its own app, so the one here is used instead.
 *
 * The app is named as the rider's phone names it. Each is the one the operator's own page tells riders to get
 * (docs/SOURCES.md, "Apps at the dock"). A shop's page has an Open button where the app is installed; Movatic's link is
 * its own, which its site declares for the app on both phones, and leads to the shop without it.
 *
 * Kept out of KNOWN_OPERATORS: only a ride needs these, and that list is in the first load.
 */
import type { AppLinks } from "./dockApp.ts";

export interface BikeshareApp {
  name: string;
  links: AppLinks;
}

const shops = (name: string, android: string, ios: number, web: string): BikeshareApp => ({
  name,
  links: { android: `https://play.google.com/store/apps/details?id=${android}`, ios: `https://apps.apple.com/us/app/id${ios}`, web },
});

/** Run by Tandem Mobility, whose systems all use this app. */
const MOVATIC: BikeshareApp = { name: "Movatic", links: { web: "https://qr.movatic.co/movatic" } };

export const BIKESHARE_APPS: Readonly<Record<string, BikeshareApp>> = {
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
