"""The hand list of ghost bikes, laid over OpenStreetMap's by scripts/build_places.py.

A ghost bike is a white bicycle left at the roadside in memory of a cyclist killed there. The owner,
2026-12-26: "See if you can extend the ghost bikes as well", "Put the person's name if known. Many
riders know the person", and, for its card, "news articles, etc, maybe a short summary".

`frontend/src/amenity-data/ghost-bikes-found.json` holds one entry per bike (frontend/src/
amenity-data/README.md gives its fields). An entry with "osm" adds the person's name, a short text
and links to a ghost bike OpenStreetMap has; any other is one OpenStreetMap misses, and needs a
source that says a ghost bike was put there: a cyclist's death is not one. An "unplaced" one is
not drawn, and none of the evidence reaches the app (`sources`, `placement`, `notes`).

`load` reads and checks the list; `searched` names the map areas it covers;
`merge` returns the app's points.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

import build_water_restrooms as water

FOUND = (
    Path(__file__).resolve().parents[1]
    / "frontend"
    / "src"
    / "amenity-data"
    / "ghost-bikes-found.json"
)
# "unplaced": no source says where it is, or that it was ever put there.
STATUSES = frozenset({"standing", "unverified", "removed", "unplaced"})
# Drawn as an outline (the owner, 2026-12-26: "Show them even if not standing, but maybe just an
# outline. A ghost ghost bike"), and the letter the app's file gives each in "g".
OUTLINE = {"unverified": "u", "removed": "r"}
MAX_ABOUT_WORDS = 35
MAX_LINKS = 3
# How near an OpenStreetMap ghost bike must be to be the listed one: with the same name, and with
# none. A listed point can be a corner or a block, not the bike's spot. Our defaults, unmeasured.
SAME_NAME_M = 500.0  # about 1,600 ft
NO_NAME_M = 50.0  # about 160 ft

_DATE = re.compile(r"\d{4}(-\d\d-\d\d)?")
_OSM = re.compile(r"[nwr]\d+")


def _check(e: dict) -> None:
    if e.get("status") not in STATUSES:
        raise ValueError(f"status must be one of {sorted(STATUSES)}")
    if "osm" in e:
        if not _OSM.fullmatch(e["osm"]):
            raise ValueError(f"osm must be an element's id, not {e['osm']!r}")
    elif e["status"] in ("standing", "unverified"):
        if not all(isinstance(e.get(k), int | float) for k in ("lat", "lon")):
            raise ValueError("needs lat and lon")
        if not e.get("placement"):
            raise ValueError("needs placement, how its point was found")
    if "osm" not in e and not e.get("sources"):
        raise ValueError("needs a source that says there is a ghost bike")
    for s in e.get("sources", []):
        if not (s.get("url", "").startswith("https://") and s.get("says") and s.get("read")):
            raise ValueError("a source needs an https url, says and read")
    if len(e.get("about", "").split()) > MAX_ABOUT_WORDS:
        raise ValueError(f"about is over {MAX_ABOUT_WORDS} words")
    links = e.get("links", [])
    if e.get("about") and not links:
        raise ValueError("about needs a link that says so")
    if len(links) > MAX_LINKS:
        raise ValueError(f"over {MAX_LINKS} links")
    for link in links:
        if not (
            link.get("url", "").startswith("https://")
            and link.get("title")
            and link.get("publisher")
        ):
            raise ValueError("a link needs an https url, a title and a publisher")
        if "date" in link and not _DATE.fullmatch(link["date"]):
            raise ValueError(f"a link's date is YYYY or YYYY-MM-DD, not {link['date']!r}")


def load(path: Path = FOUND) -> list[dict]:
    """The list's entries, checked; ValueError names the entry that is wrong."""
    entries = json.loads(path.read_text(encoding="utf-8"))["bikes"]
    seen: set[str] = set()
    for e in entries:
        eid = e.get("id", "")
        if not eid.startswith("ghost-") or eid in seen:
            raise ValueError(f"a ghost bike's id must be unique and start ghost-: {eid!r}")
        try:
            _check(e)
        except ValueError as wrong:
            raise ValueError(f"{eid}: {wrong}") from None
        for key in {eid, e.get("osm", eid)}:
            if key in seen:
                raise ValueError(f"{eid}: {key} is listed twice")
            seen.add(key)
    return entries


def searched(path: Path = FOUND) -> dict[str, str]:
    """The map areas whose ghost bikes have been searched for, and the day each last was."""
    return json.loads(path.read_text(encoding="utf-8"))["searched"]


def _details(e: dict) -> dict:
    """What the app shows of an entry, in its short keys."""
    d: dict = {}
    if e.get("name"):
        d["n"] = e["name"]
    if e.get("about"):
        d["a"] = e["about"]
    if e.get("links"):
        d["l"] = [
            {
                "u": link["url"],
                "t": link["title"],
                "p": link["publisher"],
                **({"d": link["date"]} if "date" in link else {}),
            }
            for link in e["links"]
        ]
    return d


def _words(name: str | None) -> list[str]:
    return [w for w in re.findall(r"\w+", (name or "").casefold()) if w not in ("jr", "sr")]


def _mapped_as(e: dict, points: Iterable[dict]) -> dict | None:
    """The OpenStreetMap ghost bike that is entry `e`, once a mapper has added it: the same surname
    ("Jake Cassell" is 'Jacob "Jake" Cassell'), or no name."""
    near = []
    for p in points:
        away = water._metres(e["lon"], e["lat"], p["x"], p["y"])
        mapped = _words(p.get("n"))
        if away <= (SAME_NAME_M if mapped else NO_NAME_M) and (
            not mapped or mapped[-1] in _words(e.get("name"))
        ):
            near.append((away, p))
    return min(near, key=lambda found: found[0])[1] if near else None


def merge(osm_points: Sequence[dict], found: Iterable[dict]) -> list[dict]:
    """OpenStreetMap's ghost bikes with the list's names, texts and links, then the ones it misses.

    `osm_points` are the app's points (id, x, y, maybe n); they are not changed. The list's name
    wins. One that is gone or may be (OUTLINE) says so in "g", and one whose place is approximate
    in "q", unless a mapper has added it since. An entry whose OpenStreetMap element is gone from
    the map adds nothing."""
    found = list(found)
    points = [dict(p) for p in osm_points]
    by_id = {p["id"]: p for p in points}
    listed = {e["osm"] for e in found if "osm" in e}
    added = []
    for e in found:
        outline = {"g": OUTLINE[e["status"]]} if e["status"] in OUTLINE else {}
        if "osm" in e:
            if e["osm"] in by_id:
                by_id[e["osm"]].update({**outline, **_details(e)})
        elif e["status"] != "unplaced" and "lat" in e:
            if twin := _mapped_as(e, (p for p in points if p["id"] not in listed)):
                twin.update(_details(e))
                listed.add(twin["id"])
            else:
                at = {"id": e["id"], "x": round(e["lon"], 5), "y": round(e["lat"], 5)}
                about_where = {"q": 1} if e.get("approximate") else {}
                added.append({**at, **about_where, **outline, **_details(e)})
    return points + sorted(added, key=lambda p: p["id"])
