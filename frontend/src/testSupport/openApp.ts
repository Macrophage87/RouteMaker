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
import { render, type Screen } from "./render.ts";

register("./appHooks.mjs", import.meta.url);

/** A request's answer: the JSON of a 200, a Response, or null for a server that does not answer it (a 503). */
export type Answer = (path: string, body: unknown) => unknown;

export interface Page extends Screen {
  /** Every request made: its path (with the query) and its JSON body. */
  asked: { path: string; body: any }[];
  /** The map made (fakeMap.mjs). */
  map: any;
  /** Lets the page run for a while: its requests are answered and its timers fire. */
  wait(ms?: number): Promise<void>;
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

let opened = 0;

export async function openApp({ hash = "", stored = {}, answer }: { hash?: string; stored?: Record<string, string>; answer: Answer }): Promise<Page> {
  const { act } = await import("react");
  localStorage.clear();
  sessionStorage.clear();
  for (const [key, value] of Object.entries(stored)) localStorage.setItem(key, value);
  window.history.replaceState(null, "", `/${hash}`);
  const asked: Page["asked"] = [];
  globalThis.fetch = (async (input: any, init: any) => {
    const url = new URL(String(input?.url ?? input), "http://localhost/");
    const path = `${url.pathname}${url.search}`;
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : null;
    asked.push({ path, body });
    const got = await answer(path, body);
    if (got instanceof Response) return got;
    return got === null || got === undefined ? new Response("{}", { status: 503 }) : new Response(JSON.stringify(got), { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  const { App } = await import(`../App.tsx?open=${++opened}`);
  const { createElement } = await import("react");
  const screen = await render(createElement(App));
  const { maps } = await import("./fakeMap.mjs" as string);
  const map = maps[maps.length - 1];
  const wait = (ms = 50) => act(async () => new Promise<void>((resolve) => setTimeout(resolve, ms)));
  await act(async () => map.fire("load"));
  await wait();
  return Object.assign(screen, { asked, map, wait });
}
