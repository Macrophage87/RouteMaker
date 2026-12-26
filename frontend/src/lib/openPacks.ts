/**
 * What of the kept maps for no signal (lib/regionPack.ts) is opened, unzipped and read, for a plan (lib/offlinePlan.ts),
 * a place search (lib/offlineSearch.ts) and a ride (RideMode.tsx): the kept squares near it, from whichever maps
 * (lib/squares.ts pickSquares), joined as one network (lib/joinSquares.ts); or a whole pack kept from before, as it
 * was. One network at a time for each: the last is let go before the next is read.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { joinSquares } from "./joinSquares.ts";
import { JOIN_WINDOW_M, type CorridorGraph } from "./offlineRouter.ts";
import { readPack } from "./packReader.ts";
import { covers, indexedDbStore, keptPacks, keptSquares, packFor, storedAreas, type KeptPack, type PackStore } from "./regionPack.ts";
import { noteUsed } from "./ridePool.ts";
import { OPEN_LESS_MILES, OPEN_MILES, SQUARE_DEG, milesTo, moreSquares, pickSquares, squareAt, squareXY } from "./squares.ts";

export interface OpenedPack {
  graph: CorridorGraph;
  levelFactor: number[];
  /** Each ride type's prices, where the map was kept with them. */
  levelFactors?: Record<string, number[]>;
}

/** What to open: one whole pack, or squares, those nearest first. */
export type Ground = { whole: string } | { squares: string[] };

const pricesOf = (kept: KeptPack) => ({ levelFactor: kept.levelFactor, ...(kept.levelFactors ? { levelFactors: kept.levelFactors } : {}) });

/** Kept whole pack `id`'s network and its stored level prices; null when it is not kept or cannot be read. */
export async function openPack(id: string, store: PackStore = indexedDbStore): Promise<OpenedPack | null> {
  const kept = keptPacks().find((k) => k.id === id && !k.squares);
  if (!kept) return null;
  try {
    const bytes = await store.get(kept.key);
    const graph = bytes && (await readPack(bytes));
    return graph ? { graph, ...pricesOf(kept) } : null;
  } catch {
    return null;
  }
}

/** Kept squares as one network, at the prices of the newest map among them; null when none can be read. */
export async function openSquares(ids: readonly string[], store: PackStore = indexedDbStore): Promise<OpenedPack | null> {
  const kept = keptSquares();
  const has = ids.filter((id) => kept.has(id));
  if (!has.length) return null;
  const newest = has.map((id) => kept.get(id)!.map).reduce((a, b) => (b.buildId > a.buildId ? b : a));
  const read = async (index: number) => {
    const id = has[index];
    try {
      // Updated since: its new bytes.
      const bytes = (await store.get(kept.get(id)!.sha256)) ?? (await store.get(keptSquares().get(id)?.sha256 ?? ""));
      return bytes && (await readPack(bytes));
    } catch {
      return null;
    }
  };
  // Opened for want of a signal: the rides' own of them are the last to be let go (lib/ridePool.ts).
  noteUsed(keptPacks(), has);
  const graph = await joinSquares(has.map((id) => kept.get(id)!.bytes), read);
  return graph && { graph, ...pricesOf(newest) };
}

/** What a ground is made of, with each part's checksum: a newer copy is another. */
function partsOf(ground: Ground): string[] {
  if ("whole" in ground) {
    const kept = keptPacks().find((k) => k.id === ground.whole);
    return [`${ground.whole}@${kept?.sha256 ?? ""}@${kept?.buildId ?? ""}`];
  }
  const kept = keptSquares();
  return ground.squares.map((id) => `${id}@${kept.get(id)?.sha256 ?? ""}`);
}

/** Names the ground's exact files, for what was worked out on them. */
export const groundKey = (ground: Ground): string => partsOf(ground).join(" ");

/** One opened network, held until another is needed or it is let go. */
export function openedGround(store: PackStore = indexedDbStore) {
  let held: { parts: ReadonlySet<string>; open: Promise<OpenedPack | null>; reading: boolean } | null = null;
  const has = (ground: Ground) => held !== null && partsOf(ground).every((part) => held!.parts.has(part));
  return {
    /** Whether one is held, and all read. */
    ready: () => held !== null && !held.reading,
    /** Whether the one held has all of `ground`. */
    has,
    /** `ground`'s network: the one held where that has all of `need` (all of the ground, unless said), else read. */
    hold(ground: Ground, need: Ground = ground): Promise<OpenedPack | null> {
      if (held && has(need)) return held.open;
      // One still being read ends first, and goes, so two are never read side by side.
      const before = held?.reading ? held.open.then(() => undefined) : null;
      held = null;
      const start = () => ("whole" in ground ? openPack(ground.whole, store) : openSquares(ground.squares, store));
      const mine = { parts: new Set(partsOf(ground)), open: before ? before.then(start) : start(), reading: true };
      held = mine;
      // Not readable this time: tried again the next.
      void mine.open.then((pack) => {
        mine.reading = false;
        if (!pack && held === mine) held = null;
      });
      return mine.open;
    },
    release(): void {
      held = null;
    },
  };
}

// ---- What to open ------------------------------------------------------------------------------------------------------

/**
 * The kept whole pack that holds every point of a plan, by the areas last listed; null when none does (or none is kept).
 */
export function packForPlan(points: readonly LonLat[]): string | null {
  const id = packFor(points[0]);
  if (!id) return null;
  const areas = storedAreas();
  // Areas not known (kept before they were listed): the search itself says whether the points are on its roads.
  if (!areas || !areas.areas[id]) return id;
  return points.every((p) => covers(id, p, areas)) ? id : null;
}

/**
 * What to open for a plan, one after another until a route is found: with every point in a kept square, whichever map it
 * came from, those near the straight lines between them, then more of those kept; then the whole pack that holds them all.
 */
export function groundsForPlan(points: readonly LonLat[]): Ground[] {
  const out: Ground[] = [];
  const kept = keptSquares();
  if (kept.size && points.every((p) => kept.has(squareAt(p)))) {
    const near = pickSquares(kept, [points]);
    out.push({ squares: near });
    const more = moreSquares(kept, [points]);
    if (more.some((id) => !near.includes(id))) out.push({ squares: more });
  }
  const whole = packForPlan(points);
  if (whole) out.push({ whole });
  return out;
}

/** What to open for a place search near `near`: the kept squares round it, then more of them; or a whole pack. */
export function groundsForSearch(near: LonLat | null | undefined): Ground[] {
  const kept = keptSquares();
  const whole = packFor(near) ?? keptPacks().find((k) => !k.squares)?.id ?? null;
  const holds = near && kept.has(squareAt(near));
  if (!kept.size || (whole && !holds)) return whole ? [{ whole }] : [];
  const [x, y] = squareXY([...kept.keys()][0]);
  const spot: LonLat = near ?? [(x + 0.5) * SQUARE_DEG, (y + 0.5) * SQUARE_DEG];
  const squares = pickSquares(kept, [[spot]]);
  const more = moreSquares(kept, [[spot]]);
  return [...(squares.length ? [{ squares }] : []), ...(more.some((id) => !squares.includes(id)) ? [{ squares: more }] : [])];
}

/** The planned route from where the rider is along it. */
export interface Ahead {
  line: readonly LonLat[];
  progressM: number;
}

function lineAhead({ line, progressM }: Ahead, lengthM = Infinity): LonLat[] {
  let at = 0;
  let from = -1;
  for (let i = 1; i < line.length; i++) {
    const next = at + haversineM(line[i - 1], line[i]);
    if (from < 0 && next > progressM) from = i - 1;
    if (from >= 0 && next >= progressM + lengthM) return line.slice(from, i + 1);
    at = next;
  }
  return line.slice(from < 0 ? line.length - 1 : from);
}

/**
 * The kept maps for one ride: `open` opens the kept squares near the rider and the route ahead (or the whole pack
 * covering the rider), held for the ride while they hold what is near; then what is near now. `more`, where no way was
 * found on them: more of those kept, once in each square ridden. `moved`, at each position: opens what the rider rode
 * into, only once something was opened, and only as they cross into another square, so a ride with a signal does nothing.
 */
export function ridePacks(store: PackStore = indexedDbStore) {
  const opened = openedGround(store);
  let square = "";
  let moreIn = "";
  const open = (here: LonLat | null | undefined, ahead?: Ahead): Promise<OpenedPack | null> | null => {
    const kept = keptSquares();
    if (here) square = squareAt(here);
    if (here && (kept.has(square) || (kept.size && !holdsWhole(here)))) {
      const squares = pickSquares(kept, [[here], ahead ? lineAhead(ahead) : []], undefined, here);
      if (squares.some((id) => milesTo(id, [[here]], OPEN_MILES) <= OPEN_MILES)) {
        const soon = [[here], ahead ? lineAhead(ahead, JOIN_WINDOW_M) : []];
        const need = squares.filter((id) => milesTo(id, soon, OPEN_LESS_MILES) <= OPEN_LESS_MILES);
        return opened.hold({ squares }, { squares: need.length ? need : squares });
      }
    }
    const whole = packFor(here);
    return whole ? opened.hold({ whole }) : null;
  };
  return {
    any: () => keptPacks().length > 0,
    open,
    more(here: LonLat): Promise<OpenedPack | null> | null {
      const kept = keptSquares();
      const at = squareAt(here);
      if (!opened.ready() || moreIn === at || !kept.has(at)) return null;
      moreIn = at;
      const squares = moreSquares(kept, [[here]]);
      return opened.has({ squares }) ? null : opened.hold({ squares });
    },
    moved(here: LonLat, ahead: () => Ahead): void {
      if (opened.ready() && squareAt(here) !== square) void open(here, ahead());
    },
  };
}

/** Whether a kept whole pack's area is known to hold `here` (packFor may also answer the only one kept). */
function holdsWhole(here: LonLat): boolean {
  const areas = storedAreas();
  return keptPacks().some((k) => !k.squares && covers(k.id, here, areas));
}
