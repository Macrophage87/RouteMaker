/** Plan's Save box: Save and share, or send to Garmin or Wahoo, in one press (the owner, 2027-01-01). */
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { openApp, plannedRoute, type Answer, type Page } from "./testSupport/openApp.ts";
import { click, type as typeIn } from "./testSupport/render.ts";

const PLAN = "#p=-77.05000,38.90000;-77.02000,38.92000&preset=default&v=2";
const ROW = { id: 7, name: "Commute", source: "plan", distance_m: 5000, preset: "default", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", tags: [], fixed: false, archived_at: null };

const link = (connected: boolean) => ({ available: true, connected, connected_at: null, last_used_at: null });
const site = (own: Answer = () => undefined, connected = true): Answer => async (path, body: any) =>
  (await own(path, body)) ??
  (path === "/api/me"
    ? { signed_in: true }
    : path === "/api/route"
      ? plannedRoute(body.points)
      : path === "/api/me/garmin" || path === "/api/me/wahoo"
        ? link(connected)
        : path === "/api/me/garmin/courses" || path === "/api/me/wahoo/routes"
          ? { sent: "added" }
          : path === "/api/me/routes"
            ? body
              ? { ...ROW, name: body.name }
              : { routes: [] }
            : path.startsWith("/api/shared")
              ? { ok: true }
              : null);

const press = async (page: Page, name: string | RegExp) => click(await page.until(() => page.all("button", name)[0]));
const said = (page: Page) => page.container.querySelector(".save-route-bar [role=status]")?.textContent ?? "";
const sent = (page: Page, path: string) => page.asked.filter((r) => r.path === path && r.body);
const openBox = async (answer: Answer) => {
  const page = await openApp({ mode: "plan", hash: PLAN, answer });
  await press(page, "Save route");
  return page;
};
const box = (page: Page) => page.get("group", "Save and:");
const names = (page: Page) => [...box(page).querySelectorAll("button")].map((b) => b.getAttribute("aria-label") ?? b.textContent);
const pressIn = async (page: Page, name: string) => click(await page.until(() => [...box(page).querySelectorAll("button")].find((b) => (b.getAttribute("aria-label") ?? b.textContent) === name)));

const clipboard = (writeText: (text: string) => Promise<void>) => Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
afterEach(() => clipboard(async () => {}));

test("Send to Garmin saves the route, then sends it under its saved name and id", async () => {
  const page = await openBox(site());
  await pressIn(page, "Send to Garmin");
  await page.until(() => /Course added to Garmin Connect/.test(said(page)));
  assert.match(said(page), /^Saved ".+" to My routes\. Course added/);
  const course = sent(page, "/api/me/garmin/courses")[0].body;
  assert.equal(course.saved_route, 7);
  assert.equal(course.name, sent(page, "/api/me/routes")[0].body.name);
  assert.equal(page.container.querySelector(".save-route-form"), null, "the box closes");
});

test("Send to Wahoo saves and sends; it is offered only with Wahoo connected", async () => {
  const page = await openBox(site());
  await pressIn(page, "Send to Wahoo");
  await page.until(() => /Route added to your Wahoo app/.test(said(page)));
  assert.equal(sent(page, "/api/me/wahoo/routes")[0].body.saved_route, 7);
  await page.unmount();
  const without = await openBox(site(undefined, false));
  await without.wait(200);
  assert.deepEqual(names(without), ["Share", "Send to Garmin"]);
});

test("Share saves the route and copies its link where there is no share sheet", async () => {
  const copied: string[] = [];
  clipboard(async (text) => void copied.push(text));
  const page = await openBox(site());
  await pressIn(page, "Share");
  await page.until(() => /^Saved ".+" to My routes\. .*[Cc]opied/.test(said(page)));
  assert.equal(sent(page, "/api/me/routes").length, 1);
  assert.equal(copied.length, 1);
});

test("A link neither shared nor copied shows in a box until closed", async () => {
  clipboard(async () => Promise.reject(new Error("no")));
  const page = await openBox(site());
  await pressIn(page, "Share");
  const field = await page.until(() => page.container.querySelector<HTMLInputElement>(".save-route-box input"));
  assert.match(field.value, /^http/);
  await click(page.container.querySelector(".save-route-box button")!);
  assert.equal(page.container.querySelector(".save-route-box"), null);
});

test("A route not saved is not sent", async () => {
  const page = await openBox(site((path, body) => (path === "/api/me/routes" && body ? new Response("{}", { status: 500 }) : undefined)));
  await pressIn(page, "Send to Garmin");
  await page.until(() => /not saved/.test(said(page)));
  await page.wait(200);
  assert.equal(sent(page, "/api/me/garmin/courses").length, 0);
});

test("Save alone shares and sends nothing", async () => {
  const page = await openBox(site());
  await press(page, "Save");
  await page.until(() => /^Saved/.test(said(page)));
  await page.wait(200);
  assert.equal(sent(page, "/api/me/garmin/courses").length + sent(page, "/api/me/wahoo/routes").length, 0);
});

test("A full account: the route is sent once room is made", async () => {
  const page = await openBox(
    site((path, body: any) =>
      path === "/api/me/routes" && body && !body.make_room
        ? new Response(JSON.stringify({ error: "full", code: "full", propose: { id: 3, name: "Old", last_opened_at: null, created_at: "2026-01-01T00:00:00Z" } }), { status: 409 })
        : undefined,
    ),
  );
  await pressIn(page, "Send to Garmin");
  const dialog = await page.until(() => page.container.ownerDocument.querySelector("dialog[open]"));
  assert.equal(sent(page, "/api/me/garmin/courses").length, 0);
  await click([...dialog.querySelectorAll("button")].find((b) => /Delete/.test(b.textContent ?? ""))!);
  await page.until(() => /Course added/.test(said(page)));
  assert.doesNotMatch(said(page), /full/);
  assert.equal(sent(page, "/api/me/garmin/courses")[0].body.saved_route, 7);
});

test("The name, tags and Fixed route go with the save, whichever button saves", async () => {
  const page = await openBox(site());
  const form = page.container.querySelector(".save-route-form")!;
  const [name, tags] = form.querySelectorAll<HTMLInputElement>("input[type=text]");
  await typeIn(name, "To work");
  await typeIn(tags, "commute, MTB");
  await click(form.querySelector("input[type=checkbox]")!);
  await pressIn(page, "Send to Garmin");
  await page.until(() => /^Saved "To work".*Course added/.test(said(page)));
  const body = sent(page, "/api/me/routes")[0].body;
  assert.deepEqual([body.name, body.tags, body.fixed], ["To work", ["commute", "MTB"], true]);
});
