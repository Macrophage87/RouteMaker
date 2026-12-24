#!/usr/bin/env python3
"""Put the newly built timetables and the ones already held together into one transit schedule.

The worker's refresh (core.transit_refresh) builds each agency's feed by itself with
scripts/build_transit_schedule.py, then runs this over the folder it built them in:

    <system>.json        the system's newly fetched feed, built
    seeds/<system>.json  its committed copy, built (src/core/transitdata/seeds)
    failed.json          {system: why its feed could not be fetched or built}
    before.json          the last refresh's outcomes
    held.json            the schedule held now
    held-older.json      the other copy, installed or stored, for an agency only it has

and writes `schedule.json.gz`, the new schedule, and `outcome.json`, where each system's
timetable came from and what was held but damaged. **A failed feed does not lose its agency**:
where it failed, is empty or has ended, its held timetable is carried over (`choose`), and what is
carried ends where its known days end (`rewindowed`): past that it is "not covered", never "no
service". A timetable posted before it starts goes in beside the one held, a second row of its
system.

The new schedule is read whole, as the api reads it (core.transit), before it is written: one the
api could not read is never stored, and the run fails. The alert (`core.transit.schedule_alert`)
reads only its dates. What is held is read so too, a timetable at a time: a damaged one is left
out, and said, and the others are kept.

A run of its own, so its memory goes back when it ends. Standard library only, and so is
core.transit.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

from build_transit_schedule import BANDS, DAYS, REPO, SCHEMA, load_systems

# A fetched feed that ends sooner than this, and sooner than what is held, is an old copy.
ENDS_SOON_DAYS = 14
# A fetched feed with under this share of the held trips may be a broken one: what is held stays,
# unless the feed is still so after this many days (the third refresh), when it is a real cut.
FEWER_SHARE = 0.5
FEWER_WAIT_DAYS = 6
# Judged only where at least this many of the two weeks' days are known.
FEWER_KNOWN_DAYS = 10


def split(doc: dict) -> list[dict]:
    """A schedule's rows by timetable: its system's row, its services and stops by their place in
    the whole schedule, and its patterns, which name them by it (`numbered`)."""
    pieces = [{"system": s, "services": {}, "stops": {}, "patterns": []} for s in doc["systems"]]
    for kind in ("services", "stops"):
        for i, row in enumerate(doc[kind]):
            pieces[row["system"]][kind][i] = row
    for pattern in doc["patterns"]:
        pieces[pattern["system"]]["patterns"].append(pattern)
    return pieces


def numbered(piece: dict) -> dict:
    """One of `split`'s timetables by itself: its services' calendars, and its stops and patterns,
    which name the others by their place in this piece."""
    service_at = {i: at for at, i in enumerate(piece["services"])}
    stop_at = {i: at for at, i in enumerate(piece["stops"])}
    for pattern in piece["patterns"]:
        pattern["stops"] = [stop_at[i] for i in pattern["stops"]]
        pattern["trips"] = {service_at[int(k)]: v for k, v in pattern["trips"].items()}
    services = [service["days"] for service in piece["services"].values()]
    return {**piece, "services": services, "stops": list(piece["stops"].values())}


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


def first_day(piece: dict, start: date) -> date:
    """When a timetable starts; `start` where it does not say (one built before this was kept)."""
    first = piece["system"].get("first_day")
    return date.fromisoformat(first) if first else start


def last_day(piece: dict, start: date) -> date:
    last = piece["system"].get("last_day")
    return date.fromisoformat(last) if last else start + timedelta(days=DAYS - 1)


def problem(piece: dict, start: date) -> str | None:
    """Why a timetable cannot be used, or None."""
    if not any("1" in bits[1:] for bits in piece["services"]) or not piece["patterns"]:
        return "its feed has no trips"
    end = last_day(piece, start)
    return None if end > start else f"its feed ended {end}"


def lined_up(rows: list[dict], start: date) -> list[dict]:
    """A system's timetables, in the order they start, from the one in force on `start`."""
    begun = [i for i, row in enumerate(rows) if first_day(row, start) <= start]
    return rows[begun[-1] :] if begun else rows


def trips(rows: list[dict], start: date, offset: int) -> int | None:
    """The trips of the timetable in force that many days after `start`; None where none is."""
    day = start + timedelta(days=offset)
    begun = [row for row in rows if first_day(row, start) <= day]
    if not begun or last_day(begun[-1], start) < day:
        return None
    runs = [bits[offset] == "1" for bits in begun[-1]["services"]]
    return sum(len(t) for p in begun[-1]["patterns"] for k, t in p["trips"].items() if runs[k])


def far_fewer(fetched: dict, held: list[dict], start: date) -> bool:
    """Whether a feed runs under `FEWER_SHARE` of the held trips on most days of its next two
    weeks. By the day, so a few holidays only one of them knows do not count; False where the held
    timetable reaches too few of the days to tell."""
    begin = max(1, (first_day(fetched, start) - start).days)
    days = [
        (was, now)
        for i in range(begin, min(begin + 14, DAYS))
        if (was := trips(held, start, i)) is not None
        and (now := trips([fetched], start, i)) is not None
    ]
    shares = [now / was for was, now in days if was]
    return len(days) >= FEWER_KNOWN_DAYS and bool(shares) and median(shares) < FEWER_SHARE


def choose(
    fetched: dict | None,
    seed: dict | None,
    held: list[dict],
    start: date,
    why: str = "",
    fewer: bool = False,
) -> tuple[str, list[dict], str]:
    """Which of a system's timetables to use: ("feed", "held", "seed" or "none", the timetables,
    why it is not the feed). More than one where the next is in before the one held has run out:
    core.transit.load reads the one in force. `fewer`: the feed has too few trips (`far_fewer`)."""
    if fetched is not None:
        why = problem(fetched, start) or ""
        if not why:
            begins, end = first_day(fetched, start), last_day(fetched, start)
            if held and problem(held[-1], start) is None:
                if end < last_day(held[-1], start) and (end - start).days <= ENDS_SOON_DAYS:
                    why = f"its feed ends {end}, sooner than the one held"
                elif fewer:
                    why = "its feed has under half the trips of the one held"
            if not why and begins <= start + timedelta(days=1):
                return "feed", [fetched], ""
            if not why:
                before = [h for h in held if first_day(h, start) < begins]
                rows = lined_up([*before, fetched], start)
                if len(rows) > 1 and last_day(rows[0], start) >= start:
                    return "held", rows, f"its next timetable starts {begins}"
                return "feed", rows, ""
    if seed is not None and problem(seed, start) is None:
        if not held or last_day(seed, start) > last_day(held[-1], start):
            return "seed", [seed], why
    return ("held" if held else "none"), lined_up(held, start), why


def joined(pieces: list[dict], start: date, built: datetime) -> dict:
    """The schedule of `pieces`, in their order (the reverse of `split`)."""
    doc: dict = {
        "schema": SCHEMA,
        "built": built.isoformat(timespec="milliseconds"),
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


def read(path: Path, start: date, damaged: list[str] | None = None) -> dict[str, list[dict]]:
    """Each system's timetables in a schedule file, on the window from `start`; {} for no file.
    With `damaged`, each is first read as the api reads it, and one that cannot be is left out,
    with a line there."""
    if not path.exists():
        return {}
    doc = json.loads(path.read_text())
    if doc.get("schema") != SCHEMA or doc.get("bands") != [list(b) for b in BANDS]:
        raise ValueError(f"{path.name} is not schema {SCHEMA}")
    was = date.fromisoformat(doc["start"])
    found: dict[str, list[dict]] = {}
    for rows in split(doc):
        try:
            piece = numbered(rows)
            if damaged is not None:
                # `joined` writes in the patterns it is given.
                alone = {**piece, "patterns": [dict(p) for p in piece["patterns"]]}
                whole = joined([alone], was, datetime.now().astimezone()) | {"days": doc["days"]}
                read_by_the_api(json.dumps(whole).encode())
            found.setdefault(piece["system"]["id"], []).append(rewindowed(piece, was, start))
        except MemoryError:
            raise
        except Exception as error:  # noqa: BLE001 - whatever is wrong with it, it is not used
            if damaged is None:
                raise
            system = rows["system"]
            sid = system.get("id") if isinstance(system, dict) else None
            damaged.append(f"{sid or 'an agency with no id'}: {type(error).__name__}: {error}")
    return found


def read_json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def merge(folder: Path, start: date, built: datetime) -> tuple[dict, dict, list[str]]:
    """The new schedule; each listed system's outcome: {"from", "why", "fetched" (its feed was,
    used or not), "ends", "fewer_since" (the first refresh of a feed `far_fewer`)}; and a line for
    each held timetable, or whole held schedule, that could not be read and was not used."""
    failed, before = read_json(folder / "failed.json"), read_json(folder / "before.json")
    held: dict[str, list[dict]] = {}
    unread: list[str] = []
    for name in ("held-older.json", "held.json"):
        damaged: list[str] = []
        try:
            held.update(read(folder / name, start, damaged))
        except MemoryError:
            raise
        except Exception as error:  # noqa: BLE001 - whatever is wrong with it, it is not used
            damaged = [f"every agency: {type(error).__name__}: {error}"]
        unread += [f"{name} could not be read for {line}"[:300] for line in damaged]
    pieces, outcome = [], {}
    for config in load_systems():
        sid = config["id"]
        (fetched,) = read(folder / f"{sid}.json", start).get(sid) or [None]
        (seed,) = read(folder / "seeds" / f"{sid}.json", start).get(sid) or [None]
        had = held.pop(sid, [])
        since = (before.get(sid) or {}).get("fewer_since")
        if fetched is not None and problem(fetched, start) is None:
            since = (since or start.isoformat()) if far_fewer(fetched, had, start) else None
        wait = since and (start - date.fromisoformat(since)).days < FEWER_WAIT_DAYS
        came, rows, why = choose(fetched, seed, had, start, failed.get(sid, ""), bool(wait))
        outcome[sid] = {"from": came, "why": why, "fetched": fetched is not None}
        if since:
            outcome[sid]["fewer_since"] = since
        if rows:
            ends = last_day(rows[0], start)
            if len(rows) > 1:
                ends = min(ends, first_day(rows[1], start) - timedelta(days=1))
            outcome[sid]["ends"] = ends.isoformat()
        pieces.extend(rows)
    return joined(pieces, start, built), outcome, unread


def read_by_the_api(body: bytes) -> None:
    """Raises where the api could not read this schedule."""
    sys.path.insert(0, str(REPO / "src"))
    from core import transit

    transit.parse_json(body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--built", type=datetime.fromisoformat, default=datetime.now().astimezone(),
        help="the new schedule's build time (default now)",
    )  # fmt: skip
    args = parser.parse_args(argv)
    doc, outcome, unread = merge(args.folder, args.date, args.built)
    for line in unread:
        print(line, file=sys.stderr)
    if not doc["patterns"]:
        print("no agency has a timetable: nothing written", file=sys.stderr)
        return 2
    built = doc["built"]
    body = json.dumps(doc, separators=(",", ":")).encode()
    del doc
    read_by_the_api(body)
    (args.folder / "schedule.json.gz").write_bytes(gzip.compress(body, 6))
    (args.folder / "outcome.json").write_text(
        json.dumps({"built": built, "feeds": outcome, "unread": unread})
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
