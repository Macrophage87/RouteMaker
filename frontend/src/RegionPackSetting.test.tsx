// Settings' maps for no signal, the popout, as the rider sees it (rendered, not read as source).
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RegionPackDialog } from "./RegionPackDialog.tsx";
import { downloadPack, type KeptPack, type PackInfo, type PackList } from "./lib/regionPack.ts";

const MB = 1024 * 1024;
const square = (w: number, s: number, e: number, n: number): [number, number][] => [[w, s], [e, s], [e, n], [w, n], [w, s]];
const area = (w: number, s: number, e: number, n: number, far = false) => ({ shape: [[square(w, s, e, n)]], far });
const packOf = (id: string, name: string, mb: number, shape: PackInfo["area"], replaces: string[] = []): PackInfo => ({
  id,
  name,
  bytes: mb * MB,
  sha256: id,
  url: `/offline-packs/x/${id}.json.gz`,
  area: shape,
  replaces,
});
const LIST: PackList = {
  buildId: "20261220T125405Z",
  levelFactor: [1],
  levelFactors: null,
  box: [-78.05, 38.2, -76.02, 39.72],
  packs: [
    packOf("dc-nova", "Washington and Northern Virginia", 32, area(-78.05, 38.2, -76.95, 39.1), ["beltway", "nova", "all"]),
    packOf("baltimore-somd", "Baltimore and Southern Maryland", 28, area(-76.95, 38.2, -76.02, 39.72), ["baltimore", "rest", "all"]),
    packOf("frederick-cumberland", "Frederick to Cumberland", 17, area(-79.49, 39.1, -76.95, 39.72), ["nw-exurbs", "md-west", "all"]),
    packOf("pittsburgh", "Greater Pittsburgh", 20, area(-80.53, 39.43, -78.6, 41.18)),
    packOf("va-central-valley", "Central Virginia and Shenandoah Valley", 29, area(-79.49, 37.1, -76.02, 38.2), ["va-central", "va-valley"]),
    packOf("southwest-florida", "Southwest Florida", 15, area(-82.75, 25.65, -80.7, 27.45, true)),
  ],
};
const kept = (id: string, bytes: number, name = id): KeptPack => ({ id, name, buildId: LIST.buildId, bytes, sha256: id, levelFactor: [1], key: id });

const popout = (list: PackList | null, onPhone: KeptPack[]) =>
  render(<RegionPackDialog open list={list} kept={onPhone} onClose={() => undefined} onKept={() => undefined} />);

/** Each row's words as shown: its number (none for one off the map), its name and its line. */
const rows = (screen: Awaited<ReturnType<typeof popout>>) =>
  [...screen.container.ownerDocument.querySelectorAll(".region-pack-list li")].map((li) => (li.textContent ?? "").replace(/\s+/g, " ").trim());

test("nothing kept: says so, shows the map of the five areas, each with its size and Download, and Download all of them", async () => {
  const screen = await popout(LIST, []);
  const text = screen.text();
  assert.match(text, /None on this phone/);
  assert.ok(screen.get("img", "Map of the areas"));
  assert.deepEqual(rows(screen), [
    "1Washington and Northern Virginia32 MBDownload",
    "2Baltimore and Southern Maryland28 MBDownload",
    "3Frederick to Cumberland17 MBDownload",
    "4Greater Pittsburgh20 MBDownload",
    "5Central Virginia and Shenandoah Valley29 MBDownload",
    "Southwest Florida15 MBDownload",
  ]);
  assert.ok(screen.button("Download Frederick to Cumberland"));
  // Every area, Southwest Florida too: 141 MB.
  assert.ok(screen.button("Download all (141 MB)"));
  assert.equal(screen.all("button", "Delete all").length, 0, "nothing to delete");
  assert.equal(screen.all("button", /Everything/).length, 0, "no whole-map pack");
});

test("two areas kept: what is on the phone, the map's date, Delete for each, Download all of the rest, and Delete all", async () => {
  const screen = await popout(LIST, [kept("dc-nova", 32 * MB), kept("pittsburgh", 20 * MB)]);
  const text = screen.text();
  assert.match(text, /On this phone: 52 MB/);
  assert.match(text, /Map of Dec 20, 2026/);
  assert.ok(screen.button("Delete Washington and Northern Virginia"));
  assert.ok(screen.button("Delete Greater Pittsburgh"));
  assert.ok(screen.button("Download Baltimore and Southern Maryland"));
  assert.ok(screen.button("Download all (89 MB)"));
  assert.ok(screen.button("Delete all"));
});

test("every area kept: no Download all", async () => {
  const screen = await popout(
    LIST,
    LIST.packs.map((p) => kept(p.id, p.bytes)),
  );
  assert.equal(screen.all("button", /^Download/).length, 0);
  assert.ok(screen.button("Delete all"));
});

test("a pack kept from an earlier map is listed, unnumbered, with its Delete, until today's are in", async () => {
  const screen = await popout(LIST, [kept("all", 70 * MB, "Everything")]);
  assert.equal(rows(screen).at(-1), "EverythingOn this phone · 70 MBDelete");
  assert.ok(screen.button("Delete Everything"));
  assert.ok(screen.button("Download Washington and Northern Virginia"));
});

test("no signal: the kept areas are still shown and can be deleted", async () => {
  const screen = await popout(null, [kept("dc-nova", 32 * MB, "Washington and Northern Virginia")]);
  assert.match(screen.text(), /Needs a signal to list the maps/);
  assert.ok(screen.button("Delete Washington and Northern Virginia"));
  assert.equal(screen.all("button", /^Download/).length, 0);
});

test("while Download all runs, it says so and the areas being fetched wait (none kept twice); a kept area can still be deleted", async () => {
  let land!: () => void;
  const held = new Promise<void>((done) => (land = done));
  const fetcher = (async () => {
    await held;
    return new Response("x");
  }) as unknown as typeof fetch;
  const store = { put: async () => undefined, get: async () => null, delete: async () => undefined };
  const missing = LIST.packs.filter((p) => p.id !== "dc-nova");
  const done = missing.map((p) => downloadPack(p, LIST, fetcher, store));
  const screen = await popout(LIST, [kept("dc-nova", 32 * MB)]);
  assert.equal(screen.button("Downloading…").getAttribute("aria-disabled"), "true", "marked, not disabled, so focus stays");
  assert.equal(screen.button("Download Greater Pittsburgh").getAttribute("aria-disabled"), "true");
  assert.match(screen.text(), /Waiting…/);
  const del = screen.button("Delete Washington and Northern Virginia");
  assert.equal(del.getAttribute("aria-disabled"), "false");
  land();
  await Promise.all(done);
});
