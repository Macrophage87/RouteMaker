"""Step 9: the results as files.

    report.py WORK MAP_DIR OUT_DIR

OUT_DIR/ranked.csv (every fix that gives 40 or more of the trips a calm way under either reading,
with its place and both scores), ranked.geojson (the featured places, those on the line, and the
calm ways around them today) and map.png (the featured places by number, colored by tier).
"""

from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shapely  # noqa: E402
import shapely.affinity  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above

TIER_COLORS = ["#67000d", "#a50f15", "#d7301f", "#ef6548", "#fc8d59", "#fdae6b", "#fdd49e"]
CREDIT = (
    "RouteMaker. Map data © OpenStreetMap contributors (ODbL). Homes and jobs: U.S. Census Bureau."
)


def to_lonlat(geom):
    return shapely.transform(geom, lambda xy: np.c_[C.lonlat(xy[:, 0], xy[:, 1])])


def needs(rows) -> str:
    return "; ".join(
        f"{x['road'] or 'unnamed'} ({'not rated' if x['rated'] is None else x['rated']}, "
        f"{x['control']})"
        for x in rows
    )


def table(P) -> pd.DataFrame:
    number = {pid: k + 1 for k, pid in enumerate(P["featured"])}
    line_of = {i: k + 1 for k, p in enumerate(P["line"]) for i in p["member_i"]}
    rows = []
    for i, c in enumerate(P["items"]):
        stretch = c["kind"] == "stretch"
        r = {
            "item": c["label"],
            "kind": c["kind"],
            "road": c["road"],
            "from_or_at": c["from"],
            "to": c["to"] if stretch else None,
            "lts": c["level"],
            "share_of_length_rated_2_5": round(c["share_25"], 2),
            "rated_cross": c["rated_cross"],
            "on_the_line_2_5": c["le25"],
            "trips_gained_2_5_busy": c["alone_a"],
            "trips_gained_2_5_calm": c["alone_b"],
            "combined_score": None if c["le25"] else round(c["comb"], 3),
            "with_needed_crossings_2_5_busy": c["package_a"],
            "needed_crossings_2_5_busy": needs(c["needs_a_named"]),
            "crossings_on_the_line": needs(c["marginal_a_named"]),
            "with_needed_crossings_2_5_calm": c["package_b"],
            "needed_crossings_2_5_calm": needs(c["needs_b_named"]),
            "facility": c["facility"],
            "speed_mph": c.get("speed"),
            "aadt": c.get("aadt"),
            "fix_mi": round(c["fix_mi"], 2),
            "lat": round(c["clat"], 5),
            "lon": round(c["clon"], 5),
        }
        if not c["le25"]:
            p = P["places"][c["place"]]
            best = p["best_i"] == i
            r |= {
                "place": c["place"] + 1,
                "place_best": best,
                "featured_no": number.get(c["place"]) if best else None,
                "place_tier": p.get("tier"),
                "place_rank_2_5_busy": p["rank_a"],
                "place_rank_2_5_calm": p["rank_b"],
                "county": P["county_names"].get(p["county"]),
            }
            if best and "lo" in p:
                r |= {
                    "combined_low": round(p["lo"], 3),
                    "combined_high": round(p["hi"], 3),
                    "gained_2_5_busy_low": int(p["a_lo"]),
                    "gained_2_5_busy_high": int(p["a_hi"]),
                    "gained_2_5_calm_low": int(p["b_lo"]),
                    "gained_2_5_calm_high": int(p["b_hi"]),
                }
        elif i in line_of:
            p = P["line"][line_of[i] - 1]
            r |= {
                "line_group": line_of[i],
                "place_best": p["best_i"] == i,
                "county": P["county_names"].get(p["county"]),
            }
        rows.append(r)
    df = pd.DataFrame(rows, index=range(len(rows)))
    if len(df):
        if "place" not in df:
            df["place"] = None
        order = df.assign(_o=pd.to_numeric(df["place"]).fillna(1e6)).sort_values(
            ["on_the_line_2_5", "_o", "trips_gained_2_5_busy"],
            ascending=[True, True, False],
            kind="stable",
        )
        df = order.drop(columns="_o")
    return df


def plain(v):
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def features(P, detours, df, E) -> list[dict]:
    out = []

    def add(geom, **props):
        props = {k: plain(v) for k, v in props.items()}
        geometry = json.loads(shapely.to_geojson(geom))
        out.append({"type": "Feature", "geometry": geometry, "properties": props})

    for layer, ids in (
        ("featured place", [P["places"][pid]["best_i"] for pid in P["featured"]]),
        ("on the line (LTS 2.5)", [p["best_i"] for p in P["line"]]),
    ):
        for i in ids:
            add(to_lonlat(P["items"][i]["geom"]), layer=layer, **df.loc[i].to_dict())
    number = {pid: k + 1 for k, pid in enumerate(P["featured"])}
    for d in detours:
        for t, words in (("a", "LTS 2.5 busy"), ("b", "LTS 2.5 calm")):
            for key, what in (
                ("route_edges", "best calm way around today"),
                ("parallel_edges", "nearest calm street alongside"),
            ):
                if d[t].get(key):
                    geom = shapely.MultiLineString([E.pts.values[e] for e in d[t][key]])
                    add(geom, layer=f"{what} ({words})", featured_no=number[d["place"]])
    return out


def rings(geom):
    for g in getattr(geom, "geoms", [geom]):
        if g.geom_type == "Polygon":
            yield g.exterior.xy


def label_point(geom, others):
    """Where a stretch's number points: near its middle, away from the other stretches."""
    if geom.geom_type != "MultiLineString":
        return geom.centroid.x, geom.centroid.y

    def flat(g):
        return shapely.affinity.scale(g, C.KX, C.KY, origin=(0, 0))

    merged, rest, best = shapely.line_merge(flat(geom)), [flat(o) for o in others], None
    for t in np.linspace(0.1, 0.9, 17):
        for part in getattr(merged, "geoms", [merged]):
            pt = part.interpolate(t, normalized=True)
            d = min([pt.distance(o) for o in rest] + [1e9]) - 20 * abs(t - 0.5)
            if best is None or d > best[0]:
                best = (d, pt)
    return best[1].x / C.KX, best[1].y / C.KY


def number_labels(ax, marks, size=11) -> None:
    """Each number beside its place on a short leader, clear of the places and one another."""
    ax.figure.canvas.draw()
    to_px, bounds = ax.transData, ax.get_window_extent()
    A = np.array([to_px.transform(m["at"]) for m in marks]).reshape(-1, 2)
    points = [to_px.transform(np.c_[ln.xy]) for m in marks for ln in m["lines"]]
    points = np.vstack([*points, A])
    W, H, placed = size * 2.2, size * 1.75, []
    crowd = [-np.sum(np.hypot(*(A - a).T) < 80) for a in A]
    for k in np.argsort(crowd, kind="stable"):
        a, best = A[k], None
        for reach in (34, 46, 60, 78, 100, 125):
            for turn in np.radians(range(0, 360, 15)):
                x, y = a[0] + reach * math.cos(turn), a[1] + reach * math.sin(turn)
                box = (x - W / 2, y - H / 2, x + W / 2, y + H / 2)
                if box[0] < bounds.x0 + 2 or box[2] > bounds.x1 - 2:
                    continue
                if box[1] < bounds.y0 + 2 or box[3] > bounds.y1 - 2:
                    continue
                if any(
                    box[2] + 3 >= q[0] and box[0] - 3 <= q[2] and box[3] + 3 >= q[1]
                    and box[1] - 3 <= q[3] for q in placed
                ):  # fmt: skip
                    continue
                clear = np.hypot(points[:, 0] - x, points[:, 1] - y).min()
                if clear < max(W, H) * 0.9:
                    continue
                worse = reach + max(0, 25 - clear)
                if best is None or worse < best[0]:
                    best = worse, x, y, box
            if best:
                break
        if best is None:
            x, y = a + 26
            best = 0, x, y, (x - W / 2, y - H / 2, x + W / 2, y + H / 2)
        _, x, y, box = best
        placed.append(box)
        m = marks[k]
        ax.annotate(
            m["text"],
            m["at"],
            xytext=to_px.inverted().transform((x, y)),
            fontsize=size,
            weight="bold",
            color=m["color"],
            ha="center",
            va="center",
            zorder=9,
            bbox={"boxstyle": "round,pad=0.18", "fc": "white", "ec": m["color"], "lw": 0.9},
            arrowprops={"arrowstyle": "-", "color": m["color"], "lw": 1.1},
        )


def draw_map(P, E, area, counties, meta, path: Path) -> None:
    x0, y0, x1, y1 = area.bounds
    px, py = 0.04 * (x1 - x0), 0.04 * (y1 - y0)
    west, east, south, north = x0 - px, x1 + px, y0 - py, y1 + py
    squeeze = math.cos(math.radians((y0 + y1) / 2))
    width = 12.0 * (east - west) * squeeze / (north - south)
    fig = plt.figure(figsize=(min(max(width, 13.0), 24.0), 14.2), dpi=120)
    ax = fig.add_axes([0.01, 0.1, 0.98, 0.8])
    for x, y in rings(area):
        ax.fill(x, y, color="#f6f6f2", zorder=0)
    here, line = E.in_area.values, E.l2.values == 5
    calm, busy = E.calm.values, E.busy.values
    for m, color, lw, z, alpha in (
        (calm & ~here, "#b9dfc0", 0.3, 1, 0.5),
        (busy & ~here, "#a8a8a8", 0.5, 1, 0.5),
        (calm & here, "#b9dfc0", 0.45, 2, 1),
        (busy & ~line & here, "#a8a8a8", 0.8, 3, 1),
        (busy & line & here, "#cfc3e0", 0.7, 3, 1),
    ):
        pieces = list(E.pts.values[m])
        ax.add_collection(
            LineCollection(pieces, colors=color, linewidths=lw, zorder=z, alpha=alpha)
        )
    for p in P["line"]:
        g = to_lonlat(P["items"][p["best_i"]]["geom"])
        for q in g.geoms:
            if q.geom_type == "Point":
                ax.scatter(
                    [q.x], [q.y], s=26, marker="D", color="#7b6aa8", edgecolor="white", zorder=5
                )
            else:
                ax.plot(*q.xy, color="#7b6aa8", lw=2.2, zorder=5, solid_capstyle="round")
    for c in counties:
        for x, y in rings(c["geom"]):
            strong = {"color": "#333", "lw": 1.1} if c["in_area"] else {"color": "#777", "lw": 0.7}
            ax.plot(x, y, ls=(0, (4, 3)), zorder=4, **strong)
        q = c["geom"].representative_point()
        if west + 0.05 < q.x < east - 0.05 and south < q.y < north:
            ax.text(q.x, q.y, c["name"], fontsize=9, color="#555", ha="center", zorder=4, alpha=0.8)
    shown = [P["places"][pid] for pid in P["featured"]]
    found = sorted({p["tier"] for p in shown})
    color_of = {t: TIER_COLORS[min(k, len(TIER_COLORS) - 1)] for k, t in enumerate(found)}
    geoms = [to_lonlat(P["items"][p["best_i"]]["geom"]) for p in shown]
    marks = []
    for k, (p, g) in enumerate(zip(shown, geoms, strict=True)):
        color = color_of[p["tier"]]
        lines = [q for q in g.geoms if q.geom_type == "LineString"]
        for q in g.geoms:
            if q.geom_type == "Point":
                ax.scatter([q.x], [q.y], s=60, color=color, edgecolor="white", lw=1, zorder=7)
            else:
                ax.plot(*q.xy, color=color, lw=3.1, zorder=6, solid_capstyle="round")
        at = label_point(g, geoms[:k] + geoms[k + 1 :])
        marks.append({"text": str(k + 1), "at": at, "color": color, "lines": lines})
    ax.set_aspect(1 / squeeze)
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)
    ax.set_xticks([])
    ax.set_yticks([])
    if marks:
        number_labels(ax, marks)

    def key(label, **style):
        return Line2D([], [], label=label, **style)

    handles = [
        key("Calm (LTS 2 or less)", color="#b9dfc0", lw=2),
        key("LTS 2.5, on the line", color="#cfc3e0", lw=2),
        key("Busy (LTS 3 and up)", color="#a8a8a8", lw=2),
        key("County line (2020)", color="#555", lw=1, ls=(0, (4, 3))),
        *(key(f"Featured, tier {t}", color=color_of[t], lw=4) for t in found),
        key("Best fix rated 2.5, not ranked", color="#7b6aa8", lw=3, marker="D", markersize=5),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, fontsize=10, frameon=False)
    fig.suptitle(
        f"{' + '.join(meta['area_names'])}: the busy stretches and crossings that break the most "
        "calm bike trips\n"
        f"Trips of 0.25 to 3.5 mi with an end here, homes and jobs within {meta['buffer_mi']:g} mi "
        "counted. Order within a tier means nothing.",
        fontsize=12,
    )
    fig.text(0.99, 0.092, CREDIT, fontsize=8, color="#555", ha="right")
    fig.savefig(path)
    plt.close(fig)


def main(work: str, map_dir: str, out_dir: str) -> int:
    meta = C.read_meta(work)
    data, out = Path(map_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    loaded = {}
    for name in ("places", "detours", "net_a"):
        with (data / f"{name}.pkl").open("rb") as f:
            loaded[name] = pickle.load(f)
    with (Path(work) / "area.pkl").open("rb") as f:
        area = pickle.load(f)["area"]
    with (Path(work) / "counties.pkl").open("rb") as f:
        counties = pickle.load(f)
    P, E = loaded["places"], loaded["net_a"]["E"]
    df = table(P)
    df.to_csv(out / "ranked.csv", index=False)
    layers = features(P, loaded["detours"], df, E)
    collection = {"type": "FeatureCollection", "attribution": CREDIT, "features": layers}
    (out / "ranked.geojson").write_text(json.dumps(collection), encoding="utf-8")
    draw_map(P, E, area, counties, meta, out / "map.png")
    C.log("ranked.csv rows", len(df), "ranked.geojson features", len(layers))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: report.py WORK MAP_DIR OUT_DIR")
    sys.exit(main(*sys.argv[1:]))
