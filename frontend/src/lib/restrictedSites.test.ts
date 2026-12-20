import { test } from "node:test";
import assert from "node:assert/strict";
import {
  GATED_KIND,
  GATED_MIN_ZOOM,
  GATED_STYLE,
  NO_PUBLIC_ACCESS,
  RESTRICTED_EDGE_LAYER,
  RESTRICTED_HATCH_IMAGE,
  RESTRICTED_HATCH_LAYER,
  RESTRICTED_LABEL_LAYER,
  RESTRICTED_SOURCE_ID,
  RESTRICTED_TINT_LAYER,
  addRestrictedSites,
  hatchImage,
  restrictedDarkPaint,
  restrictedLayers,
  restrictedLightPaint,
} from "./restrictedSites.ts";
import { featureFilter } from "@maplibre/maplibre-gl-style-spec";
import { overlayDarkPaint, overlayLightPaint } from "./mapFlavour.ts";
import { BASEMAP_SOURCE_ID } from "./mapStyle.ts";

function stub(layers: Array<{ id: string; type: string; source?: string }>) {
  const added: Array<{ layer: { id: string; type: string }; before?: string }> = [];
  const sources = new Map<string, object>();
  const images = new Set<string>();
  return {
    added,
    map: {
      getSource: (id: string) => sources.get(id),
      addSource: (id: string, source: object) => void sources.set(id, source),
      getStyle: () => ({ layers }),
      addLayer: (layer: object, before?: string) => void added.push({ layer: layer as { id: string; type: string }, before }),
      hasImage: (id: string) => images.has(id),
      addImage: (id: string) => void images.add(id),
    },
  };
}

test("closed sites: washes, hatches and edges the sites under the labels, and names them under the overlays", () => {
    const { map, added } = stub([
      { id: "earth", type: "fill" },
      { id: "roads", type: "line" },
      { id: "places", type: "symbol" },
      { id: "stress-lines", type: "line" },
    ]);
    assert.equal(addRestrictedSites(map, "/assets/x.json", false, new Set(["stress-lines"])), true);
    assert.deepEqual(added.map((a) => [a.layer.id, a.before]), [
      [RESTRICTED_TINT_LAYER, "places"],
      ["restricted-sites-hatch", "places"],
      [RESTRICTED_EDGE_LAYER, "places"],
      [RESTRICTED_LABEL_LAYER, "stress-lines"],
    ]);
    assert.deepEqual(map.getSource(RESTRICTED_SOURCE_ID), { type: "geojson", data: "/assets/x.json" });
    assert.equal(map.hasImage(RESTRICTED_HATCH_IMAGE), true);
    // Once only.
    assert.equal(addRestrictedSites(map, "/assets/x.json", false), false);
  });

test("closed sites: with the contours added first, still over the base map's roads, under its first label", () => {
  // 2026-12-20 (#1810): the contours' labels sit under the base map's roads; a layer put under them is hidden.
  const base = (id: string, type: string) => ({ id, type, source: BASEMAP_SOURCE_ID });
  const { map, added } = stub([
    base("earth", "fill"),
    { id: "topo-100-label", type: "symbol", source: "topo-contours" },
    base("roads", "line"),
    base("places", "symbol"),
  ]);
  addRestrictedSites(map, "/assets/x.json", false);
  for (const a of added) if (a.layer.id !== RESTRICTED_LABEL_LAYER) assert.equal(a.before, "places", a.layer.id);
});

test("closed sites: says 'No public access' under the name, and dashes the edge (a cue beyond colour)", () => {
    const layers = restrictedLayers(false);
    const label = layers.find((l) => l.id === RESTRICTED_LABEL_LAYER) as { layout: Record<string, unknown> };
    assert.ok((JSON.stringify(label.layout["text-field"])).includes(NO_PUBLIC_ACCESS));
    const edge = layers.find((l) => l.id === RESTRICTED_EDGE_LAYER) as { paint: Record<string, unknown> };
    assert.deepEqual(edge.paint["line-dasharray"], [3, 2]);
  });

test("closed sites: no names on a city-wide view; the name from zoom 13, 'No public access' from 14, a small piece from 15", () => {
    const label = restrictedLayers(false).find((l) => l.id === RESTRICTED_LABEL_LAYER) as {
      minzoom: number;
      layout: Record<string, unknown>;
    };
    assert.equal(label.minzoom, 13);
    const field = label.layout["text-field"] as unknown[];
    const small = ["==", ["get", "small"], true];
    assert.deepEqual(field.slice(0, 2), ["step", ["zoom"]]);
    // 13-14: the name alone, none on a small piece.
    assert.deepEqual(field[2], ["case", small, "", ["get", "name"]]);
    // 14-15: the name and 'No public access', still none on a small piece.
    assert.equal(field[3], 14);
    assert.deepEqual((field[4] as unknown[]).slice(0, 3), ["case", small, ""]);
    assert.ok(JSON.stringify(field[4]).includes(NO_PUBLIC_ACCESS));
    // 15 on: both lines on every piece.
    assert.equal(field[5], 15);
    assert.equal((field[6] as unknown[])[0], "format");
    assert.ok(JSON.stringify(field[6]).includes(NO_PUBLIC_ACCESS));
    // The shading stays from zoom 10.
    assert.equal((restrictedLayers(false).find((l) => l.id === RESTRICTED_TINT_LAYER) as { minzoom: number }).minzoom, 10);
  });

test("closed sites: repaints for the dark map and back", () => {
    const dark = overlayDarkPaint();
    const light = overlayLightPaint();
    for (const id of Object.keys(restrictedDarkPaint())) {
      assert.ok(dark[id] !== undefined);
      assert.ok(light.find((l) => l.id === id) !== undefined);
    }
    // A light wash over the base map, for either kind: [match, kind, gated, its opacity, the others'].
    const opacity = restrictedLightPaint()[0].paint["fill-opacity"] as unknown[];
    assert.ok((opacity[3] as number) < 0.2 && (opacity[4] as number) < 0.2);
  });

test("closed sites: draws a striped tile", () => {
    const tile = hatchImage([1, 2, 3, 4]);
    assert.equal(tile.width * tile.height * 4, tile.data.length);
    assert.deepEqual(Array.from(tile.data.slice(0, 4)), [1, 2, 3, 4]);
    assert.deepEqual(Array.from(tile.data.slice(4, 8)), [0, 0, 0, 0]);
  });


test("closed sites: a gated community is washed and edged in its own colour, on both maps", () => {
  for (const dark of [false, true]) {
    const layers = restrictedLayers(dark);
    const tint = layers.find((l) => l.id === RESTRICTED_TINT_LAYER) as { paint: Record<string, unknown> };
    const edge = layers.find((l) => l.id === RESTRICTED_EDGE_LAYER) as { paint: Record<string, unknown> };
    const g = dark ? GATED_STYLE.dark : GATED_STYLE.light;
    assert.deepEqual(tint.paint["fill-color"], ["match", ["get", "kind"], GATED_KIND, g.tint, dark ? "#000000" : "#6b6b78"]);
    assert.deepEqual((edge.paint["line-color"] as unknown[]).slice(0, 4), ["match", ["get", "kind"], GATED_KIND, g.edge]);
    assert.notEqual(g.tint, dark ? "#000000" : "#6b6b78");
  }
});

test("closed sites: a gated community is drawn from zoom 14, the other sites from 10", () => {
  // The owner, 2026-12-04: zoomed out, the small gated lanes "look like noise".
  assert.equal(GATED_MIN_ZOOM, 14);
  for (const id of [RESTRICTED_TINT_LAYER, RESTRICTED_HATCH_LAYER, RESTRICTED_EDGE_LAYER]) {
    const layer = restrictedLayers(false).find((l) => l.id === id) as { minzoom: number; filter: unknown };
    assert.equal(layer.minzoom, 10);
    const shown = featureFilter(layer.filter as never, "layers[0].filter");
    const at = (zoom: number, kind: string) =>
      shown.filter({ zoom }, { type: 3, properties: { kind }, geometry: [] } as never);
    assert.equal(at(13, GATED_KIND), false);
    assert.equal(at(14, GATED_KIND), true);
    assert.equal(at(10, "military"), true);
  }
});
