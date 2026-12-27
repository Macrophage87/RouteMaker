"""Step 5: the trips, and what each fix does for them where LTS 2.5 is a barrier (reading a).

    trips.py WORK MAP_DIR [TRIPS=100000]

A trip starts at a block drawn by its homes and ends at one drawn by its jobs and homes within
3.5 mi. It is kept when at least one end is in the area and its shortest way, whatever the
traffic, is 0.25 to 3.5 mi. The same seed draws the same trips for the same area, so two maps are
compared on nearly the same ones. A trip is calm when its all-calm way is at most 1.25 times its
shortest. They are modeled trips, not counts of riders.

A stretch's score is its own pieces made calm: a crossing on it where another busy road still
passes stays a barrier, and is what the stretch "also needs". A crossing's score is its nodes
opened.

Writes MAP_DIR/trips.pkl and scores_a.pkl. Workers: NPROC (2), each keeping CACHE_GB (1.2) of
distances. VERIFY=1 also scores three stretches and three crossings by building the whole network
again with the fix in it, and stops if any count differs.
"""

from __future__ import annotations

import os
import pickle
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above

# Origins drawn a batch, as a share of the trips wanted, and how many batches before the area
# is taken to hold too few trips (our defaults).
DRAW_SHARE, MAX_BATCHES = 1.8, 30
CHUNK = 40
# The scorer, in every forked worker.
CTX: dict = {}


def any_way(S):
    """Every piece, whatever its level, as a graph of nodes."""
    E = S["E"]
    return coo_matrix(
        (np.r_[E.len, E.len], (np.r_[E.a, E.b], np.r_[E.b, E.a])), shape=(len(S["nxy"]),) * 2
    ).tocsr()


def draw(S, wanted: int):
    """Each trip's two blocks and its shortest distance."""
    blocks = S["blocks"]
    rng = np.random.default_rng(C.SEED)
    at = np.c_[C.proj(blocks.lon.values, blocks.lat.values)]
    tree = cKDTree(at)
    homes, weight = blocks.homes.values.astype(float), blocks.W.values.astype(float)
    inside = blocks.in_area.values.astype(bool)
    if homes.sum() == 0:
        raise SystemExit("trips.py: no homes in the region")
    graph = any_way(S)
    node, access = blocks.anode.values, blocks.aacc.values
    kept, got = [], 0
    for batch in range(1, MAX_BATCHES + 1):
        draws = rng.choice(len(blocks), size=int(wanted * DRAW_SHARE), p=homes / homes.sum())
        orig, dest = [], []
        for o, n in zip(*np.unique(draws, return_counts=True), strict=True):
            near = np.array(tree.query_ball_point(at[o], C.MAX_TRIP_M), dtype=int)
            near = near[near != o]
            w = weight[near]
            if w.sum() == 0:
                continue
            orig += [o] * int(n)
            dest += list(rng.choice(near, size=n, p=w / w.sum()))
        orig, dest = np.array(orig, dtype=np.int64), np.array(dest, dtype=np.int64)
        order = rng.permutation(len(orig))
        orig, dest = orig[order], dest[order]
        crossing = inside[orig] | inside[dest]
        orig, dest = orig[crossing], dest[crossing]
        dist = np.full(len(orig), np.inf)
        sources = np.unique(node[orig])
        for s in range(0, len(sources), 300):
            src = sources[s : s + 300]
            M = dijkstra(graph, directed=False, indices=src, limit=C.MAX_TRIP_M + 1)
            sel = np.isin(node[orig], src)
            r = np.searchsorted(src, node[orig[sel]])
            dist[sel] = M[r, node[dest[sel]]] + access[orig[sel]] + access[dest[sel]]
        keep = (dist >= C.MIN_TRIP_M) & (dist <= C.MAX_TRIP_M)
        kept.append((orig[keep], dest[keep], dist[keep]))
        got += int(keep.sum())
        C.log(f"batch {batch}: {len(order):,} drawn, {int(keep.sum()):,} kept, {got:,} so far")
        if got >= wanted:
            break
    orig, dest, dist = (np.concatenate(part)[:wanted] for part in zip(*kept, strict=True))
    if len(orig) == 0:
        raise SystemExit("trips.py: no trip could be drawn: the map's roads do not reach the area")
    return orig, dest, dist


def gained(idx, v, da, d0, cap=C.DETOUR_CAP) -> int:
    """How many trips a score makes calm that were not."""
    return int(((v <= cap * da[idx]) & (d0[idx] > cap * da[idx])).sum())


def score_chunk(chunk):
    scorer, cands, da = CTX["scorer"], CTX["cands"], CTX["da"]
    out = []
    for i in chunk:
        c = cands[i]
        if c["kind"] == "stretch":
            idx, v = scorer.score(F=c["edges"], da=da)
        else:
            idx, v = scorer.score(X=c["nodes"], da=da)
        out.append((i, idx.astype(np.int32), v))
    return out


def verify(S, orig, dest, da, d0) -> None:
    """The scorer against whole networks rebuilt with the fix in them."""
    E, cands = S["E"], S["cands"]
    stretch = [i for i, c in enumerate(cands) if c["kind"] == "stretch"]
    crossing = [i for i, c in enumerate(cands) if c["kind"] == "crossing"]
    # The fixes tried are spread over the list, so that they are not three of one short street.
    for i in [some[len(some) * k // 4] for some in (stretch, crossing) if some for k in (1, 2, 3)]:
        c = cands[i]
        calm, busy = E.calm.values.copy(), E.busy.values.copy()
        calm[c["edges"]], busy[c["edges"]] = True, False
        # Where another busy road still passes, the crossing keeps its own rating's rule.
        net = C.of(S, calm, busy, force_open=c.get("nodes", ()))
        whole = int(
            (
                (C.calm_distance(net, orig, dest) <= C.DETOUR_CAP * da) & (d0 > C.DETOUR_CAP * da)
            ).sum()
        )
        [(_, idx, v)] = score_chunk([i])
        quick = gained(idx, v, da, d0)
        C.log("verify", c["kind"], c.get("name"), "scored", quick, "whole network", whole)
        if quick != whole:
            raise SystemExit("trips.py: VERIFY: the scorer and the whole network disagree")


def in_order(cands):
    """Near fixes together, so that a worker finds the distances it needs already kept."""

    def key(i):
        c = cands[i]
        return c["kind"], c.get("name") or "", round(c["lat"], 3), c["lon"]

    return sorted(range(len(cands)), key=key)


def in_parallel(function, items, label, t0):
    """`function` over chunks of `items` in forked workers, which share this process's memory."""
    chunks = [items[s : s + CHUNK] for s in range(0, len(items), CHUNK)]
    if not chunks:
        return
    with get_context("fork").Pool(min(C.workers(), len(chunks))) as pool:
        for k, rows in enumerate(pool.imap_unordered(function, chunks)):
            yield from rows
            if k % 50 == 0:
                C.log(f"{label}: {k} of {len(chunks)}, {time.time() - t0:.0f}s")


def main(work: str, map_dir: str, wanted: str = "100000") -> int:
    t0 = time.time()
    C.read_meta(work)
    out = Path(map_dir)
    with (out / "net_a.pkl").open("rb") as f:
        S = pickle.load(f)
    blocks, cands = S["blocks"], S["cands"]
    orig, dest, da = draw(S, int(wanted))
    if len(orig) < int(wanted):
        C.log(f"WARNING: only {len(orig):,} of {int(wanted):,} trips could be drawn")
    net = C.of(S)
    ko, kd, extra = C.ends(net, orig, dest)
    d0 = C.low_dist(net.G, ko, kd, extra, C.SEARCH_LIMIT_M)
    inside = blocks.in_area.values.astype(bool)
    calm = d0 <= C.DETOUR_CAP * da
    C.log(f"trips {len(orig):,}, median {np.median(da) / C.MI:.3f} mi, calm {int(calm.sum()):,}")
    trips = {
        "orig": orig,
        "dest": dest,
        "da": da,
        "d0_a": d0,
        "o_in": inside[orig],
        "d_in": inside[dest],
    }
    with (out / "trips.pkl").open("wb") as f:
        pickle.dump(trips, f)
    CTX.update(scorer=C.Scorer(net, ko, kd, extra, d0), cands=cands, da=da)
    if os.environ.get("VERIFY") == "1":
        verify(S, orig, dest, da, d0)
    for i, idx, v in in_parallel(score_chunk, in_order(cands), "fixes scored", t0):
        cands[i] |= {"sp_idx": idx, "sp_v": v, "alone": gained(idx, v, da, d0)}
    with (out / "scores_a.pkl").open("wb") as f:
        pickle.dump({"cands": cands}, f)
    for c in sorted(cands, key=lambda c: -c["alone"])[:25]:
        C.log(
            c["kind"], c.get("name"), c["level"], c["alone"], round(c["lat"], 4), round(c["lon"], 4)
        )
    C.log(f"done, {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit("usage: trips.py WORK MAP_DIR [TRIPS]")
    sys.exit(main(*sys.argv[1:]))
