// The Climbs layer's data is let go two minutes after the layer is turned off, and loaded again when it is next turned
// on (lib/climbsData.ts, the memory audit of 2026-12-23); a quick off and on keeps it.
import { test } from "node:test";
import assert from "node:assert/strict";
import { act } from "react";
import { render } from "./testSupport/render.ts";
import { CLIMBS_RELEASE_MS, type Climb } from "./lib/climbs.ts";
import { useClimbsData } from "./lib/climbsData.ts";

const climbs = [{ id: "a" }, { id: "b" }] as unknown as Climb[];

function ClimbsShown({ on, load }: { on: boolean; load: (url: string) => Promise<Climb[] | null> }) {
  const { status, data } = useClimbsData(on, "/assets/climbs.json", load);
  return <p>{data ? `${data.length} climbs, ${status}` : `no climbs, ${status}`}</p>;
}

test("climbs: turned off, let go two minutes later and loaded again when turned on; a quick off and on keeps them", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let loads = 0;
  const load = async () => {
    loads++;
    return climbs;
  };
  const screen = await render(<ClimbsShown on load={load} />);
  assert.equal(screen.text(), "2 climbs, ready");

  await screen.rerender(<ClimbsShown on={false} load={load} />);
  await act(async () => t.mock.timers.tick(CLIMBS_RELEASE_MS - 1_000));
  await screen.rerender(<ClimbsShown on load={load} />);
  assert.equal(screen.text(), "2 climbs, ready");
  assert.equal(loads, 1, "a quick off and on loads nothing");

  await screen.rerender(<ClimbsShown on={false} load={load} />);
  await act(async () => t.mock.timers.tick(CLIMBS_RELEASE_MS));
  assert.equal(screen.text(), "no climbs, ready");

  await screen.rerender(<ClimbsShown on load={load} />);
  assert.equal(screen.text(), "2 climbs, ready");
  assert.equal(loads, 2);
});
