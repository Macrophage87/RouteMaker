#!/usr/bin/env python3
"""Put the newly built timetables and the ones already held together into one transit schedule.

The worker's refresh (core.transit_refresh) builds each agency's feed by itself with
scripts/build_transit_schedule.py, then runs this over the folder it built them in:

    <system>.json        the system's newly fetched feed, built
    seeds/<system>.json  its committed copy, built (src/core/transitdata/seeds)
    failed.json          {system: why its feed could not be fetched or built}
    held.json            the schedule held now
    held-older.json      the other copy, installed or stored, for an agency only it has

and writes `schedule.json.gz`, the new schedule, and `outcome.json`, where each system's
timetable came from. **An agency already held is never lost**: where its feed failed, is empty
or has ended, its held timetable is carried over (`choose`), and what is carried ends where its
known days end (`rewindowed`): past that it is "not covered", never "no service".

A run of its own, so its memory goes back when it ends. Standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from build_transit_schedule import BANDS, DAYS, SCHEMA, load_systems

# A fetched feed that ends sooner than this, and sooner than what is held, is an old copy.
ENDS_SOON_DAYS = 14
# A fetched feed with no service for this long is the next timetable, posted early: what is held
# stays until it starts. Longer than a holiday weekend and the days between two refreshes.
STARTS_LATER_DAYS = 4


def split(doc: dict) -> dict[str, dict]:
    """A schedule's systems, each by itself: its row, its services' calendars, and its stops and
    patterns, which name the others by their place in this piece."""
    ids = [s["id"] for s in doc["systems"]]
    pieces = {
        s["id"]: {"system": s, "services": [], "stops": [], "patterns": []} for s in doc["systems"]
    }
    service_at, stop_at = [], []
    for service in doc["services"]:
        own = pieces[ids[service["system"]]]["services"]
        service_at.append(len(own))
        own.append(service["days"])
    for stop in doc["stops"]:
        own = pieces[ids[stop["system"]]]["stops"]
        stop_at.append(len(own))
        own.append(stop)
    for pattern in doc["patterns"]:
        pattern["stops"] = [stop_at[i] for i in pattern["stops"]]
        pattern["trips"] = {service_at[int(k)]: v for k, v in pattern["trips"].items()}
        pieces[ids[pattern["system"]]]["patterns"].append(pattern)
    return pieces


def rewindowed(piece: dict, was: date, start: date, days: int = DAYS) -> dict:
    """`piece`, whose calendars begin on `was`, on the window of `days` from `start`, without the
    services, patterns and stops that no longer run in it. Days its calendars do not reach are
    unknown, not closed: its `last_day` is then no later than the last one they do."""
    shift = (start - was).days
    system = dict(piece["system"])
    length = max((len(bits) for bits in piece["services"]), default=0)
    if length and length - shift < days:
        known = was + timedelta(days=length - 1)
        last = system.get("last_day")
        system["last_day"] = min(last, known.isoformat()) if last else known.isoformat()
    services, at = [], {}
    for i, bits in enumerate(piece["services"]):
        bits = ("0" * -shift + bits[max(shift, 0) :])[:days].ljust(days, "0")
        if "1" in bits:
            at[i] = len(services)
            services.append(bits)
    patterns = []
    for pattern in piece["patterns"]:
        trips = {at[k]: v for k, v in pattern["trips"].items() if k in at}
        if trips:
            patterns.append({**pattern, "trips": trips})
    used = sorted({i for p in patterns for i in p["stops"]})
    new = {old: i for i, old in enumerate(used)}
    for pattern in patterns:
        pattern["stops"] = [new[i] for i in pattern["stops"]]
    stops = [piece["stops"][i] for i in used]
    return {"system": system, "services": services, "stops": stops, "patterns": patterns}


def last_day(piece: dict, start: date) -> date:
    last = piece["system"].get("last_day")
    return date.fromisoformat(last) if last else start + timedelta(days=DAYS - 1)


def first_run(piece: dict) -> int | None:
    """The first day from today (the window's second) with any service; None for none."""
    return min((i for bits in piece["services"] if (i := bits.find("1", 1)) > 0), default=None)


def problem(piece: dict, start: date) -> str | None:
    """Why a newly built timetable cannot be used, or None."""
    if not piece["patterns"] or first_run(piece) is None:
        return "its feed has no trips"
    end = last_day(piece, start)
    return None if end > start else f"its feed ended {end}"


def choose(
    fetched: dict | None, seed: dict | None, held: dict | None, start: date, why: str = ""
) -> tuple[str, dict | None, str]:
    """Which of a system's timetables to use: ("feed", "held", "seed" or "none", the timetable,
    why it is not the feed)."""
    if fetched is not None:
        why = problem(fetched, start) or ""
        if not why:
            if held is not None and problem(held, start) is None:
                end, begins = last_day(fetched, start), first_run(fetched)
                if begins > STARTS_LATER_DAYS and first_run(held) < begins:
                    why = f"its next timetable starts {start + timedelta(days=begins)}"
                elif end < last_day(held, start) and (end - start).days <= ENDS_SOON_DAYS:
                    why = f"its feed ends {end}, sooner than the one held"
                if why:
                    return "held", held, why
            return "feed", fetched, ""
    if seed is not None and problem(seed, start) is None:
        if held is None or last_day(seed, start) > last_day(held, start):
            return "seed", seed, why
    return ("none" if held is None else "held"), held, why


def joined(pieces: list[dict], start: date) -> dict:
    """The schedule of `pieces`, in their order (the reverse of `split`)."""
    doc: dict = {
        "schema": SCHEMA,
        "built": datetime.now().astimezone().isoformat(timespec="milliseconds"),
        "bands": [list(b) for b in BANDS],
        "start": start.isoformat(),
        "days": DAYS,
        "systems": [],
        "services": [],
        "stops": [],
        "patterns": [],
    }
    for system, piece in enumerate(pieces):
        services, stops = len(doc["services"]), len(doc["stops"])
        doc["systems"].append(piece["system"])
        doc["services"].extend({"system": system, "days": bits} for bits in piece["services"])
        doc["stops"].extend({**s, "system": system} for s in piece["stops"])
        for p in piece["patterns"]:
            p["system"] = system
            p["stops"] = [i + stops for i in p["stops"]]
            p["trips"] = {str(k + services): v for k, v in p["trips"].items()}
            doc["patterns"].append(p)
    return doc


def read(path: Path, start: date) -> dict[str, dict]:
    """The systems of a schedule file, on the window from `start`; {} for no file."""
    if not path.exists():
        return {}
    doc = json.loads(path.read_text())
    if doc.get("schema") != SCHEMA or doc.get("bands") != [list(b) for b in BANDS]:
        raise ValueError(f"{path.name} is not schema {SCHEMA}")
    was = date.fromisoformat(doc["start"])
    return {sid: rewindowed(piece, was, start) for sid, piece in split(doc).items()}


def merge(folder: Path, start: date) -> tuple[dict, dict]:
    """The new schedule, and each listed system's outcome: {"from", "why", "fetched" (its
    feed was, used or not), "ends"}."""
    try:
        failed = json.loads((folder / "failed.json").read_text())
    except FileNotFoundError:
        failed = {}
    held: dict[str, dict] = {}
    for name in ("held-older.json", "held.json"):
        try:
            held.update(read(folder / name, start))
        except (ValueError, KeyError, TypeError, IndexError) as error:
            print(f"{name} could not be read: {error}", file=sys.stderr)
    pieces, outcome = [], {}
    for config in load_systems():
        sid = config["id"]
        fetched = read(folder / f"{sid}.json", start).get(sid)
        seed = read(folder / "seeds" / f"{sid}.json", start).get(sid)
        came, piece, why = choose(fetched, seed, held.pop(sid, None), start, failed.get(sid, ""))
        outcome[sid] = {"from": came, "why": why, "fetched": fetched is not None}
        if piece is not None:
            outcome[sid]["ends"] = last_day(piece, start).isoformat()
            pieces.append(piece)
    return joined(pieces, start), outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    doc, outcome = merge(args.folder, args.date)
    if not doc["patterns"]:
        print("no agency has a timetable: nothing written", file=sys.stderr)
        return 2
    body = json.dumps(doc, separators=(",", ":")).encode()
    (args.folder / "schedule.json.gz").write_bytes(gzip.compress(body, 6))
    (args.folder / "outcome.json").write_text(json.dumps({"built": doc["built"], "feeds": outcome}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
