// A survey spot's card, as the rider sees it (lib/surveySpots.ts; the owner, 2026-11-25), and the spots a ride passed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { click, render } from "./testSupport/render.ts";
import { SurveyCard } from "./SurveyCard.tsx";
import { SurveySection } from "./app/SurveySection.tsx";
import { useSurveySpots } from "./app/SurveyOverlay.tsx";
import { RideSummaryCard } from "./RideSummaryCard.tsx";
import { statsStart } from "./lib/rideStats.ts";
import { setLanguageForTest } from "./lib/i18n.ts";
import { spotsNear, spotsPassed, surveyIcon, SURVEY_DONE_KEY, type SurveyMine, type SurveySpot } from "./lib/surveySpots.ts";

const spot: SurveySpot = { id: "s101", road: "Ohio Drive Southwest", lon: -77.03, lat: 38.87 };
const QUESTIONS = [
  { key: "when", text: "When were you last here?", options: [{ value: "today", label: "Today" }, { value: "longer", label: "Longer ago" }] },
  { key: "traffic", text: "How busy was it?", options: [{ value: "quiet", label: "Quiet: a car now and then" }, { value: "not_sure", label: "Not sure" }] },
];

function server(answer: { status: number; body?: unknown } = { status: 200, body: { answered: 1, count: 1, done: [] } }) {
  const sent: { url: string; body: unknown }[] = [];
  const fetcher = async (url: string, init?: RequestInit) => {
    if (url.endsWith("/questions")) return new Response(JSON.stringify({ questions: QUESTIONS }), { status: 200 });
    sent.push({ url, body: JSON.parse(String(init?.body)) });
    return new Response(JSON.stringify(answer.body ?? {}), { status: answer.status });
  };
  return { fetcher, sent };
}

async function settle() {
  await act(async () => {
    await new Promise((r) => setTimeout(r, 20));
  });
}

async function card(signedIn = true, answer?: { status: number; body?: unknown }) {
  const { fetcher, sent } = server(answer);
  const got: SurveyMine[] = [];
  const closed: boolean[] = [];
  const screen = await render(
    <SurveyCard spot={spot} origin="" signedIn={signedIn} fetcher={fetcher} onSent={(_s, mine) => got.push(mine)} onClose={(sent) => closed.push(sent)} />,
  );
  await settle();
  return { screen, sent, got, closed };
}

test("the card asks when first, then the spot's own questions", async () => {
  const { screen } = await card();
  assert.ok(screen.dialog("Survey: Ohio Drive Southwest"));
  const text = screen.text();
  assert.ok(text.indexOf("When were you last here?") < text.indexOf("How busy was it?"));
  assert.ok(screen.get("radio", "Not sure"));
});

test("while the questions load, the card says Loading…", async () => {
  const fetcher = () => new Promise<Response>(() => {});
  const screen = await render(<SurveyCard spot={spot} origin="" signedIn fetcher={fetcher} onSent={() => {}} onClose={() => {}} />);
  assert.equal(screen.get("status").textContent, "Loading…");
  assert.equal(screen.all("radio").length, 0);
});

test("on a page in another language, each question is marked English, as the server words it", async () => {
  setLanguageForTest("es");
  try {
    const { screen } = await card();
    const legend = [...screen.container.ownerDocument.querySelectorAll("legend")].find((l) => l.textContent === "How busy was it?");
    assert.equal(legend?.closest("fieldset")?.getAttribute("lang"), "en");
    await screen.unmount();
  } finally {
    setLanguageForTest("en");
  }
  const { screen } = await card();
  assert.equal(screen.container.ownerDocument.querySelector("fieldset")?.getAttribute("lang"), null, "an English page needs no mark");
});

test("Send without when says to answer it and sends nothing", async () => {
  const { screen, sent } = await card();
  await click(screen.button("Send"));
  await settle();
  assert.match(screen.text(), /Say when you were last here\./);
  assert.equal(sent.length, 0);
});

test("a sent answer says thanks and hands back the rider's count; skipped questions are not sent", async () => {
  const { screen, sent, got, closed } = await card();
  await click(screen.get("radio", "Today"));
  await click(screen.button("Send"));
  await settle();
  assert.deepEqual(sent[0].body, { spot: "s101", answers: { when: "today" } });
  assert.deepEqual(got, [{ answered: 1, count: 1, done: [] }]);
  assert.match(screen.text(), /Thanks\. Your answers will help rate this road\./);
  assert.equal(screen.all("button", "Send").length, 0, "answered once");
  await click(screen.button("Done"));
  assert.deepEqual(closed, [true], "Done after a send lets the next spot passed follow");
});

async function permitCard(reply: SurveyMine & { done?: string[] }) {
  const permit: SurveySpot = { id: "permit-TN1", road: "Oak Street", lon: -77.03, lat: 38.9 };
  const sent: unknown[] = [];
  const fetcher = async (url: string, init?: RequestInit) => {
    if (url.endsWith("/questions")) {
      const options = [
        { value: "open", label: "Fully open" },
        { value: "debris", label: "Debris, no delays" },
        { value: "delays", label: "Open, with delays" },
        { value: "closed", label: "Fully closed" },
      ];
      return new Response(JSON.stringify({ questions: [{ key: "road_closed", text: "Is this road closed?", options }] }), { status: 200 });
    }
    sent.push(JSON.parse(String(init?.body)));
    return new Response(JSON.stringify(reply), { status: 200 });
  };
  const screen = await render(<SurveyCard spot={permit} origin="" signedIn fetcher={fetcher} onSent={() => {}} onClose={() => {}} />);
  await settle();
  return { screen, sent };
}

type PermitAnswer = "Fully open" | "Debris, no delays" | "Open, with delays" | "Fully closed";

async function answerPermit(screen: Awaited<ReturnType<typeof render>>, said: PermitAnswer) {
  await click(screen.get("radio", said));
  await click(screen.button("Send"));
  await settle();
}

test("a long road-closure permit's spot asks only whether the road is closed, and needs an answer", async () => {
  const { screen, sent } = await permitCard({ answered: 1, count: 0, done: [] });
  assert.match(screen.text(), /Is this road closed\?/);
  assert.doesNotMatch(screen.text(), /When were you last here\?/);
  await click(screen.button("Send"));
  await settle();
  assert.match(screen.text(), /Pick an answer\./);
  assert.equal(sent.length, 0);
  await answerPermit(screen, "Fully closed");
  assert.deepEqual(sent, [{ spot: "permit-TN1", answers: { road_closed: "closed" } }]);
  assert.match(screen.text(), /Thanks\. We'll check it\./, "a rider's Fully closed goes to an admin");
});

test("a permit spot's thanks: an admin's Fully closed says the road is closed now; an open road just thanks", async () => {
  const admin = await permitCard({ answered: 0, count: 0, done: [], closed: true });
  await answerPermit(admin.screen, "Fully closed");
  assert.match(admin.screen.text(), /Thanks\. It's closed for routing now\./);
  await admin.screen.unmount();
  for (const [said, value] of [
    ["Fully open", "open"],
    ["Debris, no delays", "debris"],
    ["Open, with delays", "delays"],
  ] as const) {
    const open = await permitCard({ answered: 1, count: 0, done: [] });
    await answerPermit(open.screen, said);
    assert.deepEqual(open.sent, [{ spot: "permit-TN1", answers: { road_closed: value } }]);
    assert.match(open.screen.text(), /Thanks\./);
    assert.doesNotMatch(open.screen.text(), /check it|closed for routing/, said);
    await open.screen.unmount();
  }
});

test("the permit question offers its four short answers, in order", async () => {
  const { screen } = await permitCard({ answered: 1, count: 0, done: [] });
  assert.deepEqual(
    screen.all("radio").map((r) => r.closest("label")?.textContent),
    ["Fully open", "Debris, no delays", "Open, with delays", "Fully closed"],
  );
});

test("Cancel closes as not sent, so a ride's remaining spots stop there", async () => {
  const { screen, closed } = await card();
  await click(screen.button("Cancel"));
  assert.deepEqual(closed, [false]);
});

test("a spot already answered says so", async () => {
  const { screen } = await card(true, { status: 409 });
  await click(screen.get("radio", "Today"));
  await click(screen.button("Send"));
  await settle();
  assert.match(screen.text(), /You've already answered this spot\./);
});

function SpotList() {
  const { spots } = useSurveySpots(true, "", "in");
  return <ul>{spots?.map((s) => <li key={s.id}>{s.road}</li>)}</ul>;
}

test("an answered spot leaves the map on this device; the answer sends only the spot and the answers", async () => {
  localStorage.removeItem(SURVEY_DONE_KEY);
  const other: SurveySpot = { id: "s202", road: "4th Street Northeast", lon: -77.0, lat: 38.93 };
  const real = globalThis.fetch;
  globalThis.fetch = (async () => new Response(JSON.stringify({ spots: [spot, other] }), { status: 200 })) as typeof fetch;
  try {
    const before = await render(<SpotList />);
    await settle();
    assert.match(before.text(), /Ohio Drive Southwest/);
    assert.match(before.text(), /4th Street Northeast/);
    await before.unmount();
    const { screen, sent } = await card();
    await click(screen.get("radio", "Today"));
    await click(screen.button("Send"));
    await settle();
    assert.deepEqual(sent[0].body, { spot: "s101", answers: { when: "today" } });
    await screen.unmount();
    const after = await render(<SpotList />);
    await settle();
    assert.doesNotMatch(after.text(), /Ohio Drive Southwest/, "answered here: no longer marked");
    assert.match(after.text(), /4th Street Northeast/);
  } finally {
    globalThis.fetch = real;
    localStorage.removeItem(SURVEY_DONE_KEY);
  }
});

test("signed out, the card asks the rider to sign in and has no questions", async () => {
  const { screen } = await card(false);
  assert.match(screen.text(), /Sign in to answer survey spots\./);
  assert.equal(screen.all("button", "Send").length, 0);
  assert.equal(screen.all("radio").length, 0);
});

test("the Layers section: its switch, hint and the rider's count", async () => {
  let on = false;
  const screen = await render(<SurveySection on={false} onChange={(v) => (on = v)} status="" count="Surveyed: 3 (2 on the day)" />);
  assert.match(screen.text(), /Survey spots/);
  await click(screen.get("switch", /Survey spots/));
  assert.equal(on, true);
});

test("a ride passes the spots its line comes within 40 m of, in the order passed", () => {
  const line: [number, number][] = [
    [-77.05, 38.87],
    [-77.0, 38.87],
  ];
  const near: SurveySpot = { ...spot, id: "near", lon: -77.02, lat: 38.8702 }; // about 22 m off
  const first: SurveySpot = { ...spot, id: "first", lon: -77.04, lat: 38.87 };
  const far: SurveySpot = { ...spot, id: "far", lon: -77.02, lat: 38.872 }; // about 220 m off
  assert.deepEqual(
    spotsPassed(line, [near, far, first]).map((s) => s.id),
    ["first", "near"],
  );
  assert.deepEqual(spotsPassed([], [near]), []);
});

test("the Layers list reaches a spot without the map: the nearest spots as buttons that open the card", async () => {
  const near: SurveySpot = { ...spot, id: "near", road: "Water Street Southwest", lon: -77.021, lat: 38.87 };
  const far: SurveySpot = { ...spot, id: "far", road: "Far Road", lon: -76.9, lat: 38.95 };
  assert.deepEqual(spotsNear([-77.02, 38.87], [far, near], 1).map((s) => s.id), ["near"]);
  const picked: string[] = [];
  const screen = await render(
    <SurveySection on onChange={() => {}} status="" count="" near={() => spotsNear([-77.02, 38.87], [far, near])} onPick={(s) => picked.push(s.id)} />,
  );
  await click(screen.button("Survey spots layers"));
  await click(screen.button("List spots near the map's center"));
  await click(screen.button("Water Street Southwest"));
  assert.deepEqual(picked, ["near"]);
  await screen.rerender(
    <SurveySection on onChange={() => {}} status="" count="" near={() => spotsNear([-77.02, 38.87], [far, near])} spots={[far]} onPick={(s) => picked.push(s.id)} />,
  );
  assert.equal(screen.all("button", "Water Street Southwest").length, 0, "an answered spot leaves the list");
});

test("the marker is a blue '?' in a dark rim: a hook over a stem and a dot, clear around it", () => {
  const icon = surveyIcon(1, 26);
  const at = (x: number, y: number) => Array.from(icon.data.slice((y * icon.width + x) * 4, (y * icon.width + x) * 4 + 4));
  const blue = [0x0e, 0xa5, 0xe9, 255];
  assert.deepEqual(at(13, 2), blue, "the top of the hook");
  assert.equal(at(13, 8)[3], 0, "the hook is open inside, not a solid '!' bar");
  assert.deepEqual(at(17, 8), blue, "the hook's right side");
  assert.deepEqual(at(13, 14), blue, "the stem");
  assert.deepEqual(at(13, 22), blue, "the dot");
  assert.equal(at(2, 2)[3], 0, "nothing in the corner");
});

test("the ride's summary offers the spots it passed, and the line hands them over in order", async () => {
  const passed: SurveySpot[][] = [];
  const two = [spot, { ...spot, id: "s202", road: "4th Street Northeast" }];
  const props = { stats: statsStart(Date.now() - 600_000), endedAt: Date.now(), onDone: () => {}, onUndo: () => {}, onReports: () => {} };
  const screen = await render(<RideSummaryCard {...props} surveyPassed={two} onSurvey={(p) => passed.push(p)} />);
  await click(screen.button("You passed 2 survey spots. Answer them"));
  assert.deepEqual(passed[0].map((s) => s.id), ["s101", "s202"]);
  await screen.rerender(<RideSummaryCard {...props} surveyPassed={[]} onSurvey={() => {}} />);
  assert.equal(screen.all("button", /survey spot/).length, 0, "no line when it passed none");
});

test("the card shows where the spot is on a small map, its mark hidden from a screen reader, even with no map drawn", async () => {
  const { screen } = await card();
  const map = screen.container.querySelector(".survey-card-map");
  assert.ok(map, "the map's box and its mark show in a DOM that cannot draw a map");
  assert.equal(map.getAttribute("aria-hidden"), null, "the box is not hidden, so the map's attribution stays reachable");
  assert.equal(map.querySelector(".survey-card-pin")?.getAttribute("aria-hidden"), "true", "the heading names the road; the mark is for the eye");
  const text = screen.text();
  assert.ok(text.indexOf("Survey: Ohio Drive Southwest") < text.indexOf("When were you last here?"));
});

async function queuedCard(at: number, of: number) {
  const { fetcher, sent } = server();
  const skipped: number[] = [];
  const closed: boolean[] = [];
  const screen = await render(
    <SurveyCard
      spot={spot}
      origin=""
      signedIn
      fetcher={fetcher}
      progress={{ at, of }}
      onSkip={() => skipped.push(at)}
      onSent={() => {}}
      onClose={(s) => closed.push(s)}
    />,
  );
  await settle();
  return { screen, sent, skipped, closed };
}

test("a ride's spots one after another: the card says which it is, and Skip goes on without sending", async () => {
  const { screen, sent, skipped, closed } = await queuedCard(2, 5);
  assert.match(screen.text(), /2 of 5/);
  const heading = screen.container.querySelector("h2");
  const described = heading?.getAttribute("aria-describedby");
  assert.equal(described && screen.container.querySelector(`[id="${described}"]`)?.textContent, "2 of 5", "the heading is described by its count");
  await click(screen.get("radio", "Today"));
  await click(screen.button("Skip"));
  assert.deepEqual(skipped, [2]);
  assert.equal(sent.length, 0, "a skipped spot sends nothing");
  assert.deepEqual(closed, [], "Skip is not Cancel");
});

test("Skip goes once the spot is sent: Done moves on", async () => {
  const { screen } = await queuedCard(1, 3);
  await click(screen.get("radio", "Today"));
  await click(screen.button("Send"));
  await settle();
  assert.equal(screen.all("button", "Skip").length, 0);
  assert.ok(screen.button("Done"));
});

test("the last of a ride's spots: its count, and no Skip (Cancel covers it)", async () => {
  const { screen } = await queuedCard(3, 3);
  assert.match(screen.text(), /3 of 3/);
  assert.equal(screen.all("button", "Skip").length, 0);
  assert.ok(screen.button("Cancel"));
});

test("no Skip while an answer is on its way, and a late reply for the last spot leaves the next spot's card as it is", async () => {
  let reply: (r: Response) => void = () => {};
  const sentFor: string[] = [];
  const fetcher = async (url: string, init?: RequestInit) => {
    if (url.endsWith("/questions")) return new Response(JSON.stringify({ questions: QUESTIONS }), { status: 200 });
    sentFor.push(JSON.parse(String(init?.body)).spot);
    return new Promise<Response>((resolve) => (reply = resolve));
  };
  const got: string[] = [];
  const next: SurveySpot = { ...spot, id: "s202", road: "4th Street Northeast" };
  const at = (s: SurveySpot, n: number) => (
    <SurveyCard spot={s} origin="" signedIn fetcher={fetcher} progress={{ at: n, of: 3 }} onSkip={() => {}} onSent={(sp) => got.push(sp.id)} onClose={() => {}} />
  );
  const screen = await render(at(spot, 1));
  await settle();
  await click(screen.get("radio", "Today"));
  await click(screen.button("Send"));
  await settle();
  assert.deepEqual(sentFor, ["s101"]);
  assert.equal(screen.all("button", "Skip").length, 0, "no Skip while sending");
  await screen.rerender(at(next, 2));
  await settle();
  assert.ok(screen.dialog("Survey: 4th Street Northeast"));
  assert.ok(screen.button("Skip"), "the next spot can be skipped");
  await act(async () => reply(new Response(JSON.stringify({ answered: 1, count: 1, done: [] }), { status: 200 })));
  await settle();
  assert.deepEqual(got, ["s101"], "the answer kept still takes the first spot off the map");
  assert.ok(screen.get("radio", "Today"), "the next spot still asks its questions");
  assert.ok(screen.button("Send"));
  assert.doesNotMatch(screen.text(), /Thanks\./);
});

test("when the card moves on to the ride's next spot, the focus goes to its heading", async () => {
  const { fetcher } = server();
  const next: SurveySpot = { ...spot, id: "s202", road: "4th Street Northeast" };
  const at = (s: SurveySpot, n: number) => (
    <SurveyCard spot={s} origin="" signedIn fetcher={fetcher} progress={{ at: n, of: 3 }} onSkip={() => {}} onSent={() => {}} onClose={() => {}} />
  );
  const screen = await render(at(spot, 1));
  await settle();
  const heading = screen.get("heading", "Survey: Ohio Drive Southwest");
  assert.ok(heading.ownerDocument.activeElement !== heading, "not on first opening");
  await screen.rerender(at(next, 2));
  await settle();
  const moved = screen.get("heading", "Survey: 4th Street Northeast");
  assert.ok(moved.ownerDocument.activeElement === moved, "the new spot's heading has the focus");
});

test("one spot alone: no count and no Skip", async () => {
  const { screen } = await queuedCard(1, 1);
  assert.doesNotMatch(screen.text(), /1 of 1/);
  assert.equal(screen.all("button", "Skip").length, 0);
  const plain = await card();
  assert.equal(plain.screen.all("button", "Skip").length, 0);
});
