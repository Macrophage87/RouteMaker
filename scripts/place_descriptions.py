#!/usr/bin/env python3
"""The hand list of short descriptions, laid over the places to see by scripts/build_places.py.

The owner, 2026-12-26, on the attractions' cards: "Links and a brief description".

`frontend/src/amenity-data/place-descriptions.json` holds one entry per place, by its OSM element:
the name it had when the text was written ("n"), the text ("d") and what the text was written from
("s", one of SOURCES), in our own words. A place that has since been renamed or taken off
OpenStreetMap loses its text: it may be another place now.

To add descriptions, or lay an edited list over the places file, without an extract or the network:

    python3 scripts/place_descriptions.py [part.json ...]

Each part is {osm element: {"d": text, "s": source}}. They join the list, an element's new text
replacing its old one, and places.json is written again. Anything wrong is listed, and nothing is
written.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path

AMENITY = Path(__file__).resolve().parents[1] / "frontend" / "src" / "amenity-data"
LIST = AMENITY / "place-descriptions.json"
SOURCES = frozenset({"wikipedia", "wikidata", "website", "osm"})
MAX_WORDS = 25
_OSM = re.compile(r"[nwr]\d+")
_MARKUP = re.compile(r"[<>\[\]{}*_`|]|https?:|www\.")


def problem(osm: str, entry: Mapping) -> str | None:
    """What is wrong with an entry, or None."""
    if not _OSM.fullmatch(osm):
        return "not an OSM element's id"
    if not (isinstance(entry.get("n"), str) and entry["n"].strip()):
        return "needs n, the place's name"
    if entry.get("s") not in SOURCES:
        return f"s must be one of {sorted(SOURCES)}"
    text = entry.get("d")
    if not (
        isinstance(text, str) and text.endswith((".", '."')) and text == " ".join(text.split())
    ):
        return "d must be one line of text that ends with a period"
    if len(text.split()) > MAX_WORDS:
        return f"d is over {MAX_WORDS} words"
    if _MARKUP.search(text) or any(unicodedata.category(c)[0] == "C" for c in text):
        return "d has markup, an address or a control character"
    return None


def _checked(entries: Mapping[str, Mapping]) -> dict[str, dict]:
    wrong = [f"{osm}: {why}" for osm, e in entries.items() if (why := problem(osm, e))]
    if wrong:
        raise ValueError("\n".join(wrong))
    return {osm: dict(e) for osm, e in entries.items()}


def load(path: Path = LIST) -> dict[str, dict]:
    """The list, checked; ValueError names every entry that is wrong."""
    return _checked(json.loads(path.read_text(encoding="utf-8"))["places"])


def lay(points: Iterable[dict], entries: Mapping[str, Mapping]) -> tuple[list[dict], int]:
    """The app's points, each with its text ("d") where the list has one for that element and name,
    and how many of the list's texts found no such place."""
    out = []
    used = 0
    for p in points:
        p = {k: v for k, v in p.items() if k != "d"}
        entry = entries.get(p["id"])
        if entry and entry["n"] == p["n"]:
            p["d"] = entry["d"]
            used += 1
        out.append(p)
    return out, len(entries) - used


def join(
    entries: Mapping[str, Mapping], parts: Iterable[Mapping], names: Mapping[str, str]
) -> dict[str, dict]:
    """The list with the parts' texts, each under the name its place has today."""
    joined = dict(entries)
    for part in parts:
        for osm, e in part.items():
            joined[osm] = {"n": names.get(osm), "d": e.get("d"), "s": e.get("s")}
    return _checked(joined)


def write(entries: Mapping[str, Mapping], path: Path = LIST) -> None:
    """Write the list, one place per line."""
    lines = [
        f"{json.dumps(osm)}:{json.dumps(entries[osm], ensure_ascii=False, separators=(',', ':'))}"
        for osm in sorted(entries, key=lambda o: (o[0], int(o[1:])))
    ]
    text = '{"places":{\n' + ",\n".join(lines) + ("\n" if lines else "") + "}}\n"
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    import build_places

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("parts", type=Path, nargs="*", help="files of new texts to join the list")
    parser.add_argument("--list", type=Path, default=LIST)
    parser.add_argument("--places", type=Path, default=build_places.OUT)
    args = parser.parse_args(argv)
    doc = json.loads(args.places.read_text(encoding="utf-8"))
    names = {p["id"]: p["n"] for p in doc["points"]}
    parts = [json.loads(p.read_text(encoding="utf-8")) for p in args.parts]
    try:
        entries = join(load(args.list), parts, names)
    except ValueError as wrong:
        print(f"{wrong}\nNothing written.", file=sys.stderr)
        return 1
    doc["points"], unused = lay(doc["points"], entries)
    write(entries, args.list)
    size = build_places.write_document(doc, args.places)
    print(f"{len(entries) - unused} places with a description; {unused} for no place of that name")
    print(f"{args.places}: {size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
