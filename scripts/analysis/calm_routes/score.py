"""Step 6: every fix scored under both readings of LTS 2.5.

    score.py WORK MAP_DIR          after trips.py; Workers: NPROC, CACHE_GB

trips.py scored the fixes of reading a (2.5 a barrier). This scores reading b's own, then the
fixes rated 3 or worse that give either reading's trips 40 or more calm ways on the other reading
too, so that every one has both numbers. A stretch rated 3 or worse also gets the crossings it
still needs, counted with it as its package; a crossing rated 2.5 is on the line, and is listed
but not added.

Writes MAP_DIR/scores.pkl.
"""

from __future__ import annotations

import collections
import pickle
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above
from calm_routes.trips import gained, in_parallel  # noqa: E402

# Each reading's network and scorer, in every forked worker.
NET: dict = {}
RATING: dict = {}
NOTHING = np.zeros(0, np.int32), np.zeros(0, np.float32)


def job(j):
    """One fix on one reading: what it gives alone, the crossings it still needs, and what it
    gives with the needed ones."""
    key, reading, F, X = j
    scorer, net, da = NET[reading]["scorer"], NET[reading]["net"], NET["da"]
    if not F:
        X = [n for n in X if net.barrier[n]]
        idx, v = scorer.score(X=X, da=da) if X else NOTHING
        return key, reading, idx.astype(np.int32), v, [], [], idx.astype(np.int32), v
    idx, v = scorer.score(F=F, X=X, da=da)
    left = scorer.remaining_barriers(F, set(X))
    needed = [n for n in left if RATING.get(n) is None or RATING[n] > 2.5]
    marginal = [n for n in left if n not in needed]
    pidx, pv = scorer.score(F=F, X=list(X) + needed, da=da) if needed else (idx, v)
    return key, reading, idx.astype(np.int32), v, needed, marginal, pidx.astype(np.int32), pv


def job_chunk(chunk):
    return [job(j) for j in chunk]


def item_of(c, src: str) -> dict:
    stretch = c["kind"] == "stretch"
    key = (c["kind"], tuple(sorted(c["edges"] if stretch else c["nodes"])))
    return {
        "key": key,
        "kind": c["kind"],
        "name": c.get("name"),
        "edges": c["edges"],
        "nodes": [] if stretch else c["nodes"],
        "level": c["level"],
        "rated_cross": c.get("rated_cross"),
        "fix_m": c.get("fix_m", 0.0),
        "src": src,
        # Rated 2.5 at worst: on the line, so never ranked with the rest.
        "le25": False,
    }


def main(work: str, map_dir: str) -> int:
    t0 = time.time()
    C.read_meta(work)
    out = Path(map_dir)
    S = {}
    for t in C.READINGS:
        with (out / f"net_{t}.pkl").open("rb") as f:
            S[t] = pickle.load(f)
    with (out / "trips.pkl").open("rb") as f:
        trips = pickle.load(f)
    with (out / "scores_a.pkl").open("rb") as f:
        cands_a = pickle.load(f)["cands"]
    orig, dest, da = trips["orig"], trips["dest"], trips["da"]
    assert len(S["a"]["E"]) == len(S["b"]["E"]), "the two readings are not of one network"
    l2, busy_b = S["a"]["E"].l2.values, S["b"]["E"].busy.values
    RATING.update(S["a"]["rating"])
    NET["da"] = da
    d0 = {"a": trips["d0_a"]}
    for t in C.READINGS:
        net = C.of(S[t])
        ko, kd, extra = C.ends(net, orig, dest)
        if t not in d0:
            d0[t] = C.low_dist(net.G, ko, kd, extra, C.SEARCH_LIMIT_M)
        NET[t] = {"net": net, "scorer": C.Scorer(net, ko, kd, extra, d0[t])}
        C.log(f"reading {t}: calm {float((d0[t] <= C.DETOUR_CAP * da).mean()):.4f}")

    items = {}
    for c in cands_a:
        it = item_of(c, "a")
        if it["kind"] == "stretch":
            it["le25"] = bool(max(l2[c["edges"]]) < 6)
        else:
            it["le25"] = c["rated_cross"] is not None and c["rated_cross"] <= 2.5
        it |= {"a_idx": c["sp_idx"], "a_v": c["sp_v"], "alone_a": c["alone"]}
        if c["alone"] >= C.MIN_ITEM or not it["le25"]:
            items[it["key"]] = it

    jobs = []
    for c in S["b"]["cands"]:
        it = item_of(c, "b")
        items.setdefault(it["key"], it)
        jobs.append((it["key"], "b", list(c["edges"]), list(it["nodes"])))
    done = {j[0] for j in jobs}
    for k, it in items.items():
        if it["src"] == "a" and not it["le25"] and it["alone_a"] >= C.MIN_ITEM and k not in done:
            jobs.append((k, "b", [e for e in it["edges"] if busy_b[e]], it["nodes"]))
    for k, _, idx, v, needed, _, pidx, pv in in_parallel(job_chunk, jobs, "reading b", t0):
        items[k] |= {
            "b_idx": idx,
            "b_v": v,
            "alone_b": gained(idx, v, da, d0["b"]),
            "needs_b": needed,
            "package_b": gained(pidx, pv, da, d0["b"]),
        }

    jobs = []
    for k, it in items.items():
        worth = max(it.get("alone_a", 0), it.get("alone_b", 0)) >= C.MIN_ITEM
        # A crossing needs nothing else, and trips.py has scored reading a's.
        if worth and not it["le25"] and not (it["src"] == "a" and it["kind"] == "crossing"):
            jobs.append((k, "a", list(it["edges"]), list(it["nodes"])))
    for k, it in items.items():
        if it["le25"] and it["alone_a"] >= C.MIN_ITEM and it["kind"] == "stretch":
            jobs.append((k, "a", list(it["edges"]), []))
    for k, _, idx, v, needed, marginal, pidx, pv in in_parallel(job_chunk, jobs, "reading a", t0):
        it = items[k]
        if it["src"] == "b":
            it |= {"a_idx": idx, "a_v": v, "alone_a": gained(idx, v, da, d0["a"])}
        it |= {
            "needs_a": needed,
            "marginal_a": marginal,
            "package_a": gained(pidx, pv, da, d0["a"]),
        }

    keep = []
    for it in items.values():
        if max(it.get("alone_a", 0), it.get("alone_b", 0)) < C.MIN_ITEM:
            continue
        for t in C.READINGS:
            it.setdefault(f"alone_{t}", 0)
            it.setdefault(f"{t}_idx", NOTHING[0])
            it.setdefault(f"{t}_v", NOTHING[1])
            it.setdefault(f"package_{t}", it[f"alone_{t}"])
            it.setdefault(f"needs_{t}", [])
        it.setdefault("marginal_a", [])
        keep.append(it)
    kinds = collections.Counter((it["kind"], "2.5" if it["le25"] else "3 or worse") for it in keep)
    C.log("fixes worth listing", len(keep), dict(kinds))
    with (out / "scores.pkl").open("wb") as f:
        pickle.dump({"items": keep, "d0_a": d0["a"], "d0_b": d0["b"]}, f)
    C.log(f"done, {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: score.py WORK MAP_DIR")
    sys.exit(main(*sys.argv[1:]))
