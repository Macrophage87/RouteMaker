// The road card as a rider reads it (RoadInfoDialog.tsx): what stops them first, the level, one label and value a
// line, with the raters' own words in the level's box, over the lines.
import { test } from "node:test";
import assert from "node:assert/strict";
import { click, press, render } from "./testSupport/render.ts";
import { RoadInfoDialog } from "./RoadInfoDialog.tsx";
import type { RoadFact, SegmentInfo } from "./lib/roadInfo.ts";
import { forgetMe } from "./lib/stressEditor.ts";

const fact = (id: string, label: string, value: string, kind: RoadFact["kind"] = "record", detail = "Source: DDOT."): RoadFact => ({ id, label, value, kind, source: "DDOT count", date: "2024", detail, input: true });
const WHY = "Primary, three lanes, posted 30 mph: heavy multilane traffic.";
const ROAD: SegmentInfo = {
  found: true, title: "16th Street Northwest", kind: "Main road", tier: 4, step: 4, open: true, osm_way_id: 1, distance_m: 3, sections: [{ id: "access", heading: "Bike access", rows: [{ label: "Bike access", value: "Open to bicycles", source: null }] }], attribution: ["© OpenStreetMap contributors (ODbL)"],
  summary: [
    { id: "stress", label: "Traffic stress", value: "LTS 4 · High stress: busy, fast traffic" },
    { id: "why", label: "Why", value: WHY },
    { id: "surface", label: "Surface", value: "Paved" },
    { id: "bikes", label: "Bikes", value: "Allowed" },
  ],
  facts: [fact("speed", "Speed limit", "30 mph (48 km/h)"), fact("traffic", "Vehicles a day", "Not counted; about 1,200", "estimated", "Usually 400 to 3,000."), fact("lanes", "Lanes", "3 each way"), fact("setting", "Setting", "Urban")],
  evidence: null,
  narrative: WHY,
};

async function card(info: SegmentInfo) {
  globalThis.fetch = (async (url: string) => (String(url).includes("/api/segment-info") ? new Response(JSON.stringify(info), { status: 200 }) : new Response("{}", { status: 503 }))) as typeof fetch;
  const screen = await render(<RoadInfoDialog request={{ point: [-77, 38.9], origin: "spot" }} massRide={false} station={null} plan={{ count: 0, loop: false }} onClose={() => {}} onPlace={() => {}} />);
  const { act } = await import("react");
  await act(() => new Promise((resolve) => setTimeout(resolve, 10)));
  return screen;
}

/** Not behind a closed More. */
const inView = (el: Element) => el.closest("[hidden]") === null;

function inOrder(text: string, parts: string[]) {
  let at = -1;
  for (const part of parts) {
    const next = text.indexOf(part, at + 1);
    assert.ok(next > at, `"${part}" after the one before it, in: ${text}`);
    at = next;
  }
}

test("a road: the level and why in one box at the top, in view, then a line a fact", async () => {
  const screen = await card(ROAD);
  inOrder(screen.text(), ["LTS 4", WHY, "3 each way", "30 mph (48 km/h)", "Not counted; about 1,200", "estimated", "Urban", "Details and sources", "Open to bicycles"]);
  const box = screen.container.querySelector(".road-level") as Element;
  assert.match(box.textContent ?? "", /LTS 4.*High stress: busy, fast traffic.*Primary, three lanes/);
  assert.ok(inView(box) && !box.closest("details"));
  assert.equal(screen.text().split(WHY).length, 2, "why once");
  assert.doesNotMatch(screen.text(), /Allowed/);
  await click(screen.button("About Vehicles a day"));
  assert.match(screen.text(), /DDOT count, 2024\. Usually 400 to 3,000\./);
});

test("the bike lane is the first line under the level, and an unknown one is not called an estimate", async () => {
  const withLane = (value: string, kind: RoadFact["kind"]) => ({ ...ROAD, facts: [...(ROAD.facts ?? []).filter((f) => f.id !== "traffic"), fact("facility", "Bike lane", value, kind)] });
  inOrder((await card(withLane("Painted, buffered", "record"))).text(), ["LTS 4", "Bike lane", "Painted, buffered", "3 each way"]);
  const unknown = (await card(withLane("Not known", "estimated"))).text();
  inOrder(unknown, ["LTS 4", "Not known", "3 each way"]);
  assert.doesNotMatch(unknown, /estimated/);
});

const withBikes = (value: string) => ROAD.summary?.map((row) => (row.id === "bikes" ? { ...row, value } : row));

test("a road closed to bikes says only that, with its rating in Details and sources", async () => {
  const text = (await card({ ...ROAD, open: false, summary: withBikes("Not allowed, military area") })).text();
  inOrder(text, ["Not allowed, military area", "Details and sources", "LTS 4", WHY, "3 each way"]);
  assert.equal(text.split("LTS 4").length, 2, "the level once");
});

test("a closed road keeps what to watch for in view", async () => {
  const summary = [...(withBikes("Not allowed, military area") ?? []), { id: "hazard", label: "Watch for", value: "Steps" }];
  inOrder((await card({ ...ROAD, open: false, summary })).text(), ["Not allowed, military area", "Steps", "Details and sources", "LTS 4"]);
});

test("a mountain-bike trail off most routes keeps its rating on the card", async () => {
  const summary = [...(ROAD.summary ?? []).filter((row) => row.id !== "bikes"), { id: "routes", label: "Routes", value: "Mountain Bike only" }];
  inOrder((await card({ ...ROAD, open: false, mtb_trail: true, summary })).text(), ["LTS 4", "Mountain Bike only", "Details and sources"]);
});

test("a trail's opening hours are on the card", async () => {
  const summary = [...(ROAD.summary ?? []), { id: "hours", label: "Hours", value: "Open 7 am to 5 pm" }];
  inOrder((await card({ ...ROAD, summary })).text(), ["LTS 4", "Hours", "Open 7 am to 5 pm", "Details and sources"]);
});

test("bike access that is not a plain yes stays on the card", async () => {
  for (const value of ["Legal, but riders are asked to use the side path", "Not known right now"]) {
    inOrder((await card({ ...ROAD, summary: withBikes(value) })).text(), ["LTS 4", WHY, value, "Details and sources"]);
  }
});

test("an Avoid road, and a path with no facts, keep the reason with the level", async () => {
  inOrder((await card({ ...ROAD, tier: 5, step: 5 })).text(), ["Avoid", WHY, "3 each way"]);
  inOrder((await card({ ...ROAD, tier: 1, step: 1, facts: [] })).text(), ["LTS 1", WHY, "Surface"]);
});

test("the card shows Start, End, Stop and Street View, and keeps the rest behind More", async () => {
  const screen = await card(ROAD);
  const visible = () => [...screen.container.querySelectorAll("button, a")].filter(inView).map((el) => el.textContent);
  const waits = ["Edit in OSM", "Log for 311"];
  for (const name of ["Set as start", "Set as end", "Add as stop", "Street View", "More"]) assert.ok(visible().includes(name), name);
  assert.deepEqual(visible().filter((name) => waits.includes(name)), []);
  assert.equal(screen.button("More").getAttribute("aria-expanded"), "false");
  await click(screen.button("More"));
  assert.equal(screen.button("More").getAttribute("aria-expanded"), "true");
  assert.deepEqual(visible().filter((name) => waits.includes(name)), waits);
  const look = screen.all("link", "Street View");
  assert.equal(look.length, 1, "once, not in More too");
  assert.equal(look[0].nextElementSibling, screen.button("More"), "beside More");
  assert.equal(look[0].getAttribute("href"), "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=38.900000,-77.000000");
  assert.equal(look[0].getAttribute("rel"), "noopener noreferrer");
  assert.equal(look[0].getAttribute("title"), "Opens in a new tab. Google gets this spot only if you open it.");
});

test("a mountain bike trail links to its keeper's page, outside More, in a new tab", async () => {
  const more = { label: "Rosaryville State Park on MORE", url: "https://more-mtb.org/products/rosaryville-state-park" };
  const link = [...(await card({ ...ROAD, mtb_trail: true, more })).container.querySelectorAll("a")].find((a) => a.getAttribute("href") === more.url);
  assert.ok(link && inView(link));
  assert.match(link.textContent ?? "", /Rosaryville State Park on MORE \(opens in a new tab\)/);
  assert.equal(link.getAttribute("rel"), "noopener noreferrer");
});

test("with no start yet, the reason End and Stop share is said once", async () => {
  const screen = await card(ROAD);
  assert.equal(screen.text().split("Set a start first.").length, 2);
  const why = ["Set as end", "Add as stop"].map((name) => screen.button(name).getAttribute("aria-describedby"));
  assert.equal(why[0], why[1]);
  assert.equal(document.getElementById(why[0] as string)?.textContent, "Set a start first.");
});

test("back from a junction card's form, More is open and the form's button has the focus", async () => {
  const answers: Record<string, unknown> = { "/api/me": { signed_in: true, can_suggest: true }, "/api/junction-suggestions/at": { lon: -77, lat: 38.9, name: "Oak Street and Elm Street", roads: ["Oak Street", "Elm Street"] }, "/api/segment-info": ROAD };
  globalThis.fetch = (async (url: string) => {
    const body = answers[new URL(String(url)).pathname];
    return body ? new Response(JSON.stringify(body), { status: 200 }) : new Response("{}", { status: 503 });
  }) as typeof fetch;
  forgetMe();
  try {
    const screen = await render(<RoadInfoDialog request={{ point: [-77, 38.9], origin: "spot", junction: true }} massRide={false} station={null} plan={{ count: 2, loop: false }} onClose={() => {}} onPlace={() => {}} />);
    const { act } = await import("react");
    await act(() => new Promise((resolve) => setTimeout(resolve, 30)));
    assert.ok(screen.container.querySelector(".suggest-junction"), "its form opens at once");
    await press(screen.container.querySelector("dialog") as Element, "Escape");
    assert.equal(screen.button("More").getAttribute("aria-expanded"), "true");
    assert.equal(document.activeElement?.textContent, "Suggest a junction change");
  } finally {
    forgetMe();
  }
});
