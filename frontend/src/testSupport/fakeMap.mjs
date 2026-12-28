/**
 * maplibre-gl for a test that renders the whole App (openApp.ts): the real module, with a Map that draws nothing (Node has
 * no WebGL). It keeps its camera, its pan limits and its listeners; every other call is answered with nothing.
 */
import * as real from "maplibre-gl/dist/maplibre-gl.mjs";
export * from "maplibre-gl/dist/maplibre-gl.mjs";

/** The maps made, newest last, for a test to read. */
export const maps = (globalThis.fakeMaps ??= []);

class FakeMap {
  constructor(options) {
    this.options = options;
    this.center = real.LngLat.convert(options.center ?? [0, 0]);
    this.zoom = options.zoom;
    this.maxBounds = options.maxBounds;
    this.listeners = new globalThis.Map();
    this.canvas = document.createElement("canvas");
    options.container.append(this.canvas);
    maps.push(this);
  }
  on(type, layer, listener) {
    const f = listener ?? layer;
    if (typeof f === "function" && listener === undefined) this.listeners.set(type, [...(this.listeners.get(type) ?? []), f]);
    return this;
  }
  once(type, layer, listener) {
    return this.on(type, layer, listener);
  }
  off(type, layer, listener) {
    const f = listener ?? layer;
    this.listeners.set(type, (this.listeners.get(type) ?? []).filter((g) => g !== f));
    return this;
  }
  fire(type, event = {}) {
    for (const f of this.listeners.get(type) ?? []) f({ type, target: this, ...event });
    return this;
  }
  getContainer() { return this.options.container; }
  getCanvas() { return this.canvas; }
  getCanvasContainer() { return this.options.container; }
  getCenter() { return this.center; }
  getZoom() { return this.zoom; }
  getBearing() { return 0; }
  getPitch() { return 0; }
  getPadding() { return this.padding ?? { top: 0, right: 0, bottom: 0, left: 0 }; }
  getBounds() { return new real.LngLatBounds([this.center.lng - 0.1, this.center.lat - 0.1], [this.center.lng + 0.1, this.center.lat + 0.1]); }
  getStyle() { return { version: 8, sources: {}, layers: [] }; }
  getLayersOrder() { return []; }
  setMaxBounds(bounds) { this.maxBounds = bounds; return this; }
  jumpTo(to) { if (to.center) this.center = real.LngLat.convert(to.center); if (to.zoom) this.zoom = to.zoom; return this; }
  // Its padding stays on the map, as MapLibre's does.
  easeTo(to) { if (to.padding) this.padding = to.padding; return this.jumpTo(to); }
  flyTo(to) { return this.jumpTo(to); }
  project() { return new real.Point(0, 0); }
  unproject() { return this.center; }
  queryRenderedFeatures() { return []; }
  querySourceFeatures() { return []; }
  isStyleLoaded() { return true; }
  loaded() { return true; }
}

/** The markers and popups on the maps now. */
export const drawn = (globalThis.fakeMarkers ??= new Set());

/** A marker or a popup: its element, kept off the map. */
class FakeMarker {
  constructor(options = {}) { this.element = options.element ?? document.createElement("div"); }
  setLngLat(at) { this.at = real.LngLat.convert(at); return this; }
  getLngLat() { return this.at; }
  getElement() { return this.element; }
  addTo() { drawn.add(this.element); return this; }
  remove() { drawn.delete(this.element); return this; }
}

/** Every method not above: a map answers undefined (no layer, no source, nothing drawn), a marker itself. */
const loose = (Class, other) =>
  new Proxy(Class, {
    construct(target, args) {
      const made = new Proxy(new target(...args), {
        get: (it, key) => (key in it || typeof key === "symbol" || key === "then" ? it[key] : () => (other ? made : undefined)),
      });
      return made;
    },
  });

export const Map = loose(FakeMap, false);
export const Marker = loose(FakeMarker, true);
export const Popup = loose(FakeMarker, true);
