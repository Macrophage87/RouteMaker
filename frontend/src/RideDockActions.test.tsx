import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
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
  rva: ["Live map", "https://rvabikes.com/map", "https://rvabikes.com/map"],
  indego: shops("Indego", "com.bicycletransit.indego", 1071466134),
  danville: MOVATIC, chestertown: MOVATIC, susquecycle: MOVATIC, hershey: MOVATIC, lancaster: MOVATIC, wyoways: MOVATIC,
  meadville: shops("Koloni", "com.kolonishare", 1265110043),
};

test("at each system's dock the button opens its own app on the rider's phone, or its live map", async () => {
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
