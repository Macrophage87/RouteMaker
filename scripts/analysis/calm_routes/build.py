"""Step 4: the network under one reading of LTS 2.5, and the fixes to try on it.

    build.py WORK MAP_DIR a|b       a: 2.5 is a barrier (calm is 2 or less); b: 2.5 is calm

Left out of the network: sidewalks ridden only as a last resort, roads barred or closed to
bicycles, mountain-bike trails, and paths only proposed or being built (the map rates those as
if they were open, and hides them).

A sidewalk somebody rated (its rule is a stress adjustment naming a sidewalk) is ridden at its
level. Such a sidewalk, on a bridge above all, usually meets the streets only through more
sidewalk and crosswalks, so from each of its ends the shortest walkway run to every kept way
within 100 m (330 ft) is added at its level. A run that crosses a busy road meets it at a
junction like any other, so none crosses for free. Homes and jobs do not join on sidewalks.

A home or a job joins the nearest calm street in a calm network of 400 m or more, within 300 m
(1,000 ft).

Fixes to try, in the zone alone: every busy stretch of one name about 300 m and about 800 m long
(1,000 ft and half a mile), and every barrier with calm streets to join. The two carriageways of a
divided road, joined by a short calm piece, are one crossing.

Writes MAP_DIR/net_a.pkl or net_b.pkl.
"""

from __future__ import annotations

import collections
import heapq
import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above

CONNECT_M = 100.0
# A rated crossing is the network's node when it lies this near.
MATCH_M = 1.0
# The windows around each end of a busy street's pieces: about 300 m and 800 m of road.
WINDOWS_M = (150.0, 400.0)
RATED = "override: stress adjustment "


def micro(geom) -> list[tuple[int, int]]:
    """A line's points in millionths of a degree, the map's own precision, so that two ways
    meet where they share a point."""
    return [tuple(p) for p in np.round(np.asarray(geom.coords) * 1e6).astype(np.int64)]


def micro_m(a, b) -> float:
    return float(np.hypot((a[0] - b[0]) / 1e6 * C.KX, (a[1] - b[1]) / 1e6 * C.KY))


def connectors(roads, rated, walkways, kept):
    """The walkway pieces that join the rated sidewalks to the kept ways: one row each, a copy of
    the sidewalk it serves with its own line."""
    points = {i: micro(roads.geom.values[i]) for i in np.flatnonzero(kept)}
    kept_points = set()
    for i, c in points.items():
        if not rated[i]:
            kept_points.update(c)
    walk = collections.defaultdict(list)
    for i in np.flatnonzero(walkways):
        c = micro(roads.geom.values[i])
        for a, b in zip(c[:-1], c[1:], strict=True):
            d = micro_m(a, b)
            walk[a].append((b, d))
            walk[b].append((a, d))
    level, source, stats = {}, {}, collections.Counter()
    lts = roads.lts.values
    for i in np.flatnonzero(rated):
        for p in (points[i][0], points[i][-1]):
            stats["at a kept way"] += p in kept_points
            dist, prev, queue, hits = {p: 0.0}, {}, [(0.0, p)], []
            while queue:
                d, u = heapq.heappop(queue)
                if d > dist.get(u, 1e18):
                    continue
                if u != p and u in kept_points:
                    hits.append(u)
                for v, w in walk[u]:
                    nd = d + w
                    if nd <= CONNECT_M and nd < dist.get(v, 1e18):
                        dist[v], prev[v] = nd, u
                        heapq.heappush(queue, (nd, v))
            stats["joined by walkways"] += bool(hits)
            stats["not joined"] += not hits and p not in kept_points
            for u in hits:
                while u != p:
                    k = tuple(sorted((u, prev[u])))
                    if k not in level or lts[i] < level[k]:
                        level[k], source[k] = lts[i], i
                    u = prev[u]
    C.log("rated sidewalk ends:", dict(stats), "| walkway pieces added", len(level))
    if not level:
        return None
    rows = roads.iloc[[source[k] for k in level]].copy()
    rows["geom"] = [shapely.LineString(np.asarray(k) / 1e6) for k in level]
    rows["osm_way_id"] = -rows.osm_way_id
    rows["lts"] = list(level.values())
    rows["facility"], rows["sidepath_name"], rows["name"] = "none", None, None
    return rows


def network_roads(roads: pd.DataFrame, zone) -> pd.DataFrame:
    """The segments of the network, with `sw` on the rated sidewalks and their connectors."""
    rule = roads.rule.fillna("").astype(str)
    sidewalk = rule.str.contains("sidewalk", regex=False).to_numpy(dtype=bool)
    barred = (roads.map_class == "barred").to_numpy(dtype=bool)
    closed = roads.closed.to_numpy(dtype=bool)
    reasons = {
        "sidewalk": sidewalk,
        "barred": barred,
        "closed to bikes": closed,
        "mountain-bike only": roads.mtb_only.to_numpy(dtype=bool),
        "proposed": (roads.highway == "proposed").to_numpy(dtype=bool),
        "under construction": (roads.highway == "construction").to_numpy(dtype=bool),
    }
    drop, dropped = np.zeros(len(roads), bool), {}
    for why, m in reasons.items():
        dropped[why] = int((m & ~drop).sum())
        drop |= m
    rated = sidewalk & rule.str.startswith(RATED).to_numpy(dtype=bool) & ~barred & ~closed
    C.log("left out", json.dumps(dropped), "| rated sidewalk segments kept", int(rated.sum()))
    drop &= ~rated
    roads = roads.assign(sw=rated)
    if rated.any():
        added = connectors(roads, rated, sidewalk & ~barred & ~rated, ~drop)
        if added is not None:
            added["in_area"] = shapely.intersects(zone, added.geom.to_numpy())
            roads = pd.concat([roads, added], ignore_index=True)
            drop = np.r_[drop, np.zeros(len(added), bool)]
    roads = roads[~drop].reset_index(drop=True)
    roads["highway"] = np.where(roads.sw, "footway", roads.highway)
    return roads


def edges_of(roads: pd.DataFrame, calm_level: float):
    """The segments cut where they meet: one row a piece, and the nodes' lon/lat."""
    coords = [np.round(np.asarray(g.coords) * 1e6).astype(np.int64) for g in roads.geom]
    uses = collections.Counter()
    for c in coords:
        uses.update(set(map(tuple, c)))
    nid = {}
    out = collections.defaultdict(list)
    names = [
        n if isinstance(n, str) and n else (s if isinstance(s, str) else None)
        for n, s in zip(roads.name, roads.sidepath_name, strict=True)
    ]
    l2 = [int(round(v * 2)) for v in roads.lts]
    steps = roads.rule.fillna("").astype(str).str.contains("(steps)", regex=False)
    walk = (roads.walk_bike | steps | (roads.highway == "steps")).to_numpy(dtype=bool)
    same = {
        "l2": l2,
        "walk": walk,
        "name": names,
        "way": roads.osm_way_id.to_numpy(),
        "fac": roads.facility.to_numpy(),
        "in_area": roads.in_area.to_numpy(dtype=bool),
        "speed": roads.speed_mph.to_numpy(),
        "aadt": roads.aadt.to_numpy(),
        "hw": roads.highway.to_numpy(),
        "sw": roads.sw.to_numpy(dtype=bool),
    }
    for i, c in enumerate(coords):
        start = 0
        for j in range(1, len(c)):
            if j == len(c) - 1 or uses[tuple(c[j])] >= 2:
                pts = c[start : j + 1]
                x, y = C.proj(pts[:, 0] / 1e6, pts[:, 1] / 1e6)
                out["a"].append(nid.setdefault(tuple(pts[0]), len(nid)))
                out["b"].append(nid.setdefault(tuple(pts[-1]), len(nid)))
                out["len"].append(float(np.hypot(np.diff(x), np.diff(y)).sum()))
                out["pts"].append(pts / 1e6)
                out["row"].append(i)
                start = j
    E = pd.DataFrame(out)
    row = E.pop("row").to_numpy()
    for k, values in same.items():
        dtype = object if k == "name" else None
        E[k] = pd.Series([values[r] for r in row], dtype=dtype, index=E.index)
    E = E[E.a != E.b].reset_index(drop=True)
    nxy = np.array(list(nid), dtype=float).reshape(-1, 2) / 1e6
    calm = E.l2 <= round(calm_level * 2)
    E["calm"] = calm & ~E.walk
    E["busy"] = ~calm & (E.hw != "platform") & ~E.sw
    return E, nxy


def match_junctions(E, nxy, J):
    """Each node's rated crossing: its row, its level (None where no way straight across is
    rated), and the junction it belongs to."""
    row_of, rating, jid_of = {}, {}, {}
    if len(J):
        nodes = np.unique(np.r_[E.a.values, E.b.values])
        d, k = cKDTree(np.c_[C.proj(J.lon.values, J.lat.values)]).query(C.line_m(nxy[nodes]))
        level = J.cross_lts.values.astype(float)
        jid = np.unique(J.junction.values.astype(str), return_inverse=True)[1]
        for n, m, r in zip(nodes.tolist(), d, k, strict=True):
            if m <= MATCH_M:
                row_of[n], jid_of[n] = int(r), int(jid[r])
                rating[n] = float(level[r]) if np.isfinite(level[r]) else None
    return row_of, rating, jid_of


def join_blocks(blocks, E, net):
    """The blocks with a home or a job, each with where it joins the calm network (`snap_edge`,
    -1 where it cannot) and the whole network (`anode`), and how far off that is."""
    blocks = blocks.assign(W=blocks.jobs + blocks.homes)
    blocks = blocks[(blocks.homes > 0) | (blocks.jobs > 0)].reset_index(drop=True)
    at = np.c_[C.proj(blocks.lon.values, blocks.lat.values)]

    def nearest(idx):
        """The nearest point, one about every 20 m, on these pieces: the piece, which end of it
        is nearer (0 for a), the way to the point, and the way on to that end."""
        P, owner, sa = [], [], []
        for i in idx:
            xy = C.line_m(E.pts.values[i])
            cum = np.r_[0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]
            s = np.linspace(0, cum[-1], max(2, int(cum[-1] // 20) + 2))
            P.append(np.c_[np.interp(s, cum, xy[:, 0]), np.interp(s, cum, xy[:, 1])])
            owner += [i] * len(s)
            sa.append(np.c_[s, cum[-1] - s])
        d, j = cKDTree(np.vstack(P)).query(at)
        sa = np.vstack(sa)[j]
        end = (sa[:, 0] > sa[:, 1]).astype(int)
        return np.array(owner)[j], end, d, np.where(end == 0, sa[:, 0], sa[:, 1])

    sidewalk = E.sw.values
    big = net.calm_idx[net.isl_len[net.island[net.ka]] >= C.ISLAND_MIN_M]
    big = big[~sidewalk[big]]
    if len(big):
        edge, end, d, along = nearest(big)
        blocks["snap_edge"] = np.where(d <= C.SNAP_M, edge, -1)
        blocks["snap_end"], blocks["cacc"] = end, d + along
    else:
        blocks["snap_edge"], blocks["snap_end"], blocks["cacc"] = -1, 0, 0.0
    edge, end, d, along = nearest(np.flatnonzero(~sidewalk))
    blocks["anode"] = np.where(end == 0, E.a.values[edge], E.b.values[edge])
    blocks["aacc"] = d + along
    return blocks


def median_groups(E, net):
    """Barrier nodes joined by a short calm piece, a divided road's two sides: node to group."""
    up = {}

    def find(x):
        up.setdefault(x, x)
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x

    A, B, L = E.a.values, E.b.values, E.len.values
    for i in net.calm_idx:
        if L[i] <= C.MEDIAN_M and net.barrier[A[i]] and net.barrier[B[i]]:
            up[find(int(A[i]))] = find(int(B[i]))
    return {n: find(n) for n in list(up)}


def crossings(E, nxy, net, rating, group_of, in_zone):
    groups = collections.defaultdict(list)
    for n in np.flatnonzero(net.barrier).tolist():
        if len(net.keys_at.get(n, [])) >= 2:
            groups[group_of.get(n, n)].append(n)
    out = []
    for nodes in groups.values():
        if not all(in_zone[n] for n in nodes):
            continue
        busy = sorted({e for n in nodes for e in net.busy_at.get(n, [])})
        rated = [rating[n] for n in nodes if rating.get(n) is not None]
        out.append(
            {
                "kind": "crossing",
                "nodes": sorted(nodes),
                "edges": [],
                "rated_cross": max(rated) if rated else None,
                "lon": float(nxy[nodes, 0].mean()),
                "lat": float(nxy[nodes, 1].mean()),
                "level": max(E.l2.values[e] for e in busy) / 2
                if busy
                else (max(rated) if rated else None),
            }
        )
    return out


def stretches(E, nxy):
    out = []
    pts_of, len_of, l2_of = E.pts.values, E.len.values, E.l2.values
    for name, rows in E[E.busy & E.in_area & E.name.notna()].groupby("name"):
        idx = rows.index.values
        mid = np.array([pts_of[i][len(pts_of[i]) // 2] for i in idx])
        mx, my = C.proj(mid[:, 0], mid[:, 1])
        seeds = sorted(set(E.a[idx]) | set(E.b[idx]))
        seen = set()
        for R in WINDOWS_M:
            for x, y in C.line_m(nxy[seeds]):
                sel = tuple(sorted(idx[np.hypot(mx - x, my - y) <= R].tolist()))
                if not sel or sel in seen:
                    continue
                seen.add(sel)
                pts = np.vstack([pts_of[i] for i in sel])
                # The road's own length, a divided road's two sides counted once.
                lines = [shapely.LineString(C.line_m(pts_of[i])).buffer(20) for i in sel]
                fix_m = float(shapely.union_all(lines).area / 40.0 - 20 * math.pi / 2)
                out.append(
                    {
                        "kind": "stretch",
                        "name": name,
                        "edges": list(sel),
                        "R": R,
                        "lon": float(pts[:, 0].mean()),
                        "lat": float(pts[:, 1].mean()),
                        "level": max(l2_of[i] for i in sel) / 2,
                        "fix_m": fix_m,
                        "busy_m": float(len_of[list(sel)].sum()),
                    }
                )
    return out


def coverage(E, net, rating, row_of, in_zone):
    """What the barriers in the zone rest on, for the summary."""
    calm_nodes = set(E.a.values[net.calm_idx]) | set(E.b.values[net.calm_idx])
    met = [n for n in net.busy_at if n in calm_nodes and in_zone[n]]
    barriers = [n for n in met if net.barrier[n]]
    return {
        "busy_nodes_on_calm_streets": len(met),
        "barriers": len(barriers),
        "barriers_rated": sum(rating.get(n) is not None for n in barriers),
        "barriers_no_way_across_rated": sum(
            n in row_of and rating.get(n) is None for n in barriers
        ),
        "barriers_no_junction_row": sum(n not in row_of for n in barriers),
        "barriers_of_calm_streets_alone": int((net.cb & in_zone).sum()),
    }


def main(work: str, map_dir: str, reading: str) -> int:
    calm_level = C.READINGS[reading]
    C.read_meta(work)
    out = Path(map_dir)
    with (Path(work) / "area.pkl").open("rb") as f:
        zone = pickle.load(f)["zone"]
    roads = network_roads(pd.read_pickle(out / "roads.pkl"), zone)
    E, nxy = edges_of(roads, calm_level)
    J = pd.read_pickle(out / "junctions.pkl")
    row_of, rating, jid_of = match_junctions(E, nxy, J)
    busy = np.flatnonzero(E.busy.values)
    busy_nodes = set(E.a.values[busy].tolist()) | set(E.b.values[busy].tolist())
    S = {
        "E": E,
        "nxy": nxy,
        "rating": rating,
        "jid_of": jid_of,
        "busy_j": {jid_of[n] for n in busy_nodes if n in jid_of},
        "row_of": row_of,
        "control": J.control.fillna("none").to_numpy(dtype=object),
        "wait": J.cross_delay_s.to_numpy(dtype=float),
        "cross_max": calm_level,
    }
    net = C.of(S)
    in_zone = np.zeros(len(nxy), bool)
    in_zone[E.a.values[E.in_area.values]] = in_zone[E.b.values[E.in_area.values]] = True
    S["blocks"] = join_blocks(pd.read_pickle(out / "blocks.pkl"), E, net)
    S["med_group"] = median_groups(E, net)
    S["coverage"] = coverage(E, net, rating, row_of, in_zone)
    S["cands"] = crossings(E, nxy, net, rating, S["med_group"], in_zone) + stretches(E, nxy)
    with (out / f"net_{reading}.pkl").open("wb") as f:
        pickle.dump(S, f)
    km = E.groupby(["calm", "busy"]).len.sum() / 1e3
    C.log("pieces", len(E), "nodes", len(nxy), "km by calm, busy", km.round().to_dict())
    C.log("coverage", json.dumps(S["coverage"]))
    C.log(
        f"calm ends {net.nk}, calm networks of 400 m or more "
        f"{int((net.isl_len >= C.ISLAND_MIN_M).sum())}, largest {net.isl_len.max() / 1e3:.1f} km"
        if net.nk
        else "no calm streets"
    )
    joined = int((S["blocks"].snap_edge >= 0).sum())
    C.log("blocks", len(S["blocks"]), "with a calm street near", joined)
    C.log("fixes to try", dict(collections.Counter(c["kind"] for c in S["cands"])))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[3] not in C.READINGS:
        raise SystemExit("usage: build.py WORK MAP_DIR a|b")
    sys.exit(main(*sys.argv[1:]))
