import { test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "./testSupport/render.ts";
import { RideDockActions } from "./RideDockActions.tsx";
import { KNOWN_OPERATORS } from "./lib/bikeshareDocks.ts";

const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/131.0 Mobile";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X)";
const MOVATIC = ["Movatic App", "https://qr.movatic.co/movatic", "https://qr.movatic.co/movatic"];
const shops = (name: string, android: string, ios: number) => [`${name} App`, `https://play.google.com/store/apps/details?id=${android}`, `https://apps.apple.com/us/app/id${ios}`];
/** The button's words, and where it leads on Android and on an iPhone: written out, not read from the table. */
const BUTTONS: Record<string, string[]> = {
  cabi: ["Capital Bikeshare App", "https://dc.lft.to/lastmile_qr_scan", "https://dc.lft.to/lastmile_qr_scan"],
  pogoh: shops("PBSC", "pbsc.bikes", 557237724),
  rva: shops("RVA Bike Share", "com.bewegen.richmond", 1457731848),
  indego: shops("Indego", "com.bicycletransit.indego", 1071466134),
  danville: MOVATIC, chestertown: MOVATIC, susquecycle: MOVATIC, hershey: MOVATIC, lancaster: MOVATIC, wyoways: MOVATIC,
  meadville: shops("Koloni", "com.kolonishare", 1265110043),
  citibike: ["Citi Bike App", "https://bkn.lft.to/lastmile_qr_scan", "https://bkn.lft.to/lastmile_qr_scan"],
  bluebikes: ["Bluebikes App", "https://bos.lft.to/lastmile_qr_scan", "https://bos.lft.to/lastmile_qr_scan"],
  wolfride: shops("PBSC", "pbsc.bikes", 557237724),
  mover: shops("Project MOVER", "com.dropmobility.projectmover", 6556875503),
  newhaven: shops("Ride New Haven", "com.dropmobility.newhaven", 6504540818),
  valleybike: shops("ValleyBike", "com.dropmobility.pioneervalley", 6499554314),
  cdphp: shops("CDPHP Cycle!", "com.dropmobility.cdphp", 1659089659),
  ithaca: shops("Ithaca Bikeshare", "com.dropmobility.ithaca", 1621136867),
  minuteman: MOVATIC, port: MOVATIC, portland: MOVATIC,
  reddy: shops("Social Bicycles", "com.socialbicycles.app", 641497286),
};

test("at each system's dock the button opens its own app on the rider's phone", async () => {
  assert.deepEqual(Object.keys(BUTTONS).sort(), KNOWN_OPERATORS.map((o) => o.id).sort(), "a new system's link is written out here too");
  const own = Object.getOwnPropertyDescriptor(navigator, "userAgent");
  try {
    for (const [i, phone] of [ANDROID, IPHONE].entries()) {
      Object.defineProperty(navigator, "userAgent", { value: phone, configurable: true });
      for (const [id, [words, ...links]] of Object.entries(BUTTONS)) {
        const s = await render(<RideDockActions system={id} />);
        const button = s.container.querySelector("a");
        assert.deepEqual([button?.textContent, button?.getAttribute("href")], [words, links[i]], id);
        await s.unmount();
      }
    }
  } finally {
    if (own) Object.defineProperty(navigator, "userAgent", own);
    else delete (navigator as never as Record<string, unknown>).userAgent;
  }
});

test("in our Android app the button opens the installed app; without it, or in an older version, the link", async () => {
  const scope = globalThis as { Capacitor?: unknown };
  const opened: unknown[][] = [];
  let refuse = false;
  const shell = (plugins: string[]) => ({
    isNativePlatform: () => true,
    isPluginAvailable: (name: string) => plugins.includes(name),
    nativePromise: async (...call: unknown[]) => {
      opened.push(call);
      if (refuse) throw new Error("refused");
    },
    nativeCallback: () => "",
  });
  /** Whether the tap was left to the link. */
  const tap = async (system: string) => {
    const s = await render(<RideDockActions system={system} />);
    let followed = false;
    const see = (e: Event) => {
      followed = !e.defaultPrevented;
      e.preventDefault();
    };
    window.addEventListener("click", see);
    await click(s.container.querySelector("a")!);
    window.removeEventListener("click", see);
    await s.unmount();
    return followed;
  };
  const open = window.open;
  const windows: unknown[] = [];
  window.open = ((url: string) => (windows.push(url), null)) as typeof window.open;
  try {
    assert.equal(await tap("indego"), true, "in a browser");
    scope.Capacitor = shell(["RouteMakerFiles"]);
    assert.equal(await tap("indego"), true, "an app from before the plugin");
    scope.Capacitor = shell(["RouteMakerApps"]);
    assert.equal(await tap("cabi"), true, "its link opens the scanner");
    assert.deepEqual(opened, []);
    assert.equal(await tap("indego"), false);
    assert.equal(await tap("hershey"), false);
    assert.deepEqual(opened, [["RouteMakerApps", "open", { app: "com.bicycletransit.indego" }], ["RouteMakerApps", "open", { app: "com.movatic.userapp" }]]);
    assert.deepEqual(windows, []);
    refuse = true;
    await tap("indego");
    assert.deepEqual(windows, ["https://www.rideindego.com/how-it-works/"], "a refused call still opens the link");
  } finally {
    delete scope.Capacitor;
    window.open = open;
  }
});
