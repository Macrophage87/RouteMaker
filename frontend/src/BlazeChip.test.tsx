// A trail's blaze in the directions (Stephen, 2026-12-21: "Add colored blazes for directions"), rendered: Go's step list
// and Ride's turn card show a painted blaze right after a blazed trail's name, named for screen readers; an unblazed
// trail or street shows none.
import { test } from "node:test";
import assert from "node:assert/strict";
import { render } from "./testSupport/render.ts";
import { RouteDescription } from "./RouteDescription.tsx";
import { RideMode, SideWords } from "./RideMode.tsx";
import type { RouteResponse } from "./lib/api.ts";
import { startDials } from "./lib/dials.ts";
import type { LonLat } from "./lib/geo.ts";
import { LANGUAGES, loadLanguage, setLanguageForTest } from "./lib/i18n.ts";
import { readRidePrefs } from "./lib/rideOutput.ts";
import { BLAZE_LABEL } from "./stressStyle.js";

const LINE: LonLat[] = Array.from({ length: 50 }, (_, i) => [-77.05 + i * 0.0005, 38.9]);

const stretch = (from_m: number, to_m: number, street: string, movement: string | null, blaze?: string) => ({
  kind: "stretch",
  from_m,
  to_m,
  from_mi: from_m / 1609.344,
  to_mi: to_m / 1609.344,
  street,
  tier: 1,
  facility: "path",
  turn: movement ? { movement, onto: street, control: null, severity: null } : null,
  text: movement ? `${movement === "left" ? "Left" : "Right"} onto ${street}.` : `Start on ${street}.`,
  ...(blaze ? { blaze } : {}),
});

function route(description: unknown[]): RouteResponse {
  return {
    geometry: { type: "LineString", coordinates: LINE },
    distance_m: 2150,
    duration_s: 500,
    preset: "default",
    stress_spans: [{ from_m: 0, to_m: 2150, tier: 1, facility: "path" }],
    stress_m: { "1": 2150 },
    facility_m: { path: 2150 },
    attribution: [],
    description,
    steps: [],
  } as unknown as RouteResponse;
}

const STEPS = route([
  stretch(0, 700, "Quiet Path", null),
  stretch(700, 1400, "Red Trail", "left", "red"),
  stretch(1400, 1800, "Snow Trail", "right", "white"),
  stretch(1800, 2150, "Plain Trail", "left"),
]);

test("Directions: a blazed trail's step shows its painted blaze after the name, named; an unblazed one shows none", async () => {
  try {
    localStorage.clear();
  } catch {
    // no storage: the default view
  }
  const screen = await render(<RouteDescription route={STEPS} fold />);
  const steps = [...screen.container.querySelectorAll(".description-list > li")] as HTMLElement[];
  assert.equal(steps.length, 4);
  const chips = steps.map((li) => li.querySelector<HTMLElement>(".blaze-chip"));
  assert.equal(chips[0], null, "a path with no blaze has none");
  assert.equal(chips[3], null, "an unblazed trail has none");
  const red = screen.get("img", "Red blaze");
  assert.equal(red, chips[1]);
  assert.equal(red.style.getPropertyValue("--blaze-light"), BLAZE_LABEL.light.red);
  assert.equal(red.style.getPropertyValue("--blaze-dark"), BLAZE_LABEL.dark.red);
  // Right after the trail's name, the words unchanged.
  assert.equal(red.previousSibling?.textContent, "Left onto Red Trail");
  assert.equal(screen.get("img", "White blaze"), chips[2]);
  assert.deepEqual(screen.all("img", /blaze/).length, 2);
  assert.match(steps[1].textContent ?? "", /^Left onto Red Trail · /);
});

test("Directions: a blaze word the app does not know shows nothing", async () => {
  const screen = await render(<RouteDescription route={route([stretch(0, 2150, "Odd Trail", "left", "teal")])} fold />);
  assert.equal(screen.container.querySelector(".blaze-chip"), null);
});

test("Full detail: the whole sentence shows the painted blaze after a blazed trail's name, named; none elsewhere", async () => {
  localStorage.setItem("routemaker.description.open", "1"); // the list opened, as a rider leaves it
  const screen = await render(<RouteDescription route={STEPS} />);
  const steps = [...screen.container.querySelectorAll(".description-stretch")] as HTMLElement[];
  assert.equal(steps.length, 4);
  assert.ok(!steps.some((li) => li.classList.contains("description-brief")), "the full sentences");
  const chips = steps.map((li) => li.querySelector<HTMLElement>(".blaze-chip"));
  assert.equal(chips[0], null);
  assert.equal(chips[3], null);
  const red = screen.get("img", "Red blaze");
  assert.equal(red, chips[1]);
  assert.equal(red.style.getPropertyValue("--blaze-light"), BLAZE_LABEL.light.red);
  // Straight after the name, the sentence's words unchanged around it.
  assert.equal(red.previousSibling?.textContent, "Left onto Red Trail");
  assert.equal(red.nextSibling?.textContent, ".");
  assert.equal(screen.get("img", "White blaze"), chips[2]);
  assert.equal(steps[1].textContent, "Left onto Red Trail.");
});

test("Full detail: a turn onto another name than the stretch's street gets the chip after the name shown", async () => {
  const turned = { ...stretch(0, 2150, "Long Way", "left", "red"), turn: { movement: "left", onto: "Red Trail", control: null, severity: null }, text: "Left onto Red Trail." };
  localStorage.setItem("routemaker.description.open", "1"); // the list opened, as a rider leaves it
  const screen = await render(<RouteDescription route={route([turned])} />);
  assert.equal(screen.get("img", "Red blaze").previousSibling?.textContent, "Left onto Red Trail");
});

test("Ride's side-words line paints the blaze after the trail's name it shows, beside the side arrow", async () => {
  const screen = await render(<SideWords side="right" words="Left onto Rock Creek Trl" street="Rock Creek Trail" blaze="green" />);
  const chip = screen.get("img", "Green blaze");
  assert.equal(chip.previousSibling?.textContent, "Left onto Rock Creek Trl");
  assert.equal(chip.style.getPropertyValue("--blaze-dark"), BLAZE_LABEL.dark.green);
  assert.ok(screen.container.querySelector("svg.cue-side-arrow-right"), "the arrow kept");
  // No blaze, or words that do not name the trail: no chip.
  const plain = await render(<SideWords side="left" words="On your left" street="Rock Creek Trail" blaze="green" />);
  assert.equal(plain.container.querySelector(".blaze-chip"), null);
  const none = await render(<SideWords side="left" words="Left onto Rock Creek Trl" street="Rock Creek Trail" />);
  assert.equal(none.container.querySelector(".blaze-chip"), null);
});

// Stephen, 2026-12-22: "If the trail is unnamed, then call it Unnamed Trail/Path/Road".
const SHORTCUTS = route([
  stretch(0, 700, "Quiet Path", null),
  stretch(700, 1400, "Unnamed Trail", "left", "blue"),
  stretch(1400, 1800, "Unnamed Trail", "right", "red"),
  stretch(1800, 2150, "Unnamed Path", "left", "white"),
]);

const chipsOf = (screen: { container: HTMLElement }, rows: string) =>
  [...screen.container.querySelectorAll(rows)].map((li) => {
    const chip = li.querySelector<HTMLElement>(".blaze-chip");
    return chip && [chip.previousSibling?.textContent, chip.getAttribute("aria-label")];
  });

test("blazed trails with no name: each step says its name and own blaze, two colors in a row two steps", async () => {
  const want = [
    null,
    ["Left onto Unnamed Trail", "Blue blaze"],
    ["Right onto Unnamed Trail", "Red blaze"],
    ["Left onto Unnamed Path", "White blaze"],
  ];
  localStorage.clear();
  assert.deepEqual(chipsOf(await render(<RouteDescription route={SHORTCUTS} fold />), ".description-list > li"), want);
  localStorage.setItem("routemaker.description.open", "1");
  assert.deepEqual(chipsOf(await render(<RouteDescription route={SHORTCUTS} />), ".description-stretch"), want);
});

test("a blazed trail with no name is said in the rider's language, its blaze still beside it", async () => {
  localStorage.clear();
  try {
    for (const [lang, name] of [["es", "el sendero sin nombre"], ["fr", null]] as const) {
      setLanguageForTest(lang);
      await loadLanguage(lang);
      const chips = chipsOf(await render(<RouteDescription route={SHORTCUTS} fold />), ".description-list > li");
      assert.equal(chips.filter(Boolean).length, 3, lang);
      assert.doesNotMatch(String(chips[1]![0]), /Unnamed/, lang);
      if (name) assert.ok(chips[1]![0]!.endsWith(name), chips[1]![0]!);
    }
  } finally {
    setLanguageForTest("en");
  }
});

test("a blazed trail with no name that leads to a named one says so in every language, its blaze after its own name", async () => {
  const to = SHORTCUTS.description!.map((e, i) => (i === 1 ? { ...e, turn: { ...e.turn!, toward: "Rock Creek Trail" } } : e));
  const route = { ...SHORTCUTS, description: to } as RouteResponse;
  localStorage.clear();
  try {
    for (const lang of LANGUAGES) {
      setLanguageForTest(lang);
      await loadLanguage(lang);
      const item = (await render(<RouteDescription route={route} fold />)).container.querySelectorAll(".description-list > li")[1];
      assert.match(item.textContent ?? "", /Rock Creek Trail/, lang);
      assert.equal(item.querySelectorAll(".blaze-chip").length, 1, lang);
      if (lang !== "en") continue;
      const chip = item.querySelector(".blaze-chip")!;
      assert.equal(chip.previousSibling?.textContent, "Left onto Unnamed Trail");
      assert.equal(chip.nextSibling?.textContent, " to Rock Creek Trail");
    }
  } finally {
    setLanguageForTest("en");
  }
});

async function rideCard(blaze?: string, street = "Rock Creek Trail") {
  const fix = { coords: { longitude: LINE[0][0], latitude: LINE[0][1], accuracy: 5, heading: 90, speed: 4 }, timestamp: Date.now() };
  const geo = { isSecureContext: true, geolocation: { watchPosition: (ok: (p: unknown) => void) => (setTimeout(() => ok(fix), 0), 1), clearWatch: () => {}, getCurrentPosition: () => {} } };
  const screen = await render(
    <RideMode
      route={route([stretch(0, 1000, "Side Street", null), stretch(1000, 2150, street, "left", blaze)])}
      points={[LINE[0], LINE[LINE.length - 1]]}
      loop={false}
      preset="default"
      dials={startDials("default")}
      prefs={readRidePrefs(null)}
      onPrefs={() => {}}
      follow
      onFollow={() => {}}
      headingUp={false}
      onHeadingUp={() => {}}
      textSize="normal"
      onTextSize={() => {}}
      onView={() => {}}
      onEnd={() => {}}
      geoEnv={geo as never}
    />,
  );
  await new Promise((resolve) => setTimeout(resolve, 50));
  const card = screen.container.querySelector<HTMLElement>(".cue-next");
  assert.ok(card, "the turn card is shown");
  return card;
}

test("Ride: the turn card paints the blaze right after the trail's name and says it; an unblazed trail's card has none", async () => {
  const card = await rideCard("red");
  const chip = card.querySelector<HTMLElement>(".cue-text .blaze-chip");
  assert.ok(chip, "the card shows the blaze");
  assert.equal(chip.style.getPropertyValue("--blaze-light"), BLAZE_LABEL.light.red);
  // The name as the card shortens it, the chip straight after it.
  assert.equal(chip.previousSibling?.textContent, "Left onto Rock Creek Trl");
  assert.match(card.querySelector(".cue-text")?.textContent ?? "", /Left onto Rock Creek Trail\. Red blaze\./);

  const plain = await rideCard();
  assert.equal(plain.querySelector(".blaze-chip"), null);
  assert.doesNotMatch(plain.textContent ?? "", /blaze/);
});

test("Ride: the turn card onto a blazed trail with no name says Unnamed Trail with its blaze", async () => {
  const card = await rideCard("blue", "Unnamed Trail");
  const chip = card.querySelector<HTMLElement>(".cue-text .blaze-chip");
  assert.equal(chip?.previousSibling?.textContent, "Left onto Unnamed Trl", "shortened as every trail's name is on the card");
  assert.match(card.querySelector(".cue-text")?.textContent ?? "", /Left onto Unnamed Trail\. Blue blaze\./);
});
