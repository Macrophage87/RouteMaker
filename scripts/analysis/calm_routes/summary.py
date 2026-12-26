"""Step 10: SUMMARY.md, what the simulation found, to read first.

summary.py WORK OUT_DIR NEW_MAP_DIR [OLD_MAP_DIR] [--run NAME] [--wanted TRIPS] [--old-failed]
"""

from __future__ import annotations

import argparse
import collections
import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calm_routes import network as C  # noqa: E402 - needs the path above

SHOWN = 10
# Crossings nobody rated move the answer enough to say so first (our defaults): this many points
# of the share, or this share of the barriers.
UNRATED_POINTS, UNRATED_SHARE = 2.0, 0.5
WORDS = {"a": "2.5 counts as busy", "b": "2.5 counts as calm"}


def pct(share) -> str:
    return "–" if share is None else f"{100 * share:.1f}%"


def points(new, old) -> str:
    if new is None or old is None:
        return "–"
    change = round(100 * new, 1) - round(100 * old, 1)
    return "no change" if abs(change) < 0.05 else f"{change:+.1f} points"


def table(head, rows) -> list[str]:
    def line(cells):
        return "| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |"

    return [line(head), "|" + "---|" * len(head), *(line(r) for r in rows), ""]


def read(folder: Path) -> dict:
    out = {"load": json.loads((folder / "load.json").read_text(encoding="utf-8"))}
    for name in ("places", "trips"):
        with (folder / f"{name}.pkl").open("rb") as f:
            out[name] = pickle.load(f)
    with (folder / "scores.pkl").open("rb") as f:
        scores = pickle.load(f)
    cap = C.DETOUR_CAP * out["trips"]["da"]
    out["calm"] = {t: scores[f"d0_{t}"] <= cap for t in C.READINGS}
    return out


def same_trips(new, old):
    """The trips drawn on both maps, as rows of each: the same home and end block, the second
    of two such trips with the second."""

    def rows(side):
        seen, out = collections.Counter(), {}
        for i, pair in enumerate(zip(side["trips"]["orig"], side["trips"]["dest"], strict=True)):
            out[(*map(int, pair), seen[pair])] = i
            seen[pair] += 1
        return out

    a, b = rows(new), rows(old)
    both = sorted(a.keys() & b.keys())
    return np.array([a[k] for k in both], int), np.array([b[k] for k in both], int)


def unrated_line(P) -> tuple[str, bool]:
    """What rests on crossings nobody has rated, in one line, and whether it is a lot."""
    n, much = P["trips"], False
    parts = []
    for t in C.READINGS:
        now, more = P["calm"][t] / n, P["unrated"][t]["trips"]
        much |= 100 * more / n >= UNRATED_POINTS
        then = pct(now + more / n)
        change = f"still {then}" if then == pct(now) else f"{then}, not {pct(now)}"
        parts.append(f"{more:,} more trips would be calm if {WORDS[t]} ({change})")
    cov = P["coverage"]["a"]
    bare = cov["barriers"] - cov["barriers_rated"]
    much |= cov["barriers"] > 0 and bare / cov["barriers"] >= UNRATED_SHARE
    line = (
        f"**Crossings nobody has rated:** {bare:,} of the {cov['barriers']:,} points here where a "
        "busy road blocks a calm street have no rating for crossing it, and count as not calm. If "
        f"every one were easy to cross, {', and '.join(parts)}."
    )
    return line, much


def compare_lines(new, old) -> list[str]:
    P, Q = new["places"], old["places"]
    rows = []
    for t in C.READINGS:
        a, b = P["calm"][t] / P["trips"], Q["calm"][t] / Q["trips"]
        rows.append([WORDS[t], pct(b), pct(a), points(a, b)])
    out = ["## Old map against new", ""]
    out += table(["Trips with a calm route, if LTS…", "Old map", "New map", "Change"], rows)
    i, j = same_trips(new, old)
    for t in C.READINGS:
        a, b = new["calm"][t][i], old["calm"][t][j]
        out.append(
            f"- Of the {len(i):,} trips drawn on both maps, {int((a & ~b).sum()):,} gained a calm "
            f"route and {int((b & ~a).sum()):,} lost theirs, if {WORDS[t]}."
        )
    then = {Q["items"][Q["places"][k]["best_i"]]["road"] for k in Q["featured"]}
    now = {P["items"][P["places"][k]["best_i"]]["road"] for k in P["featured"]}
    if then - now:
        out.append(
            f"- On the old map's top list and not on this one: {', '.join(sorted(then - now))}."
        )
    if now - then:
        out.append(f"- New on the top list: {', '.join(sorted(now - then))}.")
    out.append("- Both maps were read with the same, current crossing ratings and street names.")
    return [*out, ""]


def write(meta, new, old, run: str, wanted: int, old_failed: bool) -> str:
    P, load = new["places"], new["load"]
    n = P["trips"]
    line, much = unrated_line(P)
    share = {t: P["calm"][t] / n for t in C.READINGS}
    places = [P["places"][k] for k in P["featured"]]
    out = [f"# Calm routes: {', '.join(meta['area_names'])}", ""]
    if run:
        out += [f"Map: {run}.", ""]
    out += [
        f"**{pct(share['a'])} of trips have a calm route the whole way if LTS 2.5 counts as busy, "
        f"and {pct(share['b'])} if it counts as calm.**",
        "",
        f"{n:,} made-up trips from homes to jobs and other homes, 0.25 to 3.5 miles, each with an "
        "end here. A route is calm when every street and crossing on it is, and it is at most a "
        "quarter longer than the shortest way. LTS is the map's traffic stress level, 1 (calmest) "
        "to 5. These are not counts of riders.",
        "",
    ]
    if much:
        out += [
            "**Read these as a low estimate:** many crossings here are not rated yet (below).",
            "",
        ]
    if old_failed:
        out += ["**The old map could not be run**, so there is no comparison. See logs/.", ""]
    if old:
        out += compare_lines(new, old)
    out += ["## Where trips break", ""]
    if places:
        rows = []
        for k, p in enumerate(places[:SHOWN]):
            c = p["best"] if "best" in p else P["items"][p["best_i"]]
            rows.append(
                [
                    k + 1,
                    c["label"],
                    P["county_names"].get(p["county"], p["county"]),
                    "not rated" if c["level"] is None else f"{c['level']:g}",
                    f"{c['alone_a']:,}",
                    f"{c['alone_b']:,}",
                ]
            )
        out += ["Trips that would get a calm route if only that place were made calm:", ""]
        out += table(["No.", "Place", "County", "LTS", "If 2.5 is busy", "If 2.5 is calm"], rows)
        more = f" The other {len(places) - SHOWN} are on map.png." if len(places) > SHOWN else ""
        out += [
            f"All {len(places)} together: {pct(P['after']['a'])} and {pct(P['after']['b'])} of "
            f"trips calm. Places close in the list may swap on another draw of trips.{more}",
            "",
        ]
    else:
        out += ["No place stands out under both readings of LTS 2.5; ranked.csv has the rest.", ""]
    out += ["## By where the trip starts", ""]
    was = {r["county"]: r for r in old["places"]["counties"]} if old else {}
    head = ["Home in", "Trips", "Calm if 2.5 is busy", "Calm if 2.5 is calm"]
    rows = []
    for r in P["counties"]:
        cells = [r["label"], f"{r['trips']:,}", pct(r["share_a"]), pct(r["share_b"])]
        if old:
            q = was.get(r["county"], {})
            cells += [pct(q.get("share_a")), pct(q.get("share_b"))]
        rows.append(cells)
    out += table(head + (["Old map, busy", "Old map, calm"] if old else []), rows)
    out += ["## What was not covered", "", f"- {line}"]
    if load["homes_far"]:
        far = load["homes_far"] / max(load["homes"], 1)
        out.append(
            f"- **Ground the map does not reach:** {load['homes_far']:,} of {load['homes']:,} "
            f"homes ({pct(far)}) in or near the area have no road of ours within 2,000 ft"
            + (
                f", {load['homes_far_in_area']:,} of them in the area."
                if load["homes_far_in_area"]
                else "."
            )
        )
    if n < wanted:
        out.append(f"- Only {n:,} of the {wanted:,} trips asked for could be drawn here.")
    out += [
        "- One-way streets and hills are ignored, and nobody checked these places on the ground.",
        "- A busy stretch may already have a calm way beside it: detours.csv and detours/ show it.",
        "",
        "## Files",
        "",
        "ranked.csv (every fix worth 40 trips or more), ranked.geojson (the top places), map.png, "
        "detours.csv and detours/ (the calm way around each place today), logs/."
        + (" The old map's own files are in old-map/." if old else "")
        + " All are deleted from the bucket after 14 days.",
        "",
        f"Census homes 2020, jobs {meta['lodes_year']}; places within {meta['buffer_mi']:g} mi "
        "count as ends. Map data © OpenStreetMap contributors (ODbL).",
    ]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="SUMMARY.md, what the simulation found.")
    ap.add_argument("work", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("old", type=Path, nargs="?")
    ap.add_argument("--run", default="")
    ap.add_argument("--wanted", type=int, default=100_000)
    ap.add_argument("--old-failed", action="store_true")
    args = ap.parse_args()
    meta = C.read_meta(args.work)
    old = read(args.old) if args.old else None
    text = write(meta, read(args.new), old, args.run, args.wanted, args.old_failed)
    (args.out / "SUMMARY.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
