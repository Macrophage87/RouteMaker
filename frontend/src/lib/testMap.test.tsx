// The test box's line on the beta chip (lib/testMap.ts): there only when the served page says it is a test copy.
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { click, render } from "../testSupport/render.ts";
import { BetaChip } from "./betaBanner.ts";

const OFF = 1_798_300_920;
const offAt = new Date(OFF * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

function served(content: string): void {
  const meta = document.createElement("meta");
  meta.setAttribute("name", "routemaker-test-map");
  meta.setAttribute("content", content);
  document.head.append(meta);
}
afterEach(() => document.head.querySelector('meta[name="routemaker-test-map"]')?.remove());

test("on the test box the chip says which map it is and when the box goes off, to a screen reader too", async () => {
  served(`20261223T101010Z;${OFF}`);
  const screen = await render(<BetaChip enabled />);
  const chip = screen.button(`TEST MAP 20261223T101010Z, off at ${offAt}`);
  assert.equal(chip.textContent, `TEST MAP 20261223T101010Z, off at ${offAt}`);
  await click(chip);
  assert.match(screen.text(), /routes may use some paths/, "it still opens the beta notice");
});

test("everywhere else the chip is Beta, named Beta notice", async () => {
  const screen = await render(<BetaChip enabled />);
  assert.equal(screen.button("Beta notice").textContent, "Beta");
});

test("a line that is not the box's changes nothing", async () => {
  for (const wrong of ["", "20261223T101010Z", "a build;1798300920", `20261223T101010Z;${OFF};x`]) {
    served(wrong);
    const screen = await render(<BetaChip enabled />);
    assert.equal(screen.all("button", "Beta notice")[0]?.textContent, "Beta", wrong);
    document.head.querySelector('meta[name="routemaker-test-map"]')?.remove();
  }
});

test("a build that is not the beta's shows nothing, whatever the page says", async () => {
  served(`20261223T101010Z;${OFF}`);
  const screen = await render(<BetaChip enabled={false} />);
  assert.equal(screen.text().trim(), "");
});
