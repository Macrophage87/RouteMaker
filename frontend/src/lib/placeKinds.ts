/**
 * What a search asks for: a kind of place ("coffee", "nearest pharmacy", "baño") or a name. The words are
 * place-kinds.json, which the server reads the same way (src/core/place_kinds.py); both are tested on the phrases in
 * placeKindsCases.json. The page looks up only the kinds it answers from its own data (Detour's buttons, the Eat
 * sheet's Grocery), so only their words are in its download (placeKindsPlugin.mjs): the rest are the server's, which
 * marks the rows it finds by kind (geocode.ts Place.of_kind).
 */
import list from "./place-kinds.json" with { type: "json" };

interface Kind {
  en: string[];
  es?: string[];
  page?: unknown;
}

/** The words to look up: lower case, no accents, apostrophes or end marks, and none that only say "near me". */
export function kindPhrase(query: string): string {
  let words = query.normalize("NFD").replace(/[\p{M}'\u2019.?!]/gu, "").toLowerCase().trim().replace(/\s+/g, " ");
  for (const ask of list.asks) words = new RegExp(ask).exec(words)?.[1] ?? words;
  return words;
}

/** Whether the words say where to look, other than here: "coffee in Bethesda". */
export function namesSpot(query: string): boolean {
  return new RegExp(list.place).test(kindPhrase(query));
}

const singulars = (word: string): string[] => [word, word.replace(/ies$/, "y"), word.replace(/es$/, ""), word.replace(/s$/, "")];

/** The kind the page answers itself that the whole phrase asks for, singular or plural; null for anything else. */
export function kindOf(query: string): string | null {
  const [first, ...rest] = kindPhrase(query).replace(/-/g, " ").split(" ");
  const last = rest.pop();
  const forms = singulars(first).flatMap((a) => (last ? singulars(last).map((b) => [a, ...rest, b].join(" ")) : a));
  for (const [id, kind] of Object.entries(list.kinds as Record<string, Kind>)) {
    if (kind.page && [...kind.en, ...(kind.es ?? [])].some((word) => forms.includes(word))) return id;
  }
  return null;
}
