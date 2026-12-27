"""Step 7: the fixes named, grouped into places and ranked.

    places.py WORK MAP_DIR

- A place is one road's fixes near each other, or fixes that touch. It scores on its single best
  one: each score is divided by the best score of its reading, and the fix's combined score is
  the lower of the two, so the same fix has to pay off whether LTS 2.5 is calm or not.
- Featured: in the top 20 places under each reading alone.
- Tiers: 500 redraws of the trips; places whose 90% ranges reach the tier's first place share its
  tier, and their order within it means nothing.
- Fixes rated 2.5 at worst, or for over half their length, are listed apart ("on the line").
- Resting on no rating: the trips that would be calm if every crossing nobody rated were calm.

Writes MAP_DIR/places.pkl.
"""

from __future__ import annotations

import collections
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above

# Fixes that touch (JOIN_M) with middles this near (ANCHOR_M) are one place, and so are two of
# one road this near (SAME_ROAD_M). All our defaults, as are the counts below.
JOIN_M, ANCHOR_M, SAME_ROAD_M = 60.0, 450.0, 250.0
REDRAWS, TIERED, FEATURED_RANK = 500, 60, 20
# A fix on the line is listed from this many trips up.
LINE_MIN = 250


class Names:
    """What the fixes of one network are called."""

    def __init__(self, S):
        self.S, self.E = S, S["E"]
        E = self.E
        self.at = collections.defaultdict(collections.Counter)
        for a, b, n, L in zip(E.a, E.b, E.name, E.len, strict=True):
            if isinstance(n, str) and not n.startswith("path beside") and "Alley" not in n:
                self.at[a][C.short(n)] += L
                self.at[b][C.short(n)] += L
        self.busy_at = collections.defaultdict(list)
        self.calm_at = collections.defaultdict(list)
        for kind, table in ((E.busy, self.busy_at), (E.calm, self.calm_at)):
            for i in np.flatnonzero(kind.values):
                table[E.a.values[i]].append(i)
                table[E.b.values[i]].append(i)

    def cross(self, node, but) -> list[str]:
        return [n for n, _ in self.at[node].most_common() if n not in but]

    def crossing(self, nodes, but_edges=()):
        """The busy roads through these nodes, and the other streets there."""
        names, but = self.E.name.values, set(but_edges)
        own = {
            C.short(names[e])
            for n in nodes
            for e in self.busy_at.get(n, [])
            if e not in but and isinstance(names[e], str)
        }
        others = []
        for n in nodes:
            others += [x for x in self.cross(n, own) if x not in others]
        return sorted(own), others

    def control(self, nodes):
        rows = [self.S["row_of"][n] for n in nodes if n in self.S["row_of"]]
        if not rows:
            return "no junction row"
        return collections.Counter(self.S["control"][r] for r in rows).most_common(1)[0][0]

    def needs(self, c, needed) -> list[dict]:
        groups = collections.defaultdict(list)
        for n in needed:
            groups[self.S["med_group"].get(n, n)].append(n)
        out = []
        for nodes in groups.values():
            own, _ = self.crossing(nodes, c["edges"])
            rated = [self.S["rating"].get(n) for n in nodes]
            out.append(
                {
                    "road": " & ".join(x for x in own if x != c["road"]) or " & ".join(own),
                    "rated": max((r for r in rated if r is not None), default=None),
                    "control": self.control(nodes),
                }
            )
        return out

    def stretch(self, c) -> None:
        E, nxy = self.E, self.S["nxy"]
        edges, own = c["edges"], {C.short(c["name"])}
        nodes = sorted({E.a.values[i] for i in edges} | {E.b.values[i] for i in edges})
        P = C.line_m(nxy[nodes])
        d = np.hypot(P[:, None, 0] - P[None, :, 0], P[:, None, 1] - P[None, :, 1])
        i, j = np.unravel_index(d.argmax(), d.shape)
        along = np.argsort((P - P[i]) @ ((P[j] - P[i]) / max(d[i, j], 1)))
        named = [nodes[k] for k in along if self.cross(nodes[k], own)]
        c["road"] = C.short(c["name"])
        c["from"] = self.cross(named[0], own)[0] if named else "end of the busy section"
        c["to"] = self.cross(named[-1], own)[0] if len(named) > 1 else "end of the busy section"
        c["label"] = f"{c['road']}, {c['from']} – {c['to']}"
        c["geom"] = shapely.MultiLineString([C.line_m(E.pts.values[k]) for k in edges])
        c["fix_mi"] = c["fix_m"] / C.MI
        L, fac = E.len.values[edges], E.fac.values[edges]
        share = {f: float(L[fac == f].sum() / L.sum()) for f in ("protected", "lane", "path")}
        separate = share["protected"] + share["path"]
        if separate >= 0.5:
            c["facility"] = f"protected lane or path on {round(100 * separate)}% of it"
        elif share["lane"] >= 0.5:
            c["facility"] = f"painted lane on {round(100 * share['lane'])}% of it"
        else:
            c["facility"] = "no bike facility"
        for k in ("speed", "aadt"):
            c[k] = max((v for v in E[k].values[edges] if pd.notna(v)), default=None)
        c["share_25"] = float(L[E.l2.values[edges] == 5].sum() / L.sum())

    def crossing_item(self, c) -> None:
        E, nodes = self.E, c["nodes"]
        own, others = self.crossing(nodes)
        if not own:
            calm = {C.short(E.name.values[i]) for n in nodes for i in self.calm_at.get(n, [])}
            own = sorted(x for x in calm if x)[:1]
            others = [x for x in others if x not in own]
        c["road"] = " & ".join(own) or "(unnamed)"
        c["from"] = others[0] if others else "an unnamed path"
        c["label"] = f"{c['road']} at {c['from']}"
        c["geom"] = shapely.MultiPoint(C.line_m(self.S["nxy"][nodes]))
        c["fix_mi"], c["share_25"] = 0.0, 0.0
        here = {
            E.fac.values[e]
            for n in nodes
            for e in self.calm_at.get(n, []) + self.busy_at.get(n, [])
        }
        c["facility"] = (
            "protected lane or path meets here"
            if here & {"protected", "path"}
            else "painted lane meets here"
            if "lane" in here
            else "no bike facility"
        )


def group(pool, key):
    """The fixes as places, the best first: each joins the first place it is near."""
    places = []
    for c in sorted(pool, key=key):
        middle, home = c["geom"].centroid, None
        for p in places:
            a = p["anchor"]
            touches = c["geom"].distance(p["foot"]) <= JOIN_M
            near = touches and middle.distance(a["geom"].centroid) <= ANCHOR_M
            if near or (c["road"] == a["road"] and c["geom"].distance(a["geom"]) <= SAME_ROAD_M):
                home = p
                break
        if home is None:
            places.append({"anchor": c, "members": [c], "foot": c["geom"].buffer(1)})
        else:
            home["members"].append(c)
            home["foot"] = home["foot"].union(c["geom"].buffer(1))
    return places


def middle(geom):
    p = geom.centroid
    lon, lat = C.lonlat(p.x, p.y)
    return float(lon), float(lat)


def rank(main_items):
    """The places of the fixes rated 3 or worse, by combined score."""
    if not main_items:
        return [], 0, 0
    best_a = max(c["alone_a"] for c in main_items)
    best_b = max(c["alone_b"] for c in main_items)
    for c in main_items:
        c["comb"] = min(c["alone_a"] / max(best_a, 1), c["alone_b"] / max(best_b, 1))
    places = group(main_items, lambda c: (-c["alone_a"], -c["alone_b"]))
    for p in places:
        best = max(p["members"], key=lambda m: (m["comb"], m["alone_a"]))
        p["best"], p["comb"], p["road"] = best, best["comb"], best["road"]
        p["lon"], p["lat"] = middle(best["geom"])
    places.sort(key=lambda p: -p["comb"])
    for k, p in enumerate(places):
        p["id"] = k
        for m in p["members"]:
            m["place"] = k
    for t in C.READINGS:
        ordered = sorted(places, key=lambda p: -p["best"][f"alone_{t}"])
        for r, p in enumerate(ordered):
            p[f"rank_{t}"] = r + 1
    return places, best_a, best_b


def tiers(places, best_a, best_b, n) -> None:
    rng = np.random.default_rng(C.SEED)
    weights = np.vstack(
        [np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(REDRAWS)]
    ).astype(np.int32)
    for p in places[:TIERED]:
        ga, gb = (weights[:, p["best"][f"g_{t}"]].sum(axis=1) for t in C.READINGS)
        both = np.minimum(ga / max(best_a, 1), gb / max(best_b, 1))
        p["lo"], p["hi"] = np.percentile(both, [5, 95])
        p["a_lo"], p["a_hi"] = np.percentile(ga, [5, 95])
        p["b_lo"], p["b_hi"] = np.percentile(gb, [5, 95])
    tier, head = 1, places[0] if places else None
    for p in places[:TIERED]:
        if p["hi"] < head["lo"]:
            tier, head = tier + 1, p
        p["tier"] = tier


def share_after(S, featured, t, trips) -> float:
    """The share of trips calm with every featured place's best fix made."""
    E = S["E"]
    calm, busy, opened = E.calm.values.copy(), E.busy.values.copy(), set()
    for p in featured:
        c = p["best"]
        if c["kind"] == "stretch":
            F = [e for e in c["edges"] if busy[e]]
            calm[F], busy[F] = True, False
        else:
            net = C.of(S, calm, busy, opened)
            opened |= {n for n in c["nodes"] if net.barrier[n]}
        net = C.of(S, calm, busy, opened)
        d = C.calm_distance(net, trips["orig"], trips["dest"])
        p[f"share_after_{t}"] = float((d <= C.DETOUR_CAP * trips["da"]).mean())
        C.log("with", c["label"], t, round(p[f"share_after_{t}"], 5))
    net = C.of(S, calm, busy, opened)
    d = C.calm_distance(net, trips["orig"], trips["dest"])
    return float((d <= C.DETOUR_CAP * trips["da"]).mean())


def unrated(S, trips, d0) -> dict:
    """What rests on crossings nobody has rated: the trips that would be calm were they calm."""
    net = C.of(S)
    nodes = C.unrated_barriers(net)
    d = C.calm_distance(C.of(S, force_open=nodes), trips["orig"], trips["dest"])
    cap = C.DETOUR_CAP * trips["da"]
    return {"points": len(nodes), "trips": int(((d <= cap) & (d0 > cap)).sum())}


def by_county(work, blocks, trips, d0):
    with (Path(work) / "counties.pkl").open("rb") as f:
        counties = pickle.load(f)
    cap = C.DETOUR_CAP * trips["da"]
    calm = {t: d0[t] <= cap for t in C.READINGS}
    home = blocks.county.values[trips["orig"]]
    names = {c["geoid"]: c["name"] for c in counties}

    def row(label, m, **more):
        shares = {f"share_{t}": float(calm[t][m].mean()) if m.any() else None for t in calm}
        return {"label": label, "trips": int(m.sum()), **shares, **more}

    rows = [row(names.get(g, g), home == g, county=g) for g in sorted(set(home))]
    rows.sort(key=lambda r: -r["trips"])
    o, d = trips["o_in"], trips["d_in"]
    split = [
        row("Both ends in the area", o & d),
        row("Home in the area, the other end outside", o & ~d),
        row("Home outside, the other end in the area", ~o & d),
    ]
    return counties, rows, split


def county_of(counties, lon, lat) -> str:
    pt = shapely.Point(lon, lat)
    for c in counties:
        if c["geom"].contains(pt):
            return c["geoid"]
    return min(counties, key=lambda c: c["geom"].distance(pt))["geoid"]


def main(work: str, map_dir: str) -> int:
    t0 = time.time()
    C.read_meta(work)
    out = Path(map_dir)
    S = {}
    for t in C.READINGS:
        with (out / f"net_{t}.pkl").open("rb") as f:
            S[t] = pickle.load(f)
    with (out / "scores.pkl").open("rb") as f:
        R = pickle.load(f)
    with (out / "trips.pkl").open("rb") as f:
        trips = pickle.load(f)
    da, d0 = trips["da"], {t: R[f"d0_{t}"] for t in C.READINGS}
    cap = C.DETOUR_CAP * da

    items = [c for c in R["items"] if not c["le25"] or c["alone_a"] >= C.MIN_ITEM]
    names = Names(S["a"])
    for c in items:
        names.stretch(c) if c["kind"] == "stretch" else names.crossing_item(c)
        c["needs_a_named"] = names.needs(c, c["needs_a"])
        c["marginal_a_named"] = names.needs(c, c["marginal_a"])
        c["needs_b_named"] = names.needs(c, c["needs_b"])
        c["clon"], c["clat"] = middle(c["geom"])
        for t in C.READINGS:
            idx, v = c[f"{t}_idx"], c[f"{t}_v"]
            c[f"g_{t}"] = idx[(v <= cap[idx]) & (d0[t][idx] > cap[idx])]
        if c["share_25"] > 0.5:
            c["le25"] = True
    C.log("fixes named", len(items), f"{time.time() - t0:.0f}s")

    places, best_a, best_b = rank([c for c in items if not c["le25"]])
    tiers(places, best_a, best_b, len(da))
    featured = [
        p for p in places[:TIERED] if p["rank_a"] <= FEATURED_RANK and p["rank_b"] <= FEATURED_RANK
    ]
    after = {t: share_after(S[t], featured, t, trips) for t in C.READINGS}
    line = group(
        [c for c in items if c["le25"] and c["alone_a"] >= LINE_MIN], lambda c: -c["alone_a"]
    )

    counties, county_rows, split = by_county(work, S["a"]["blocks"], trips, d0)
    for p in places:
        p["county"] = county_of(counties, p["lon"], p["lat"])
    for p in line:
        p["lon"], p["lat"] = middle(p["anchor"]["geom"])
        p["county"] = county_of(counties, p["lon"], p["lat"])

    # The files after this one name a fix by its row in `items`.
    row = {id(c): i for i, c in enumerate(items)}
    kept_apart = ("foot", "anchor", "members", "best")
    result = {
        "items": [
            {k: v for k, v in c.items() if k not in ("a_idx", "a_v", "b_idx", "b_v")} for c in items
        ],
        "places": [
            {k: v for k, v in p.items() if k not in kept_apart} | {"best_i": row[id(p["best"])]}
            for p in places
        ],
        "line": [
            {k: v for k, v in p.items() if k not in kept_apart}
            | {"best_i": row[id(p["anchor"])], "member_i": [row[id(m)] for m in p["members"]]}
            for p in line
        ],
        "featured": [p["id"] for p in featured],
        "trips": len(da),
        "median_mi": float(np.median(da) / C.MI),
        "calm": {t: int((d0[t] <= cap).sum()) for t in C.READINGS},
        "after": after,
        "unrated": {t: unrated(S[t], trips, d0[t]) for t in C.READINGS},
        "coverage": {t: S[t]["coverage"] for t in C.READINGS},
        "counties": county_rows,
        "county_names": {c["geoid"]: c["name"] for c in counties},
        "split": split,
    }
    with (out / "places.pkl").open("wb") as f:
        pickle.dump(result, f)
    C.log("calm", result["calm"], "after the featured", after, "unrated", result["unrated"])
    for r in [*county_rows, *split]:
        C.log(r)
    for p in places[:40]:
        c = p["best"]
        C.log(
            f"{p['id'] + 1} tier {p.get('tier')} combined {p['comb']:.3f} | a {c['alone_a']} rank "
            f"{p['rank_a']} | b {c['alone_b']} rank {p['rank_b']} | {c['label']} | {c['facility']}"
        )
    C.log(f"done, {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: places.py WORK MAP_DIR")
    sys.exit(main(*sys.argv[1:]))
