"""The calm network, and what a fix does to it: the rules every step of the simulation shares.

- Calm: rated at or under the reading's calm level (2, or 2.5) and ridden. Steps and short
  walk-your-bike links are walked, so they are neither calm nor busy.
- Busy: rated above it. A bus platform and a rated sidewalk are never busy: riding on one, or
  beside one, is not a road crossing.
- A node is a barrier where a busy road passes through it (two or more busy pieces meet there),
  unless its crossing is rated calm. A busy road that ends there (the stem of a T) does not split
  the calm street running past its end.
- A busy node with no rating, or with no way straight across, stays a barrier: nobody has said it
  is calm. `unrated_barriers` finds them, so the summary can say how much rests on that.
- A junction of calm streets alone that is rated hard to cross splits them too, except for a
  street ridden straight on (the same name on both sides). Where any node of the junction is on a
  busy road, only that node is a barrier.
- Calm pieces under 400 m (a quarter mile) in all are stubs: homes and jobs join larger ones.

The 400 m, 40 m and 300 m below, the 1.25 detour limit and the trip lengths are our defaults,
unmeasured.
"""

from __future__ import annotations

import collections
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra, shortest_path

MI = 1609.344
FT = 0.3048
ISLAND_MIN_M, MEDIAN_M, SNAP_M = 400.0, 40.0, 300.0
MIN_TRIP_M, MAX_TRIP_M = 0.25 * MI, 3.5 * MI
# A trip is calm when its all-calm way is at most this many times its shortest way.
DETOUR_CAP = 1.25
# How far a calm way is searched, as a share of the shortest: the report's loosest cap is 1.5.
KEEP = 1.5
SEARCH_LIMIT_M = MAX_TRIP_M * KEEP + 1
# A fix that gives fewer of the trips than this a calm way is not listed.
MIN_ITEM = 40
SEED = 20261212
# The two readings of LTS 2.5, which sits on the line between calm and busy: "a" counts it as
# busy, "b" as calm. A place is only featured when it ranks high under both.
READINGS = {"a": 2.0, "b": 2.5}

# Distances are measured on a flat map around one point. This point is the first study's, and
# areas near its latitude keep it so that their numbers compare with the studies already done; an
# area further north or south gets its own middle (`center_for`), or widths would be off by over
# 1% for each degree.
STUDY_CENTER = (38.9, -77.02)
STUDY_CENTER_REACH_DEG = 0.75
LAT0, LON0 = STUDY_CENTER
KX, KY = 111320 * math.cos(math.radians(LAT0)), 110540.0


def set_center(lat: float, lon: float) -> None:
    global LAT0, LON0, KX
    LAT0, LON0 = lat, lon
    KX = 111320 * math.cos(math.radians(lat))


def center_for(lat: float, lon: float) -> tuple[float, float]:
    if abs(lat - STUDY_CENTER[0]) <= STUDY_CENTER_REACH_DEG:
        return STUDY_CENTER
    return round(lat, 3), round(lon, 3)


def read_meta(work: str | Path) -> dict:
    """The area's settings (area.py), with the flat map's center set from them."""
    meta = json.loads((Path(work) / "meta.json").read_text(encoding="utf-8"))
    set_center(*meta["center"])
    return meta


def proj(lon, lat):
    return (np.asarray(lon) - LON0) * KX, (np.asarray(lat) - LAT0) * KY


def line_m(pts):
    """A piece's lon/lat points as metres on the flat map."""
    return np.c_[proj(pts[:, 0], pts[:, 1])]


def lonlat(x, y):
    return x / KX + LON0, y / KY + LAT0


def workers() -> int:
    return max(1, int(os.environ.get("NPROC", 2)))


def log(*parts) -> None:
    print(*parts, flush=True)
    sys.stdout.flush()


def short(name):
    """A street name as a table or a map label says it."""
    if not isinstance(name, str):
        return None
    name = re.sub(r" (bike lane|cycle track|Cycle Track|bikeway|Cycleway|Cycletrack)$", "", name)
    for a, b in (
        ("Northwest", "NW"), ("Northeast", "NE"), ("Southwest", "SW"), ("Southeast", "SE"),
        ("Street", "St"), ("Avenue", "Ave"), ("Road", "Rd"), ("Boulevard", "Blvd"),
        ("Drive", "Dr"), ("Place", "Pl"), ("Parkway", "Pkwy"), ("Circle", "Cir"),
        ("Terrace", "Ter"), ("Martin Luther King Junior", "MLK Jr"),
    ):  # fmt: skip
        name = re.sub(rf"\b{a}\b", b, name)
    return name


class Net:
    """One state of the calm network: which pieces are calm or busy, which nodes are opened."""

    def __init__(self, S, calm, busy, force_open=(), cross_max=2.0):
        E = S["E"]
        self.S, self.calm, self.busy, self.cross_max = S, calm, busy, cross_max
        nn = len(S["nxy"])
        A, B, names = E.a.values, E.b.values, E.name.values
        busy_at = collections.defaultdict(list)
        for i in np.flatnonzero(busy):
            busy_at[A[i]].append(i)
            busy_at[B[i]].append(i)
        rating, jid_of, busy_j = S["rating"], S["jid_of"], S["busy_j"]
        barrier = np.zeros(nn, bool)
        calm_barrier = np.zeros(nn, bool)
        for n, es in busy_at.items():
            if len(es) >= 2:
                r = rating.get(n)
                barrier[n] = r is None or r > cross_max
        for n, r in rating.items():
            if n in busy_at or r is None:
                continue
            if r > cross_max and jid_of.get(n) not in busy_j:
                calm_barrier[n] = barrier[n] = True
        for n in force_open:
            barrier[n] = calm_barrier[n] = False
        self.force_open = set(force_open)
        self.busy_at, self.barrier, self.cb = busy_at, barrier, calm_barrier
        idx = np.flatnonzero(calm)
        key_of = {}

        def key(n, i):
            # At a barrier each calm piece has an end of its own, so nothing joins there.
            if not barrier[n]:
                k = n
            elif calm_barrier[n] and isinstance(names[i], str) and names[i]:
                k = (n, "name:" + names[i])
            else:
                k = (n, i)
            return key_of.setdefault(k, len(key_of))

        ka = np.fromiter((key(A[i], i) for i in idx), np.int64, len(idx))
        kb = np.fromiter((key(B[i], i) for i in idx), np.int64, len(idx))
        nk = len(key_of)
        w = E.len.values[idx]
        # Two calm pieces between the same two ends: the shorter (a sparse matrix would add them).
        r, c, ww = np.r_[ka, kb], np.r_[kb, ka], np.r_[w, w]
        o = np.lexsort((ww, c, r))
        r, c, ww = r[o], c[o], ww[o]
        first = np.r_[True, (r[1:] != r[:-1]) | (c[1:] != c[:-1])] if len(r) else np.zeros(0, bool)
        self.G = coo_matrix((ww[first], (r[first], c[first])), shape=(nk, nk)).tocsr()
        self.nk, self.calm_idx, self.ka, self.kb = nk, idx, ka, kb
        keys_at = collections.defaultdict(list)
        key_node = np.zeros(nk, np.int64)
        for k, v in key_of.items():
            n = k[0] if isinstance(k, tuple) else k
            keys_at[n].append(v)
            key_node[v] = n
        self.keys_at, self.key_node = keys_at, key_node
        ncomp, island = connected_components(self.G, directed=False)
        self.island = island
        self.isl_len = np.bincount(island[ka], weights=w, minlength=ncomp)
        pos = np.full(len(E), -1)
        pos[idx] = np.arange(len(idx))
        self.pos = pos

    def block_keys(self, snap_edge, snap_end):
        """The end each block joins the network at; -1 where it has no calm street near."""
        ck = np.full(len(snap_edge), -1, np.int64)
        ok = snap_edge >= 0
        p = self.pos[snap_edge[ok]]
        assert (p >= 0).all(), "a block joins a piece that is not calm"
        ck[ok] = np.where(snap_end[ok] == 0, self.ka[p], self.kb[p])
        return ck


def of(S, calm=None, busy=None, force_open=()):
    """The network of a build.py file, as built or with some pieces and nodes changed."""
    E = S["E"]
    return Net(
        S,
        E.calm.values if calm is None else calm,
        E.busy.values if busy is None else busy,
        force_open=force_open,
        cross_max=S["cross_max"],
    )


def unrated_barriers(net: Net) -> list[int]:
    """The barriers that are one only because nobody has rated crossing there."""
    rating = net.S["rating"]
    return [int(n) for n in np.flatnonzero(net.barrier) if rating.get(int(n)) is None]


def ends(net: Net, orig, dest):
    """Each trip's two ends on the calm network, and the metres from its blocks to them."""
    b = net.S["blocks"]
    ck = net.block_keys(b.snap_edge.values, b.snap_end.values)
    return ck[orig], ck[dest], b.cacc.values[orig] + b.cacc.values[dest]


def calm_distance(net: Net, orig, dest, limit=SEARCH_LIMIT_M):
    ko, kd, extra = ends(net, orig, dest)
    return low_dist(net.G, ko, kd, extra, limit)


def low_dist(G, ko, kd, extra, lim):
    """The all-calm distance of each trip (inf where there is none within `lim`)."""
    valid = (ko >= 0) & (kd >= 0)
    d = np.full(len(ko), np.inf)
    sources = np.unique(ko[valid])
    row = np.full(G.shape[0], -1)
    row[sources] = np.arange(len(sources))
    of_trip = row[np.clip(ko, 0, None)]
    for s in range(0, len(sources), 300):
        src = sources[s : s + 300]
        M = dijkstra(G, directed=False, indices=src, limit=lim)
        sel = valid & (of_trip >= s) & (of_trip < s + len(src))
        d[sel] = M[row[ko[sel]] - s, kd[sel]] + extra[sel]
    return d


class Scorer:
    """What a fix would do, on one state of the network: F is the pieces it makes calm, X the
    nodes it opens. Only a small graph of the fix is added to distances already known, so the
    distances are exact without building the network again (trips.py's VERIFY=1 checks it).

    A node of a fixed stretch stays a barrier where another busy road still passes through it and
    its crossing is rated hard, or not rated."""

    def __init__(self, net, ko, kd, extra, d0, lim=SEARCH_LIMIT_M, cache=4000):
        self.net, self.ko, self.kd, self.extra, self.d0, self.lim = net, ko, kd, extra, d0, lim
        self.valid = (ko >= 0) & (kd >= 0)
        self.koc, self.kdc = np.clip(ko, 0, None), np.clip(kd, 0, None)
        # The distances kept from each end, capped by memory: a large county's network is 0.9 MB
        # a row, so 4,000 rows would be 3.6 GB in every worker. A dropped row is worked out again.
        gb = float(os.environ.get("CACHE_GB", 1.2))
        self.cache = collections.OrderedDict()
        self.cmax = min(cache, max(50, int(gb * 1e9 / (4 * max(net.nk, 1)))))

    def rows(self, keys):
        # The rows this call needs are marked used first, so none of them is dropped during it.
        for k in keys:
            if k in self.cache:
                self.cache.move_to_end(k)
        need = [k for k in keys if k not in self.cache]
        out = {k: self.cache[k] for k in keys if k in self.cache}
        if need:
            M = dijkstra(self.net.G, directed=False, indices=need, limit=self.lim)
            for k, r in zip(need, M.astype(np.float32), strict=True):
                self.cache[k] = r
                out[k] = r
                if len(self.cache) > self.cmax:
                    self.cache.popitem(last=False)
        return np.vstack([out[k] for k in keys])

    def remaining_barriers(self, F, X=()):
        """The fix's nodes that stay barriers once F is calm."""
        net, S = self.net, self.net.S
        A, B = S["E"].a.values, S["E"].b.values
        fixed = set(F)
        out = []
        for n in sorted({A[i] for i in F} | {B[i] for i in F}):
            if n in X or n in net.force_open:
                continue
            if sum(e not in fixed for e in net.busy_at.get(n, [])) >= 2:
                r = S["rating"].get(n)
                if r is None or r > net.cross_max:
                    out.append(n)
        return out

    def score(self, F=(), X=(), da=None, keep=KEEP):
        """The trips the fix makes shorter to ride calmly, and their new calm distance (left out
        where it is over `keep` times the shortest way, `da`)."""
        net = self.net
        E = net.S["E"]
        A, B, L = E.a.values, E.b.values, E.len.values
        opened = set(X)
        nodes = sorted({A[i] for i in F} | {B[i] for i in F} | opened)
        rem = set(self.remaining_barriers(F, opened)) if F else set()
        none = np.zeros(0, np.int64), np.zeros(0, np.float32)
        gnode, gedges, portals = {}, [], []
        for n in nodes:
            if n in rem and n not in opened:
                continue
            for k in net.keys_at.get(n, []):
                portals.append(k)
                gedges.append((("p", k), ("n", n), 0.0))
        for i in F:
            ea = ("n", A[i]) if A[i] not in rem else ("e", A[i], i)
            eb = ("n", B[i]) if B[i] not in rem else ("e", B[i], i)
            gedges.append((ea, eb, float(L[i])))
        portals = sorted(set(portals))
        if not portals:
            return none
        P = len(portals)
        pidx = {k: j for j, k in enumerate(portals)}
        R = self.rows(portals)
        # The fix's own graph: its ends on the calm network first, then its nodes.
        for a, b, _ in gedges:
            for x in (a, b):
                if x[0] != "p":
                    gnode.setdefault(x, len(gnode))
        size = P + len(gnode)
        M = np.full((size, size), np.inf)
        np.fill_diagonal(M, 0)
        M[:P, :P] = R[:, portals]
        for a, b, w in gedges:
            i, j = (pidx[x[1]] if x[0] == "p" else P + gnode[x] for x in (a, b))
            w = max(w, 1e-3)  # a zero in a dense graph means no edge
            if w < M[i, j]:
                M[i, j] = M[j, i] = w
        C = shortest_path(M, method="FW", directed=False)[:P, :P]
        if not (C < M[:P, :P] - 1e-6).any():
            return none
        Ao, Bd = R[:, self.koc], R[:, self.kdc]
        at_least = Ao.min(axis=0) + Bd.min(axis=0) + self.extra
        ci = np.flatnonzero(self.valid & (at_least < self.d0) & (at_least <= keep * da))
        if len(ci) == 0:
            return ci, none[1]
        Ao, Bd = Ao[:, ci], Bd[:, ci]
        Xq = np.full((len(ci), P), np.inf, np.float32)
        Cf = C.astype(np.float32)
        for p in range(P):
            Xq = np.minimum(Xq, Ao[p][:, None] + Cf[p][None, :])
        v = (Xq + Bd.T).min(axis=1) + self.extra[ci]
        good = (v < self.d0[ci] - 0.5) & (v <= keep * da[ci])
        return ci[good], v[good].astype(np.float32)
