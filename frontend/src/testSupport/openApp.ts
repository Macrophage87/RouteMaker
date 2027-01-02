/**
 * Opens the whole App at an address, as a visitor's browser does: the plan in the address and what an earlier visit
 * kept are read as App.tsx loads. The map draws nothing (fakeMap.mjs), and the test answers the page's requests.
 *
 *   const page = await openApp({ hash: "#p=...", answer: (path, body) => path === "/api/coverage" ? {...} : null });
 *
 * A .test.tsx that uses it cannot also import App's own modules for their state: each opening has its own copy of them.
 */
import { register } from "node:module";
import { after } from "node:test";
import { click, render, type Screen } from "./render.ts";

register("./appHooks.mjs", import.meta.url);

/** A request's answer: the JSON of a 200, a Response, or null for a server that does not answer it (a 503). */
export type Answer = (path: string, body: unknown) => unknown;

export interface Page extends Screen {
  /** Every request made: its path (with the query) and its JSON body. */
  asked: { path: string; body: any; headers?: Record<string, string> }[];
  /** The map made (fakeMap.mjs). */
  map: any;
  /** The map has loaded: done as the page opens, unless opened with `mapLate`. */
  loadMap(): Promise<void>;
  /** Lets the page run for a while: its requests are answered and its timers fire. */
  wait(ms?: number): Promise<void>;
  /** Lets it run until `look` finds something, and returns that; fails after 10 seconds. */
  until<T>(look: () => T | undefined | null | false | Promise<T | undefined | null | false>): Promise<T>;
}

const timers = new Set<ReturnType<typeof setTimeout>>();
for (const name of ["setTimeout", "setInterval"] as const) {
  const real = globalThis[name] as typeof setTimeout;
  (globalThis as any)[name] = (...args: Parameters<typeof setTimeout>) => {
    const timer = real(...args);
    timers.add(timer);
    return timer;
  };
}
// The page's own long timers do not keep the test's process waiting.
after(() => timers.forEach((timer) => clearTimeout(timer)));

// happy-dom would leave the page for a download's file.
const follow = HTMLAnchorElement.prototype.click;
HTMLAnchorElement.prototype.click = function () {
  if (!this.hasAttribute("download")) follow.call(this);
};

let opened = 0;

/**
 * `stored`: what an earlier visit kept on the device; `tab`: what the page before kept in this tab. `mode`: the tab's own view, Go or Plan (else the page chooses).
 * `mapLate`: a map slow to load, there only at `loadMap`. `handed`: a simulated ride begun before the app, as in its own window (main.tsx).
 */
export async function openApp({ hash = "", stored = {}, mode, mapLate = false, handed, tab = {}, answer }: { hash?: string; stored?: Record<string, string>; tab?: Record<string, string>; mode?: "go" | "plan"; mapLate?: boolean; handed?: string; answer: Answer }): Promise<Page & { endSim?: () => void }> {
  const { act } = await import("react");
  localStorage.clear();
  sessionStorage.clear();
  if (mode) sessionStorage.setItem("routemaker.tab-mode", mode);
  for (const [key, value] of Object.entries(stored)) localStorage.setItem(key, value);
  for (const [key, value] of Object.entries(tab)) sessionStorage.setItem(key, value);
  window.history.replaceState(null, "", `/${hash}`);
  const asked: Page["asked"] = [];
  globalThis.fetch = (async (input: any, init: any) => {
    const url = new URL(String(input?.url ?? input), "http://localhost/");
    const path = `${url.pathname}${url.search}`;
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : null;
    asked.push({ path, body, headers: init?.headers });
    const got = await answer(path, body);
    if (got instanceof Response) return got;
    return got === null || got === undefined ? new Response("{}", { status: 503 }) : new Response(JSON.stringify(got), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  opened += 1;
  const sim = handed ? (await import(`../sim/simRide.tsx?open=${opened}`)).startSim(handed, false) : null;
  const { App } = await import(`../App.tsx?open=${opened}`);
  const { createElement } = await import("react");
  const screen = await render(createElement(App));
  const { maps } = await import("./fakeMap.mjs" as string);
  const map = maps[maps.length - 1];
  const wait = (ms = 50) => act(async () => new Promise<void>((resolve) => setTimeout(resolve, ms)));
  const loadMap = async () => {
    await act(async () => map.fire("load"));
    await wait();
  };
  if (!mapLate) await loadMap();
  const until: Page["until"] = async (look) => {
    for (let waited = 0; waited < 10_000; waited += 50) {
      const found = await look();
      if (found) return found;
      await wait(50);
    }
    throw new Error(`still not there after 10 seconds: ${look}`);
  };
  // Each opening's modules stay loaded (Node frees none) and hold some element of its page, and through that one all of
  // it: 25 MB an opening. So the closed page is taken apart.
  const close = screen.unmount;
  const unmount = async () => {
    const page = [...screen.container.querySelectorAll("*")];
    await close();
    for (const el of page) {
      el.remove();
      for (const key of Object.keys(el)) if (key.startsWith("__react")) delete (el as any)[key];
    }
  };
  return Object.assign(screen, { asked, map, loadMap, wait, until, unmount, endSim: sim?.end });
}

/** Plan on a phone with a route drawn: opens the points on the ride card (app/RideCard.tsx) where they are folded. */
export async function openPoints(page: Page): Promise<void> {
  const row = page.container.querySelector<HTMLElement>("#ride-card-points[aria-expanded=false]");
  if (row) await click(row);
}

/** A planned route as POST /api/route answers it, straight through its points. */
export function plannedRoute(points: number[][], extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    geometry: { type: "LineString", coordinates: points },
    distance_m: 5000,
    duration_s: 1200,
    climb_m: 30,
    stress_spans: [{ from_m: 0, to_m: 5000, tier: 1, facility: null }],
    stress_m: { "1": 5000 },
    facility_m: { none: 5000 },
    attribution: [],
    description: [],
    junctions: [],
    preset: "default",
    dials: { stress: 70, hills: 0 },
    ...extra,
  };
}
