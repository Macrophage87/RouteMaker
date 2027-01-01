/** The road's street photo as the rider sees it (StreetPhotoView.tsx). */
import assert from "node:assert/strict";
import { test } from "node:test";
import { waitFor } from "./testSupport/cellSite.ts";
import { render } from "./testSupport/render.ts";
import { StreetPhotoView } from "./StreetPhotoView.tsx";

const PHOTO = {
  found: true,
  image_url: "/api/street-photo/image/123456",
  viewer_url: "https://www.mapillary.com/app/?pKey=123456&focus=photo",
  captured: "2021-06-14",
  date_words: "Photo from June 2021",
  creator: "rider42",
  credit: "Mapillary",
  credit_url: "https://www.mapillary.com/",
  licence: "CC BY-SA",
  licence_url: "https://creativecommons.org/licenses/by-sa/4.0/",
};

/** The view of a way whose server answer is `answer`, once it has come, and how often it was asked for. */
async function view(answer: unknown, wayId: number) {
  let asked = 0;
  globalThis.fetch = (async () => {
    asked += 1;
    return new Response(JSON.stringify(answer), { status: 200 });
  }) as typeof fetch;
  const draw = async () => {
    const screen = await render(<StreetPhotoView title="Oak Street" point={[-77.1, 38.9]} wayId={wayId} />);
    await waitFor(() => assert.notEqual(screen.text(), ""));
    return screen;
  };
  return { draw, asked: () => asked };
}

test("the photo is a link to Mapillary in a new tab, with its date and credit under it", async () => {
  const { draw } = await view(PHOTO, 1);
  const screen = await draw();
  const image = screen.container.querySelector("img")!;
  assert.equal(image.getAttribute("alt"), "Street photo of Oak Street, from June 2021");
  const link = image.closest("a")!;
  assert.deepEqual([link.getAttribute("href"), link.target, link.rel], [PHOTO.viewer_url, "_blank", "noopener noreferrer"]);
  assert.match(screen.text(), /Photo from June 2021, by rider42 · Mapillary \(CC BY-SA\)/);
  assert.equal(screen.container.querySelectorAll("button").length, 0);
});

test("no photo is one plain line", async () => {
  const screen = await (await view({ found: false, words: "No street photo here." }, 2)).draw();
  assert.equal(screen.text(), "No street photo here.");
});

test("a road drawn again asks nothing", async () => {
  const { draw, asked } = await view(PHOTO, 3);
  await (await draw()).unmount();
  await draw();
  assert.equal(asked(), 1);
});
