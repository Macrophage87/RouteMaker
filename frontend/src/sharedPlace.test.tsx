// A place shared to RouteMaker, or a map link pasted in a search box (lib/sharedLocation.ts), as the rider sees it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { openApp, plannedRoute } from "./testSupport/openApp.ts";
import { render } from "./testSupport/render.ts";
import { waitFor } from "./testSupport/cellSite.ts";
import { PlaceSearch } from "./PlaceSearch.tsx";
import { GeoGate } from "./lib/geocode.ts";

const LINK = "https://www.google.com/maps/place/Lincoln+Memorial/@38.88,-77.06,17z/data=!3d38.8892686!4d-77.050176";

const paste = (text: string) =>
  act(async () => {
    const event = new Event("paste", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "clipboardData", { value: { getData: () => text } });
    document.querySelector("input")!.dispatchEvent(event);
  });

test("a pasted link longer than the box is read whole, and its place is listed; other words are left to the box", async () => {
  await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => undefined} onPick={() => {}} />);
  await paste("Union Station");
  assert.equal(document.querySelectorAll("[role=option]").length, 0);
  await paste(LINK.replace("/data", `/${"x".repeat(300)}/data`));
  assert.match(document.querySelector("[role=option]")!.textContent!, /^Lincoln Memorial/);
});

test("a short link that does not open says so in a status region that was there before its words", async () => {
  globalThis.fetch = (async () => new Response("{}", { status: 502 })) as typeof fetch;
  const screen = await render(<PlaceSearch variant="go" pointCount={0} full={false} gate={new GeoGate()} bias={() => undefined} onPick={() => {}} />);
  const regions = [...document.querySelectorAll("[role=status]")];
  await paste("https://maps.app.goo.gl/AbC123");
  await waitFor(() => assert.ok(regions.some((r) => r.isConnected && /That link did not open/.test(r.textContent!)), screen.text()));
});

const site = (path: string, body: any) => {
  if (path === "/api/route") return plannedRoute(body.points.map((p: any) => (Array.isArray(p) ? p : [p.lon, p.lat])));
  if (path.startsWith("/api/geocode")) return { results: [], attribution: [] };
  return null;
};

test("a place shared to the app is Go's destination, from Plan too", async () => {
  const page = await openApp({ mode: "plan", hash: "?geo=geo%3A38.8892686%2C-77.050176%3Fq%3D38.8892686%2C-77.050176(Lincoln%20Memorial)", answer: site });
  await page.until(() => /Lincoln Memorial/.test(page.text()));
  assert.equal(window.location.search, "");
  assert.equal(sessionStorage.getItem("routemaker.tab-mode"), "go");
});

test("a shared address with no map point is put in Where to? and searched, once", async () => {
  const page = await openApp({ mode: "plan", hash: "?share_text=geo%3A0%2C0%3Fq%3DUnion%2BStation", answer: site });
  const box = () => page.all("combobox", "Where to?")[0] as HTMLInputElement | undefined;
  const searches = () => page.asked.filter((r) => r.path.startsWith("/api/geocode?q=Union+Station"));
  await page.until(() => box()?.value === "Union Station" && searches().length > 0);
  await page.wait(500);
  assert.equal(searches().length, 1);
});
