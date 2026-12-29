/**
 * Leaves out of the download the kinds of place only the server answers (place-kinds.json entries without "page"), and
 * the file's notes: the words the page needs are a tenth of the list, and the first load has a budget
 * (sizeBudgetPlugin.mjs). placeKinds.ts reads only the entries with "page", so the build and the tests find the same.
 */
export function pageKinds(json) {
  const { asks, place, kinds } = JSON.parse(json);
  const page = Object.entries(kinds).filter(([, kind]) => kind.page);
  return JSON.stringify({ asks, place, kinds: Object.fromEntries(page.map(([id, { en, es = [] }]) => [id, { page: 1, en: [...en, ...es] }])) });
}

export function placeKinds() {
  return {
    name: "place-kinds",
    enforce: "pre",
    transform(code, id) {
      return id.endsWith("/place-kinds.json") ? { code: pageKinds(code), map: null } : undefined;
    },
  };
}
