#!/usr/bin/env python3
"""Put the newly built timetables and the ones already held together into one transit schedule.

The worker's refresh (core.transit_refresh) builds each agency's feed by itself with
scripts/build_transit_schedule.py, then runs this over the folder it built them in:

    <system>.json        the system's newly fetched feed, built
    seeds/<system>.json  its committed copy, built (src/core/transitdata/seeds)
    failed.json          {system: why its feed could not be fetched or built}
    listed.json          the systems to keep, by id (every one in systems.json without it)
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

One agency's timetables are in memory at a time: a held schedule is first cut into a file for each
of its timetables (`spread`), and the new one is written as each agency is chosen (`Schedule`). A
run of its own, so its memory goes back when it ends. Standard library only, and so is core.transit.
"""

from __future__ import annotations

import argparse
import gzip
import json
import marshal
import shutil
import sys
import tempfile
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median

from build_transit_schedule import BANDS, DAYS, REPO, SCHEMA, load_systems

sys.path.insert(0, str(REPO / "src"))
from core import transit  # noqa: E402 - from the path above

# A fetched feed that ends sooner than this, and sooner than what is held, is an old copy.
ENDS_SOON_DAYS = 14
# A fetched feed with under this share of the held trips may be a broken one: what is held stays,
# unless the feed is still so after this many days (the third refresh), when it is a real cut.
FEWER_SHARE = 0.5
FEWER_WAIT_DAYS = 6
# Judged only where at least this many of the two weeks' days are known.
FEWER_KNOWN_DAYS = 10


def spread(path: Path, folder: Path) -> tuple[dict, list[Path]]:
    """A schedule file cut into one a timetable, in `folder`: its rows, each with its place in the
    whole schedule. Answers what comes before the rows, and the files in its systems' order."""
    with path.open("rb") as file:
        doc = transit.one_at_a_time(file)
        if doc.get("schema") != SCHEMA or doc.get("bands") != [list(b) for b in BANDS]:
            raise ValueError(f"{path.name} is not schema {SCHEMA}")
        parts = [folder / f"{path.stem}-{i}" for i in range(len(doc["systems"]))]
        for part, system in zip(parts, doc["systems"], strict=True):
            part.write_bytes(marshal.dumps(system))
        # A timetable's rows are together, so one file is open at a time.
        at, out = None, None
        try:
            for kind in ("services", "stops", "patterns"):
                for i, row in enumerate(doc[kind]):
                    if row["system"] != at:
                        if out is not None:
                            out.close()
                        at = row["system"]
                        out = parts[at].open("ab")
                    out.write(marshal.dumps((kind, i, row)))
        finally:
            if out is not None:
                out.close()
    return {k: v for k, v in doc.items() if k not in ("services", "stops", "patterns")}, parts


def gathered(part: Path) -> dict:
    """One of `spread`'s timetables: its system's row, its services and stops by their place in
    the whole schedule, and its patterns, which name them by it (`numbered`)."""
    piece: dict = {"services": {}, "stops": {}, "patterns": []}
    size = part.stat().st_size
    with part.open("rb") as file:
        piece["system"] = marshal.load(file)
        while file.tell() < size:
            kind, i, row = marshal.load(file)
            if kind == "patterns":
                piece[kind].append(row)
            else:
                piece[kind][i] = row
    return piece


def numbered(piece: dict) -> dict:
    """One of `spread`'s timetables by itself: its services' calendars, and its stops and patterns,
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
    """The schedule of `pieces`, in their order (the reverse of `spread` and `numbered`)."""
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


def read(
    path: Path, start: date, scratch: Path, damaged: list[str] | None = None
) -> Iterator[tuple[str, dict]]:
    """Each timetable of a schedule file and its system's id, on the window from `start`, one at a
    time; none for no file. With `damaged`, each is first read as the api reads it, and one that
    cannot be is left out, with a line there. The file is plain JSON (core.transit_refresh._held
    unzips it), so damage in it is never an OSError."""
    if not path.exists():
        return
    doc, parts = spread(path, scratch)
    was = date.fromisoformat(doc["start"])
    for part, system in zip(parts, doc["systems"], strict=True):
        try:
            piece = numbered(gathered(part))
            part.unlink()
            if damaged is not None:
                # `joined` writes in the patterns it is given.
                alone = {**piece, "patterns": [dict(p) for p in piece["patterns"]]}
                whole = joined([alone], was, datetime.now().astimezone()) | {"days": doc["days"]}
                transit.parse(whole)
            found = piece["system"]["id"], rewindowed(piece, was, start)
        except (MemoryError, OSError):  # the run's own (a full disk, say), not the timetable's
            raise
        except Exception as error:  # noqa: BLE001 - whatever is wrong with it, it is not used
            if damaged is None:
                raise
            sid = system.get("id") if isinstance(system, dict) else None
            damaged.append(f"{sid or 'an agency with no id'}: {type(error).__name__}: {error}")
            continue
        yield found


def held_ready(folder: Path, start: date, scratch: Path) -> tuple[dict[str, list[Path]], list[str]]:
    """The timetables held, by system, each in a file of its own ready to use; and a line for each
    that could not be read. An agency's in the later copy (held.json) stand in for the older's."""
    held: dict[str, list[Path]] = {}
    unread: list[str] = []
    for name in ("held-older.json", "held.json"):
        damaged: list[str] = []
        found: dict[str, list[Path]] = {}
        try:
            for n, (sid, piece) in enumerate(read(folder / name, start, scratch, damaged)):
                ready = scratch / f"{name}-ready-{n}"
                ready.write_bytes(marshal.dumps(piece))
                found.setdefault(sid, []).append(ready)
        except (MemoryError, OSError):  # the run's own (a full disk, say), not the timetable's
            raise
        except Exception as error:  # noqa: BLE001 - whatever is wrong with it, it is not used
            found, damaged = {}, [f"every agency: {type(error).__name__}: {error}"]
        held |= found
        unread += [f"{name} could not be read for {line}"[:300] for line in damaged]
    return held, unread


class Schedule:
    """The new schedule, written as its timetables are added: the rows of each kind to a file of
    their own in `folder`, then all as `joined` would give them whole (`finish`)."""

    KINDS = ("systems", "services", "stops", "patterns")

    def __init__(self, folder: Path, start: date, built: datetime) -> None:
        self._start, self._built = start, built
        self._files = {k: (folder / f"new-{k}").open("w+b") for k in self.KINDS}
        self.counts = dict.fromkeys(self.KINDS, 0)

    def add(self, piece: dict) -> None:
        doc = joined([piece], self._start, self._built)
        before = dict(self.counts)
        for row in doc["services"] + doc["stops"]:
            row["system"] = before["systems"]
        for pattern in doc["patterns"]:
            pattern["system"] = before["systems"]
            pattern["stops"] = [i + before["stops"] for i in pattern["stops"]]
            pattern["trips"] = {
                str(int(k) + before["services"]): v for k, v in pattern["trips"].items()
            }
        for kind, file in self._files.items():
            for row in doc[kind]:
                file.write(b"," if self.counts[kind] else b"")
                file.write(_dumps(row))
                self.counts[kind] += 1

    def finish(self, path: Path) -> None:
        head = joined([], self._start, self._built)
        with gzip.open(path, "wb", 6) as out:
            for n, (key, value) in enumerate(head.items()):
                out.write((b"," if n else b"{") + _dumps(key) + b":")
                if key not in self._files:
                    out.write(_dumps(value))
                    continue
                out.write(b"[")
                self._files[key].seek(0)
                shutil.copyfileobj(self._files[key], out, 1024 * 1024)
                out.write(b"]")
            out.write(b"}")

    def close(self) -> None:
        for file in self._files.values():
            file.close()


def _dumps(value) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode()


def read_json(path: Path) -> dict | list:
    return json.loads(path.read_text()) if path.exists() else {}


def merge(folder: Path, start: date, new: Schedule, scratch: Path) -> tuple[dict, list[str]]:
    """Adds each agency's timetables to `new`. Answers each listed system's outcome: {"from",
    "why", "fetched" (its feed was, used or not), "ends", "fewer_since" (the first refresh of a
    feed `far_fewer`)}; and a line for each held timetable, or whole held schedule, that could not
    be read and was not used."""
    failed, before = read_json(folder / "failed.json"), read_json(folder / "before.json")
    held, unread = held_ready(folder, start, scratch)
    listed = read_json(folder / "listed.json") or [c["id"] for c in load_systems()]
    outcome = {}
    for sid in listed:
        fetched, seed = (
            dict(read(path, start, scratch)).get(sid)
            for path in (folder / f"{sid}.json", folder / "seeds" / f"{sid}.json")
        )
        had = [marshal.loads(ready.read_bytes()) for ready in held.pop(sid, ())]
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
        for row in rows:
            new.add(row)
    return outcome, unread


def read_by_the_api(schedule: Path, scratch: Path) -> None:
    """Raises where the api could not read this schedule."""
    with gzip.open(schedule) as file:
        transit.pack(transit.one_at_a_time(file), scratch / "read.pack")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    parser.add_argument(
        "--built", type=datetime.fromisoformat, default=datetime.now().astimezone(),
        help="the new schedule's build time (default now)",
    )  # fmt: skip
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(dir=args.folder) as made:
        scratch = Path(made)
        new = Schedule(scratch, args.date, args.built)
        try:
            outcome, unread = merge(args.folder, args.date, new, scratch)
            for line in unread:
                print(line, file=sys.stderr)
            if not new.counts["patterns"]:
                print("no agency has a timetable: nothing written", file=sys.stderr)
                return 2
            new.finish(scratch / "schedule.json.gz")
        finally:
            new.close()
        read_by_the_api(scratch / "schedule.json.gz", scratch)
        (scratch / "schedule.json.gz").replace(args.folder / "schedule.json.gz")
    built = joined([], args.date, args.built)["built"]
    (args.folder / "outcome.json").write_text(
        json.dumps({"built": built, "feeds": outcome, "unread": unread})
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
