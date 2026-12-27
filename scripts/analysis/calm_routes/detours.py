"""Step 8: the calm way around each featured place today.

    detours.py WORK MAP_DIR OUT_DIR

For each featured place's best fix, under each reading of LTS 2.5:

- the shortest all-calm way between its two sides today (a stretch: its two ends; a crossing: the
  calm streets on either side of the busy road), how long it is and how far off it runs;
- beside a stretch, the nearest calm street or path running along 60% of it, and what cuts it;
  for a crossing, the nearest calm crossing of the same road;
- for the trips the fix would gain, how many have some calm way today, and how much longer it is.

Writes MAP_DIR/detours.pkl, OUT_DIR/detours.csv and one picture a place in OUT_DIR/detours/.
"""

from __future__ import annotations

import collections
import math
import pickle
import re
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402
import shapely.ops  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from scipy.sparse.csgraph import dijkstra  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above

# How far a calm way around is searched, and the reach of each look around (our defaults).
AROUND_LIMIT_M, END_REACH_M, CROSSING_REACH_M = 12000, 150.0, 2500.0
FACILITY = {"protected": "protected lane", "path": "path", "lane": "painted lane"}
OWN_LANE = " (its own side lane)"


def compass(v) -> str:
    words = "east northeast north northwest west southwest south southeast".split()
    return words[int(((math.degrees(math.atan2(v[1], v[0])) % 360 + 22.5) % 360) // 45)]


def far_ends(P):
    d = np.hypot(P[:, None, 0] - P[None, :, 0], P[:, None, 1] - P[None, :, 1])
    i, j = np.unravel_index(d.argmax(), d.shape)
    return P[i], P[j], float(d[i, j])


class Around:
    """One reading's network, asked about the ways around a fix."""

    def __init__(self, S, trips):
        E = S["E"]
        self.S, self.E, self.nxy, self.net = S, E, S["nxy"], C.of(S)
        self.A, self.B, self.L = E.a.values, E.b.values, E.len.values
        self.pts, self.names, self.fac = E.pts.values, E.name.values, E.fac.values
        # The best all-calm way of every trip, however long.
        self.any_calm = C.calm_distance(self.net, trips["orig"], trips["dest"], np.inf)
        self.edge_of = {}
        for p, i in enumerate(self.net.calm_idx):
            k = tuple(sorted((int(self.net.ka[p]), int(self.net.kb[p]))))
            if k not in self.edge_of or self.L[i] < self.L[self.edge_of[k]]:
                self.edge_of[k] = i
        self.calm_at = collections.defaultdict(list)
        for i in self.net.calm_idx:
            self.calm_at[self.A[i]].append(i)
            self.calm_at[self.B[i]].append(i)
        self.at = C.line_m(self.nxy)
        self.mid = C.line_m(np.array([p[len(p) // 2] for p in self.pts]))

    def lines(self, edges):
        return [C.line_m(self.pts[i]) for i in edges]

    def out_of(self, i, n):
        """Piece i's points going away from its node n."""
        q = C.line_m(self.pts[i])
        return q if self.A[i] == n else q[::-1]

    def side(self, u, i, n) -> int:
        q = self.out_of(i, n)
        v = q[min(len(q) - 1, 3)] - q[0]
        return 1 if u[0] * v[1] - u[1] * v[0] > 0 else -1

    def route(self, start, goal):
        start = sorted(set(start))
        goal = sorted(set(goal) - set(start))
        if not start or not goal:
            return None
        dist, prev, _ = dijkstra(
            self.net.G,
            directed=False,
            indices=start,
            min_only=True,
            return_predecessors=True,
            limit=AROUND_LIMIT_M,
        )
        b = min(goal, key=lambda k: dist[k])
        if not np.isfinite(dist[b]):
            return None
        path = [int(b)]
        while prev[path[-1]] >= 0:
            path.append(int(prev[path[-1]]))
        path.reverse()
        pairs = zip(path[:-1], path[1:], strict=True)
        return float(dist[b]), [int(self.edge_of[tuple(sorted(k))]) for k in pairs]

    def main_street(self, edges, but=()):
        """The named street most of a way runs on, and its bike facility."""
        length = collections.Counter()
        fac = collections.defaultdict(collections.Counter)
        for i in edges:
            n = C.short(self.names[i])
            if n and n not in but and "Alley" not in n:
                length[n] += self.L[i]
                fac[n][self.fac[i]] += self.L[i]
        if not length:
            return None, None
        n = length.most_common(1)[0][0]
        return n, FACILITY.get(fac[n].most_common(1)[0][0], "no bike facility")

    def offset(self, edges, geom):
        """How far from the fix the middle half of a way runs, and on which side."""
        pts = np.vstack(self.lines(edges))
        cum = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
        s = np.linspace(0.25, 0.75, 21) * cum[-1]
        mid = np.c_[np.interp(s, cum, pts[:, 0]), np.interp(s, cum, pts[:, 1])]
        off = [geom.distance(shapely.Point(p)) for p in mid]
        near = shapely.ops.nearest_points(geom, shapely.Point(mid[len(mid) // 2]))[0]
        return float(np.median(off)), compass(mid[len(mid) // 2] - np.array(near.coords[0]))

    def way(self, start, goal, geom, but) -> dict:
        found = self.route(start, goal)
        if not found:
            return {}
        meters, edges = found
        off, side = self.offset(edges, geom)
        name, fac = self.main_street(edges, but)
        return {
            "route_edges": edges,
            "route_mi": meters / C.MI,
            "route_on": name,
            "route_facility": fac,
            "route_off_ft": off / C.FT,
            "route_side": side,
        }

    def cut_by(self, nodes, but) -> str:
        out = {}
        for n in nodes:
            if not self.net.barrier[n]:
                continue
            here = {C.short(self.names[e]) for e in self.net.busy_at.get(n, [])}
            here = sorted(x for x in here if x and x not in but)
            if not here and self.net.cb[n]:
                here = ["a hard junction of calm streets"]
            for x in here:
                out.setdefault(x, self.S["rating"].get(n))
        return "; ".join(
            f"{x} ({'not rated' if r is None else f'rated {r:g}'})" for x, r in out.items()
        )

    def parallel(self, F, geom, own) -> dict:
        nodes = sorted({self.A[i] for i in F} | {self.B[i] for i in F})
        a, b, length = far_ends(self.at[nodes])
        u = (b - a) / max(length, 1)
        close = np.hypot(*(self.mid - (a + u * length / 2)).T) < length / 2 + 900
        by = collections.defaultdict(list)
        for e in np.flatnonzero(self.E.calm.values & close):
            name = C.short(self.names[e])
            if not name or "Alley" in name:
                continue
            if name in own:
                if self.fac[e] not in ("protected", "path"):
                    continue
                name += OWN_LANE
            q = C.line_m(self.pts[e])
            v = q[-1] - q[0]
            if np.hypot(*v) < 5 or abs(np.dot(v / np.hypot(*v), u)) < 0.9:
                continue
            t = sorted([np.dot(q[0] - a, u), np.dot(q[-1] - a, u)])
            by[name].append((e, t, geom.distance(shapely.Point(self.mid[e]))))
        best = None
        for name, es in by.items():
            spans = sorted(
                (max(t[0], 0), min(t[1], length)) for _, t, _ in es if t[1] > 0 and t[0] < length
            )
            covered, end = 0.0, -np.inf
            for s, e in spans:
                covered += max(0.0, e - max(s, end))
                end = max(end, e)
            off = float(np.median([d for _, _, d in es]))
            beside = off > 15 or name.endswith(OWN_LANE)
            if covered >= 0.6 * length and beside and (best is None or off < best[0]):
                best = off, name, es
        if best is None:
            return {}
        off, name, es = best
        sel = [int(e) for e, t, _ in es if t[1] > -60 and t[0] < length + 60]
        nodes = sorted({self.A[e] for e in sel} | {self.B[e] for e in sel})
        return {
            "parallel_edges": sel,
            "parallel": name,
            "parallel_off_ft": off / C.FT,
            "parallel_cut_by": self.cut_by(nodes, {name.replace(OWN_LANE, "")}),
        }

    def calm_crossing(self, nodes, road, u) -> dict:
        """The nearest crossing of the same road that is calm, with calm streets on both sides."""
        here, best = self.at[nodes].mean(axis=0), None
        for n, es in self.net.busy_at.items():
            if self.net.barrier[n] or n in nodes or not any(self.names[e] == road for e in es):
                continue
            d = float(np.hypot(*(self.at[n] - here)))
            if d > CROSSING_REACH_M or (best and d >= best[0]):
                continue
            if len({self.side(u, i, n) for i in self.calm_at.get(n, [])}) == 2:
                best = d, int(n)
        if best is None:
            return {}
        d, n = best
        at = [C.short(self.names[i]) for i in self.calm_at[n] if self.names[i] != road]
        return {
            "calm_crossing_node": n,
            "calm_crossing_at": next((x for x in at if x), "an unnamed path"),
            "calm_crossing_ft": d / C.FT,
            "calm_crossing_side": compass(self.at[n] - here),
        }

    def stretch(self, c) -> dict:
        busy = self.E.busy.values
        F = [e for e in c["edges"] if busy[e]] or list(c["edges"])
        nodes = sorted({self.A[i] for i in F} | {self.B[i] for i in F})
        a, b, _ = far_ends(self.at[nodes])
        geom, own = shapely.MultiLineString(self.lines(F)), {C.short(c["name"])}
        near = []
        for end in (a, b):
            keys = []
            for n in np.flatnonzero(np.hypot(*(self.at - end).T) <= END_REACH_M).tolist():
                keys += [
                    k
                    for k in self.net.keys_at.get(n, [])
                    if self.net.isl_len[self.net.island[k]] >= C.ISLAND_MIN_M
                ]
            near.append(keys)
        return self.way(*near, geom, own) | self.parallel(F, geom, own)

    def crossing(self, c) -> dict:
        nodes = c["nodes"]
        busy = [e for n in nodes for e in self.net.busy_at.get(n, [])]
        roads = collections.Counter(self.names[e] for e in busy if self.names[e])
        road = roads.most_common(1)[0][0] if roads else None
        u = np.zeros(2)
        for e in [e for e in busy if self.names[e] == road] or busy:
            q = C.line_m(self.pts[e])
            v = (q[-1] - q[0]) / max(np.hypot(*(q[-1] - q[0])), 1e-9)
            u += v if np.dot(v, u) >= 0 else -v
        u /= max(np.hypot(*u), 1e-9)
        sides = {1: [], -1: []}
        for n in nodes:
            for i in self.calm_at.get(n, []):
                if self.A[i] in nodes and self.B[i] in nodes:
                    continue
                p = self.net.pos[i]
                end = self.net.ka[p] if self.A[i] == n else self.net.kb[p]
                sides[self.side(u, i, n)].append(end)
        geom = shapely.MultiPoint(self.at[nodes])
        return self.way(sides[1], sides[-1], geom, {C.short(road)}) | (
            self.calm_crossing(nodes, road, u) if road else {}
        )

    def look(self, c, t, trips) -> dict:
        out = self.stretch(c) if c["kind"] == "stretch" else self.crossing(c)
        gained = c[f"g_{t}"]
        now, best = self.any_calm[gained], trips["da"][gained]
        some = np.isfinite(now)
        out |= {
            "trips_gained": len(gained),
            "gained_with_no_calm_way_today": int((~some).sum()),
            "gained_with_one_within_1_5x": int((now <= C.KEEP * best).sum()),
        }
        if some.any():
            extra = now[some] - best[some]
            out["median_extra_mi_today"] = float(np.median(extra)) / C.MI
        return out


def lines_on(ax, lines, color, width, z, **more):
    ax.add_collection(LineCollection(lines, colors=color, linewidths=width, zorder=z, **more))


def picture(on: Around, c, a, b, path: Path) -> None:
    """The fix in red, the calm way around it today in green (blue where 2.5 counts as calm)."""
    E = on.E
    geoms = [c["geom"]]
    for o, keys in ((a, ("route_edges", "parallel_edges")), (b, ("route_edges",))):
        for k in keys:
            near = k != "parallel_edges" or o.get("parallel_off_ft", 1e9) < 2300
            if o.get(k) and near:
                geoms.append(shapely.MultiLineString(on.lines(o[k])))
    crossing = None if a.get("route_edges") else a.get("calm_crossing_node")
    if crossing is not None:
        geoms.append(shapely.Point(on.at[crossing]))
    x0, y0, x1, y1 = shapely.union_all(geoms).bounds
    cx, cy, half = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0, 700) / 2 * 1.25
    X0, X1, Y0, Y1 = cx - half, cx + half, cy - half, cy + half
    mx, my = on.mid.T
    inside = (mx > X0 - 300) & (mx < X1 + 300) & (my > Y0 - 300) & (my < Y1 + 300)
    calm, busy, line = E.calm.values, E.busy.values, E.l2.values == 5
    fig, ax = plt.subplots(figsize=(6.4, 7.0), dpi=130)
    for m, color, width in (
        (calm, "#c9e7cf", 1.0),
        (busy & ~line, "#8a8a8a", 1.8),
        (busy & line, "#c4b5d6", 1.6),
    ):
        lines_on(ax, on.lines(np.flatnonzero(inside & m)), color, width, 1 if m is calm else 2)
    handles = [Line2D([], [], color="#d7301f", lw=4, label="the busy stretch or crossing")]
    if a.get("route_edges"):
        lines_on(ax, on.lines(a["route_edges"]), "#1a9850", 4.2, 4, capstyle="round")
        handles.append(Line2D([], [], color="#1a9850", lw=4, label="best calm way around today"))
    if a.get("parallel_edges"):
        dash = (0, (3, 1.5))
        lines_on(ax, on.lines(a["parallel_edges"]), "#66bd63", 3.0, 3, linestyles=dash)
        label = "nearest calm street alongside (may be cut)"
        handles.append(Line2D([], [], color="#66bd63", lw=3, ls=dash, label=label))
    if crossing is not None:
        ax.scatter(*on.at[crossing], s=110, color="#1a9850", edgecolor="white", lw=1.5, zorder=6)
        label = "nearest calm crossing of the same road"
        dot = {"marker": "o", "color": "w", "markerfacecolor": "#1a9850", "markersize": 8}
        handles.append(Line2D([], [], label=label, **dot))
    if b.get("route_edges") and b["route_edges"] != a.get("route_edges"):
        dash = (0, (1.5, 1.2))
        lines_on(ax, on.lines(b["route_edges"]), "#2b6cb0", 2.2, 4.5, linestyles=dash)
        label = "best calm way if LTS 2.5 counts as calm"
        handles.append(Line2D([], [], color="#2b6cb0", lw=2.2, ls=dash, label=label))
    if c["kind"] == "stretch":
        for on_line, color in ((False, "#d7301f"), (True, "#f4a582")):
            some = [e for e in c["edges"] if (E.l2.values[e] <= 5) == on_line]
            lines_on(ax, on.lines(some), color, 4.5, 5, capstyle="round")
    else:
        xy = on.at[c["nodes"]]
        ax.scatter(xy[:, 0], xy[:, 1], s=110, color="#d7301f", edgecolor="white", lw=1.5, zorder=6)
    street_names(ax, on, np.flatnonzero(inside), (X0, X1, Y0, Y1))
    bar = (0.25 if half > 900 else 0.1) * C.MI
    ax.plot([X0 + 60, X0 + 60 + bar], [Y0 + 60, Y0 + 60], color="k", lw=2, zorder=8)
    text = f"{bar / C.MI:g} mi ({round(bar / C.FT, -2):,.0f} ft)"
    ax.text(X0 + 60 + bar / 2, Y0 + 90, text, ha="center", fontsize=7, zorder=8)
    ax.set_xlim(X0, X1)
    ax.set_ylim(Y0, Y1)
    ax.set_aspect(1)
    ax.set_xticks([])
    ax.set_yticks([])
    handles += [
        Line2D([], [], color="#8a8a8a", lw=2, label="busy (LTS 3 and up)"),
        Line2D([], [], color="#c4b5d6", lw=2, label="LTS 2.5 (on the line)"),
        Line2D([], [], color="#c9e7cf", lw=2, label="calm (LTS 2 or less)"),
    ]
    below = {"loc": "upper center", "bbox_to_anchor": (0.5, -0.01)}
    ax.legend(handles=handles, ncol=2, fontsize=6.5, frameon=False, **below)
    ax.set_title(c["label"], fontsize=9)
    plt.tight_layout()
    plt.savefig(path)
    plt.close(fig)


def street_names(ax, on: Around, near, box) -> None:
    X0, X1, Y0, Y1 = box
    length, pieces = collections.Counter(), collections.defaultdict(list)
    for i in near:
        n, (x, y) = on.names[i], on.mid[i]
        if not isinstance(n, str) or "Alley" in n or n.startswith("path"):
            continue
        if X0 < x < X1 and Y0 < y < Y1:
            length[C.short(n)] += on.L[i]
            pieces[C.short(n)].append(i)
    done = []
    for name, _ in length.most_common(14):
        for i in pieces[name]:
            x, y = on.mid[i]
            if not (X0 + 80 < x < X1 - 80 and Y0 + 40 < y < Y1 - 40):
                continue
            if any(abs(x - a) < 160 and abs(y - b) < 45 for a, b in done):
                continue
            if x < X0 + 0.5 * C.MI and y < Y0 + 0.18 * (Y1 - Y0):  # the scale bar's corner
                continue
            q = C.line_m(on.pts[i])
            turn = math.degrees(math.atan2(*(q[-1] - q[0])[::-1]))
            turn += -180 if turn > 90 else 180 if turn < -90 else 0
            box_ = {"boxstyle": "round,pad=0.1", "fc": "white", "ec": "none", "alpha": 0.7}
            style = {"fontsize": 6.5, "color": "#333", "rotation": turn, "bbox": box_, "zorder": 7}
            ax.text(x, y, name, ha="center", va="center", **style)
            done.append((x, y))
            break


def main(work: str, map_dir: str, out_dir: str) -> int:
    t0 = time.time()
    C.read_meta(work)
    data, out = Path(map_dir), Path(out_dir)
    (out / "detours").mkdir(parents=True, exist_ok=True)
    with (data / "places.pkl").open("rb") as f:
        P = pickle.load(f)
    with (data / "trips.pkl").open("rb") as f:
        trips = pickle.load(f)
    around = {}
    for t in C.READINGS:
        with (data / f"net_{t}.pkl").open("rb") as f:
            around[t] = Around(pickle.load(f), trips)
    results, rows = [], []
    for k, pid in enumerate(P["featured"]):
        c = P["items"][P["places"][pid]["best_i"]]
        found = {t: around[t].look(c, t, trips) for t in C.READINGS}
        slug = re.sub(r"[^a-z0-9]+", "-", c["label"].lower()).strip("-")[:60]
        name = f"detours/{k + 1:02d}-{slug}.png"
        picture(around["a"], c, found["a"], found["b"], out / name)
        results.append({"place": pid, **found})
        for t in C.READINGS:
            row = {"no": k + 1, "place": c["label"], "lts_2_5_is": "busy" if t == "a" else "calm"}
            for key, v in found[t].items():
                if key.endswith(("_edges", "_node")):
                    continue
                row[key] = round(v, 2) if isinstance(v, float) else v
            rows.append(row | {"picture": name})
    pd.DataFrame(rows).to_csv(out / "detours.csv", index=False)
    with (data / "detours.pkl").open("wb") as f:
        pickle.dump(results, f)
    C.log(f"{len(results)} places, {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: detours.py WORK MAP_DIR OUT_DIR")
    sys.exit(main(*sys.argv[1:]))
