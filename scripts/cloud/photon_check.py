"""Checks on a Photon index built on the cloud box, for scripts/cloud/import-result.sh.

Coordinates are always compared as numbers, never as text: the box and this host can write
the same edge as -78.60 and -78.6 (a real run's check broke on that, 2026-12-19).

    photon_check.py same-boxes "W,S,E,N ..." "W,S,E,N ..."  exit 0 when both name the same boxes
    photon_check.py centers "W,S,E,N ..."                    each box's middle, "lon lat" a line
    photon_check.py hit "W,S,E,N ..." < answer.json          Photon's first place, "lon lat name";
                                                             exit 1 when there is none, or it is
                                                             outside every box
    photon_check.py quote TEXT                               TEXT made safe for a URL's query

Boxes are separated by spaces or new lines.
"""

from __future__ import annotations

import json
import sys
import urllib.parse

Box = tuple[float, float, float, float]


def parse_boxes(text: str) -> list[Box]:
    boxes: list[Box] = []
    for word in text.split():
        parts = [float(p) for p in word.split(",")]
        if len(parts) != 4:
            raise ValueError(f"a box is west,south,east,north, not {word!r}")
        boxes.append((parts[0], parts[1], parts[2], parts[3]))
    return boxes


def same_boxes(a: str, b: str) -> bool:
    """The same set of boxes, each edge equal as a number (to a millionth of a degree)."""

    def key(text: str) -> list[tuple[float, ...]]:
        return sorted(tuple(round(v, 6) for v in box) for box in parse_boxes(text))

    return key(a) == key(b)


def inside_any(lon: float, lat: float, boxes: list[Box]) -> bool:
    return any(w <= lon <= e and s <= lat <= n for w, s, e, n in boxes)


def first_hit(answer: str, boxes: list[Box]) -> tuple[float, float, str] | None:
    """Photon's first place, when it is inside one of the boxes."""
    features = json.loads(answer).get("features") or []
    if not features:
        return None
    lon, lat = (float(v) for v in features[0]["geometry"]["coordinates"][:2])
    props = features[0].get("properties") or {}
    name = props.get("name") or props.get("street") or props.get("city") or ""
    if not inside_any(lon, lat, boxes):
        return None
    return lon, lat, str(name)


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "same-boxes":
        return 0 if same_boxes(argv[1], argv[2]) else 1
    if len(argv) == 2 and argv[0] == "centers":
        for w, s, e, n in parse_boxes(argv[1]):
            print(f"{(w + e) / 2:.5f} {(s + n) / 2:.5f}")
        return 0
    if len(argv) == 2 and argv[0] == "hit":
        try:
            hit = first_hit(sys.stdin.read(), parse_boxes(argv[1]))
        except (ValueError, KeyError, IndexError, TypeError):
            return 1
        if hit is None:
            return 1
        print(f"{hit[0]} {hit[1]} {hit[2]}")
        return 0
    if len(argv) == 2 and argv[0] == "quote":
        print(urllib.parse.quote(argv[1]))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
