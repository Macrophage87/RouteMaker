"""Finish the draft from what is live now, drop any way that has changed, and write its undo.

    python3 complete.py DRAFT.json expected-current-levels.json live-rows.jsonl live-levels.jsonl OUT_DIR

live-rows.jsonl: the live approved stress rows of the draft's ways, one
{"osm_way_id", "source", "value", "reason", "evidence"} a line. live-levels.jsonl: the level the map
shows each of them, one {"osm_way_id", "level"} a line (a half step as .5), one a segment.

A way is kept only where its row (or the map, where it has none) still says the level the raters'
result was compared with, and nobody set it by hand or by the re-rate agent; the rest are listed and
left alone. A way with no row is loaded with nothing to retire. Writes OUT_DIR/final.json and
OUT_DIR/undo.json only. The undo retires the new rows and puts the old ones back.
"""

import collections
import json
import pathlib
import sys

draft, expected, live, shown, out = sys.argv[1:]
doc, want = json.load(open(draft)), json.load(open(expected))
rows, levels = collections.defaultdict(list), collections.defaultdict(set)
for line in open(live):
    row = json.loads(line)
    rows[str(row["osm_way_id"])].append(row)
for line in open(shown):
    row = json.loads(line)
    levels[str(row["osm_way_id"])].add(float(row["level"]))


def why_not(way):
    found = rows[way]
    if len(found) > 1:
        return f"{len(found)} live rows"
    if not found:
        return None if levels[way] == {want[way]} else "no row, and another map level"
    value = found[0]["value"]
    if found[0]["source"] != "file":
        return f"set by {found[0]['source']}"
    if value.get("at_least"):
        return "a floor row"
    if value["tier"] + (0.5 if value.get("half") else 0) != want[way]:
        return "row level changed"
    return None


left, groups, undo, no_row = collections.Counter(), [], {"retire": [], "rows": []}, 0
for group in doc["groups"]:
    keep = []
    for way in group["ways"]:
        why = why_not(str(way))
        if why:
            left[why] += 1
            print("left alone:", way, why)
            continue
        keep.append(way)
        named = {"kind": "stress", "osm_way_id": way}
        adjustment = group["value"]["adjustment_id"]
        undo["retire"].append(
            named | {"value": group["value"], "reason": f"Undo of the load of {adjustment}."}
        )
        if not rows[str(way)]:
            no_row += 1
            continue
        old = rows[str(way)][0]
        # The loader leaves a row's walkers out of the match and keeps them on the new row.
        bare = {k: v for k, v in old["value"].items() if k != "walkers"}
        doc["retire"].append(
            named
            | {
                "value": bare,
                "reason": f"Replaced by the facts-changed re-rate of 2026-12-24 ({adjustment}).",
            }
        )
        undo["rows"].append(
            named | {"value": old["value"], "reason": old["reason"], "evidence": old["evidence"]}
        )
    if keep:
        prints = {str(w): group["fingerprints"][str(w)] for w in keep}
        groups.append(group | {"ways": keep, "fingerprints": prints})
doc["groups"] = groups
head = {k: doc[k] for k in ("version", "decided", "decided_by")}
undo = head | {"status": "Undo of the 2026-12-24 facts-changed re-rate.", "annotations": ""} | undo
for name, content in (("final.json", doc), ("undo.json", undo)):
    pathlib.Path(out, name).write_text(json.dumps(content, indent=1) + "\n")
kept = sum(len(g["ways"]) for g in groups)
print(f"{kept} ways kept, {no_row} of them with no row to retire; left alone: {dict(left)}")
