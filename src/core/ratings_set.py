"""Numbered ratings sets: the road and junction ratings as files for a public GitHub release
(the owner, 2026-12-23: numbered GitHub data releases are to be the ratings' master copy).

`manage.py ratings_set` exports a set from a database, loads one into empty tables, and
compares two. docs/OPERATIONS.md, "Ratings sets", is the procedure. Nothing here publishes.

A public release cannot be taken back, so what goes out is what each table's `line` builds from
one row. A column or key that is not named here, or a table that looks like ratings, stops the
export. Each value is judged on itself alone, never on a private one beside it, so the same
public ratings give the same files whatever the private words say.

- **Why notes** go out where the map shows them, as written, agency figures included (the
  owner, 2026-11-05; `routemaker.open_data`). So do the reasons of junctions rated Avoid.
- **Reasons and evidence** of a road's row go out only where the row came from a file, the text
  is in `fixtures/overrides/` (already public), and it does not cite Arlington's or Maryland's
  data, which the owner's rule lets only a Why note do.
- **Traffic counts** stay out: neither facts column says whose a count is. "No count" is kept.
- Every text that goes out passes the screen (`text_problem`). It cannot spot a plain name, so
  the export also lists, in the private folder, the text a person has to read first.

The private folder holds what the public files lack: a set loaded with it gives every column
back, row ids and dates included, and the retirements the audit log keeps.

A table's file is JSON Lines, gzipped: one row a line, keys sorted, rows in key order, so its
SHA-256 is the same on any machine that holds the same ratings, and two sets can be compared
with one key's rows of each in memory.
"""

from __future__ import annotations

import functools
import gzip
import hashlib
import itertools
import json
import re
import shutil
import struct
from collections import Counter
from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from pipeline import forked, rated_facts, rematch
from pipeline.overrides import (
    ACCESS_KEYS,
    STRESS_TIER_MAX,
    file_rows,
    stress_value_problem,
    surface_value_problem,
)
from routemaker import agency_lts, open_data
from routemaker.open_data_files import LICENSE_TEXT
from routemaker.state_law import US_STATE_CODES

FORMAT = "routemaker-ratings/1"
MAX_FILE_BYTES = 2_000_000_000  # GitHub's limit for one release file is 2 GiB
FETCH = 2000


class Refused(Exception):
    """The export, load or comparison stopped; nothing was kept."""


# --- What may go out ----------------------------------------------------------------------------

WORDS_WHY = "Private words of whoever made the change."
FILE_WHY = "It is in no reviewed file of the public repository."
AGENCY_WHY = "It cites Arlington's or Maryland's data, which only a Why note may do."
NOTE_WHY = "The map does not show this to everyone."
COUNT_WHY = "The set does not record whose traffic count it is."
SCREEN_WHY = "It looks like it holds a contact, an address, a link or a rider's words."
PROPOSAL_WHY = "Not approved: a proposal, not a rating."

_STREET = (
    r"(?:Road|Rd|Boulevard|Blvd|Avenue|Ave|Street|St|Drive|Dr|Lane|Ln|Terrace|Ter|Place|Pl"
    r"|Court|Ct|Way|Circle|Cir|Parkway|Pkwy|Highway|Hwy|Pike)"
)
# A number after one of these is a route's, not a house's ("MD 140 Baltimore Boulevard").
_ROUTE = "".join(
    rf"(?<!\b{r} )" for r in (*sorted(US_STATE_CODES), *"US SR CR Route Rt I Exit Business".split())
)
# Text that never goes out, whoever wrote it.
_SCREEN = re.compile(
    r"(?i:[\w.+-]+@[\w-]+\.\w|(?<!\w)@\w|discord|\d{17}"
    r"|https?:|www\.|\b[a-z0-9-]+\.[a-z]{2,}/\w"
    r"|\b[\w-]+\.(?:com|org|net|gov|edu|mil|io|me|app|us|info|co|gg|ly|dev|xyz|blog|social"
    r"|site|link|tv|ca|uk)\b"
    r"|capital\W?bike\W?share|bikeshare|\bcabi\b"
    r"|\brider['\u2019]?s?['\u2019]? (?:own|suggest|report|request|comment|word|message|note"
    r"|account|name|said|says|ask|wrote|told)"
    r"|\bowner's rides?\b|\bsuggestions?\b|\b(?:suggest|report|request)ed by\b"
    r"|\basked for (?:this|it)\b)"
    r"|(?<![\w.,:/-])\d{1,5} (?!to |between |mph )[a-z]+ (?:st|rd|ave|blvd|ln|dr)\b"
    r"|(?<!\w)(?:\+?1[-. ]?)?\(?[2-9]\d\d\)?[-. ]{0,2}[2-9]\d\d[-. ]?\d{4}(?!\d)"
    rf"|{_ROUTE}(?<![\w.,:/-])\d{{1,5}}(?: [NSEW]{{1,2}}\.?)?"
    rf" (?:(?:[A-Z]|\d+(?:st|nd|rd|th)\b)[\w'.-]* ){{1,3}}{_STREET}\b"
)
_MARYLAND = r"MDOT|mdot-sha|\bSHA\b|\b[Ss]tate count|\bMaryland's (?:count|traffic|rating)"


def _agency_data() -> re.Pattern:
    """Text that cites data only a Why note may cite: Maryland's, and that of an agency still
    waiting for permission (the agency, not a road named for the place)."""
    words = [_MARYLAND]
    for agency, name in agency_lts.PENDING_AGENCIES.items():
        if not agency_lts.public_use_confirmed(agency):
            words.append(rf"(?i:\b{re.escape(name)}\b)(?! {_STREET}\b)")
            if agency == open_data.ARLINGTON:
                words.append(r"(?i:comfort index|\bbci\b|(?:most|less) comfortable)")
    return re.compile("|".join(words))


_AGENCY = _agency_data()


@functools.lru_cache(maxsize=4096)
def text_problem(text: str) -> str | None:
    """Why this text may not go out, or None."""
    return SCREEN_WHY if _SCREEN.search(text) else None


def _digest(text: str) -> bytes:
    return hashlib.blake2b(text.encode(), digest_size=16).digest()


@functools.lru_cache(maxsize=1)
def published_texts() -> frozenset[bytes]:
    """The digests of every reason, evidence and Why note in `fixtures/overrides/`."""

    def read() -> frozenset[bytes]:
        found = set()
        for path in sorted(rematch.OVERRIDES_DIR.glob("*.json")):
            document = json.loads(path.read_text())
            for row in file_rows({**document, "groups": None}) + (document.get("groups") or []):
                texts = (row.get("reason"), row.get("evidence"), row["value"].get("public_note"))
                found.update(_digest(text) for text in texts if text)
        return frozenset(found)

    if not any(rematch.OVERRIDES_DIR.glob("*.json")):
        raise Refused(
            f"{rematch.OVERRIDES_DIR} holds no override files, so what is already public cannot "
            "be told: run this in the rebuild container"
        )
    return forked.run_apart(read)


class Held(dict):
    """One row's withheld fields, each with why; `published` as `published_texts`."""

    def __init__(self, published: Container[bytes]) -> None:
        super().__init__()
        self.published = published


# --- One row, as the public file carries it -----------------------------------------------------

_WORD = re.compile(r"[a-z0-9_:;/.-]{0,40}")
_ID = re.compile(r"[A-Za-z0-9_:.-]{1,80}")
_CONTROL = re.compile(r"[a-z0-9_:;,/()| -]{0,24}", re.IGNORECASE)
_AUTHORITY = re.compile(r"[A-Za-z0-9_ .&-]{1,40}")
_DAY = re.compile(r"(\d{4}-\d{2}-\d{2})?")

# What `load` writes where the set has no text; never read as a text of its own.
NO_REASON, NO_NAME, NO_AVOID_REASON = (
    "Withheld from the public ratings set",
    "Unnamed junction",
    "Rated Avoid",
)


def _fits(pattern: re.Pattern, value: object, what: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise Refused(f"{what} is not a value this export knows")
    return value


def _one_of(value: object, allowed, what: str):
    if value not in allowed:
        raise Refused(f"{what} is {value!r}, not one of {sorted(allowed, key=str)}")
    return value


def _screened(text: str | None, what: str, held: Held) -> str | None:
    if not text or text in (NO_REASON, NO_NAME, NO_AVOID_REASON):
        return None
    why = text_problem(text)
    if why:
        held[what] = why
        return None
    return text


def _from_file(row: dict) -> bool:
    adjustment = row["value"].get("adjustment_id") if isinstance(row["value"], dict) else None
    community = agency_lts.adjustment_source(adjustment) == agency_lts.COMMUNITY
    return row["source"] == "file" and not community


def _words(row: dict, what: str, held: Held) -> str | None:
    """A road row's reason or evidence, where it may go out."""
    text = row[what]
    if not text or text == NO_REASON:
        return None
    if not _from_file(row):
        held[what] = WORDS_WHY
    elif _digest(text) not in held.published:
        held[what] = FILE_WHY
    elif _AGENCY.search(text):
        held[what] = AGENCY_WHY
    else:
        return _screened(text, what, held)
    return None


def _stress_value(value: object, held: Held) -> dict:
    if isinstance(value, dict) and "adjustment_id" not in value:
        # Typed into the admin before a row had its adjustment: the build reads its tier and
        # `at_least`, and nothing else of it (`pipeline.overrides.stress_adjustment`).
        tier = value.get("tier")
        if type(tier) is not int or not 1 <= tier <= STRESS_TIER_MAX:
            raise Refused("a stress value has no tier from 1 to 5")
        out = {"tier": tier, **({"at_least": True} if value.get("at_least") is True else {})}
        if out != value:
            held["value"] = NOTE_WHY
        return out
    note = value.get("public_note") if isinstance(value, dict) else None
    out = {k: v for k, v in value.items() if k != "public_note"} if note else value
    if problem := stress_value_problem(out):
        raise Refused(problem)
    out = dict(out)
    shown = out["visibility"] == "public" and out["annotation_status"] == "approved"
    if note and not (shown and open_data.public_note(note, out["display"])):
        held["value.public_note"] = NOTE_WHY
    elif note and _screened(note, "value.public_note", held):
        out["public_note"] = note
    if not shown and out["category"] != "other":
        held["value.category"] = NOTE_WHY
        out["category"] = "other"
    out["adjustment_id"] = (
        _screened(out["adjustment_id"], "value.adjustment_id", held) or "withheld"
    )
    return out


def _rating_value(kind: str, value: object, held: Held) -> dict:
    if kind == "stress":
        return _stress_value(value, held)
    if kind == "surface":
        if problem := surface_value_problem(value):
            raise Refused(problem)
    elif kind == "access":
        if not isinstance(value, dict) or not value or set(value) - ACCESS_KEYS:
            raise Refused(f"an access value has only {sorted(ACCESS_KEYS)}")
        for key, tag in value.items():
            _fits(_WORD, tag, f"access tag {key}")
    elif kind == "jurisdiction":
        if not isinstance(value, dict) or set(value) != {"authorities"}:
            raise Refused("a jurisdiction value has only authorities")
        for one in value["authorities"]:
            _fits(_AUTHORITY, one, "an authority")
    else:
        raise Refused(f"there is no kind {kind!r}")
    return value


def _road(row: dict, held: Held) -> dict:
    facts, line = row["facts"], row["fingerprint"]
    if facts is not None:
        if problem := rated_facts.facts_problem(facts):
            raise Refused(problem)
        for key in ("highway", "speed_source"):
            if facts.get(key) is not None:
                _fits(_WORD, facts[key], f"facts.{key}")
        # Left out where there is a count; null, as rated, where there was none.
        if facts.get("count") is not None or facts.get("count_band") is not None:
            held["facts.count"] = COUNT_WHY
            facts = {k: v for k, v in facts.items() if k not in ("count", "count_band")}
    if line is not None:
        if problem := rematch.fingerprint_problem(line):
            raise Refused(problem)
        if line["highway"] is not None:
            _fits(_WORD, line["highway"], "fingerprint.highway")
        line = {**line, "name": _screened(line["name"], "fingerprint.name", held)}
    return {
        "kind": row["kind"],
        "osm_way_id": row["osm_way_id"],
        "value": _rating_value(row["kind"], row["value"], held),
        "reason": _words(row, "reason", held),
        "evidence": _words(row, "evidence", held),
        "source": _one_of(row["source"], {"file", "admin", "panel", "review", "agent"}, "source"),
        "superseded": row["superseded_by_id"] is not None,
        "facts": facts,
        "fingerprint": line,
    }


MOVES = tuple(f"{m}_{n}" for m in ("cross", "left", "along") for n in ("stress", "delay_s"))


def _junction(row: dict, held: Held) -> dict:
    out = {k: row[k] for k in ("node", "lon", "lat", *MOVES)}
    out["junction"] = _fits(_ID, row["junction"], "the junction id")
    out["control"] = _fits(_CONTROL, row["control"], "control")
    return out


def _junction_facts(row: dict, held: Held) -> dict:
    facts = row["facts"]
    if not isinstance(facts, dict) or set(facts) - {"control", "legs"}:
        raise Refused("junction facts have only control and legs")
    legs = []
    for leg in facts.get("legs") or []:
        if not isinstance(leg, list) or len(leg) != 6:
            raise Refused("a junction's leg has six facts")
        *numbers, facility = leg
        count = numbers.pop()
        if any(n is not None and type(n) not in (int, float) for n in numbers):
            raise Refused("a junction's leg holds something that is not a number")
        _one_of(facility, {None, *rated_facts.FACILITIES}, "a leg's facility")
        if count not in (None, rated_facts.UNSTATED):
            held["facts.legs.count"] = COUNT_WHY
            count = rated_facts.UNSTATED
        legs.append([*numbers, count, facility])
    return {
        "junction": _fits(_ID, row["junction"], "the junction id"),
        "facts": {
            "control": _fits(_CONTROL, facts.get("control") or "", "control"),
            "legs": legs,
        },
        "rated": _fits(_DAY, row["rated"], "rated"),
    }


def _all_way(row: dict, held: Held) -> dict:
    return {
        "junction": _fits(_ID, row["junction"], "the junction id"),
        "all_way": row["all_way"],
    }


def _place(row: dict, held: Held) -> dict:
    return {"name": _screened(row["name"], "name", held), "lon": row["lon"], "lat": row["lat"]}


def _junction_level(row: dict, held: Held) -> dict:
    return {**_place(row, held), "level": row["level"]}


def _avoid(row: dict, held: Held) -> dict:
    return {
        **_place(row, held),
        "reason": _screened(row["reason"], "reason", held),
        "source": _one_of(row["source"], {"admin", "community"}, "source"),
    }


def _beacon(row: dict, held: Held) -> dict:
    return {
        **_place(row, held),
        "source": row["source"],
        "source_id": _fits(_ID, row["source_id"], "source_id"),
        "active": row["active"],
        "withdrawn_by": _one_of(row["withdrawn_by"], {"", "admin", "list"}, "withdrawn_by"),
    }


def _beacon_kept_back(row: dict) -> str | None:
    if _one_of(row["source"], {"owner", "mdot-sha"}, "source") == "mdot-sha":
        return "Maryland's list of beacons (MDOT SHA), which we have no license to pass on."
    return None


@dataclass(frozen=True)
class Table:
    about: str
    key: tuple[str, ...]
    # The columns `line` reads, and those it does not. None: the table is wholly private.
    read: str = ""
    private: str | None = None
    line: Callable[[dict, Held], dict] | None = None
    # Private words not in `line`, said to be withheld.
    words: tuple[str, ...] = ()
    # Why a whole row is withheld, or None.
    kept_back: Callable[[dict], str | None] = lambda row: None
    # What `load` writes where the set says nothing (MADE: the time the set was made).
    fill: dict[str, object] = field(default_factory=dict)
    # Whether a person wrote the public text, so that a person reads it before it goes out.
    by_hand: bool = True

    @property
    def columns(self) -> tuple[str, ...]:
        return (*self.read.split(), *(self.private or "").split())


MADE = object()

TABLES: dict[str, Table] = {
    "override": Table(
        "Road ratings and corrections, by OpenStreetMap way. A superseded row was replaced by "
        "a later change and is not in force.",
        ("kind", "osm_way_id"),
        "kind osm_way_id value reason evidence approved source superseded_by_id fingerprint facts",
        "id approved_at created_by_id created_by_user_id approved_by_id approved_by_user_id "
        "superseded_at",
        _road,
        kept_back=lambda row: None if row["approved"] else PROPOSAL_WHY,
        fill={"reason": NO_REASON, "evidence": NO_REASON, "approved": True, "approved_at": MADE},
    ),
    "core_junctionrater": Table(
        "Junction ratings, by OpenStreetMap node: for each movement, a stress level and the "
        "seconds a rider loses.",
        ("node",),
        f"junction node location control {' '.join(MOVES)}",
        "id loaded_at",
        _junction,
        fill={"loaded_at": MADE},
        by_hand=False,
    ),
    "core_junctionratedfacts": Table(
        "What each junction was rated on: its control and, for each road, [way, level, lanes "
        "each way, speed in mph, count, bike facility]. A count is null where there was none "
        'and "?" where it is withheld.',
        ("junction",),
        "junction facts rated",
        "id source changed checked_at",
        _junction_facts,
        fill={"source": "", "changed": ""},
        by_hand=False,
    ),
    "core_junctionallway": Table(
        "Whether a junction with stop signs is an all-way stop.",
        ("junction",),
        "junction all_way",
        "id checked_at",
        _all_way,
        fill={"checked_at": MADE},
        by_hand=False,
    ),
    "junction_override": Table(
        "Junction levels approved by hand (2 easy, 3 takes patience, 4 hard).",
        ("lon", "lat"),
        "name location level active",
        "id evidence created_at created_by_id created_by_user_id withdrawn_at",
        _junction_level,
        ("evidence",),
        lambda row: None if row["active"] else "Withdrawn: no longer a rating.",
        {"name": NO_NAME, "evidence": "", "active": True, "created_at": MADE},
    ),
    "avoid_junction": Table(
        "Junctions rated Avoid by hand.",
        ("lon", "lat"),
        "name location reason source approved",
        "id evidence suggestion_ref approved_at approved_by_id approved_by_user_id created_at "
        "created_by_id created_by_user_id plans_through last_planned_through_at",
        _avoid,
        ("evidence", "suggestion_ref"),
        lambda row: None if row["approved"] else PROPOSAL_WHY,
        {
            "name": NO_NAME,
            "reason": NO_AVOID_REASON,
            "evidence": "",
            "suggestion_ref": "",
            "approved": True,
            "approved_at": MADE,
            "created_at": MADE,
            "plans_through": 0,
        },
    ),
    "flashing_signal": Table(
        "Signals that are really flashing beacons, as the owner reported them.",
        ("source", "source_id"),
        "source source_id name location active withdrawn_by",
        "id evidence created_at withdrawn_at updated_at",
        _beacon,
        ("evidence",),
        _beacon_kept_back,
        {"name": NO_NAME, "evidence": "", "created_at": MADE, "updated_at": MADE},
    ),
    "mass_hazard": Table(
        "Hazards riders marked for mass rides.",
        ("osm_way_id", "id"),
        kept_back=lambda row: "A rider's report, with the rider's own reason.",
    ),
}
PUBLIC_TABLES = tuple(name for name, table in TABLES.items() if table.line)
RETIRED = "retired"  # the private file of `load_access_overrides.retirements`

# Tables that look like ratings and are not in a set. A new one stops the export until it is
# put here or in TABLES.
LIKE_RATINGS = re.compile(r"override|junction|rate[dr]|rating|rerate|stress|avoid|hazard|signal")
NOT_IN_A_SET = frozenset(
    {
        "stress_edit",  # each edit's undo record: who, and row numbers; the level is in override
        "stress_suggestion",  # riders' suggestions stay with each site
        "stress_suggestion_review",
        "junction_suggestion",
        "rerate_draft",  # drafts; an applied one is in override
        "stress_tile_cache",
    }
)


# --- Reading a database -------------------------------------------------------------------------


def connect(database: str | None = None) -> psycopg.Connection:
    """This deployment's database, or another one by name on the same server."""
    from django.db import connection

    s = connection.settings_dict
    return psycopg.connect(
        dbname=database or s["NAME"],
        user=s["USER"],
        password=s["PASSWORD"],
        host=s["HOST"],
        port=s["PORT"],
        options=s["OPTIONS"].get("options"),
    )


def _read_only(conn: psycopg.Connection) -> None:
    """Every table as of one moment, and no way to write."""
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.read_only = True


def check_columns(conn: psycopg.Connection, schema: str) -> None:
    """Refuse a database whose rating tables are not exactly the ones listed here."""
    found: dict[str, set[str]] = {}
    for table, column in conn.execute(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = %s",
        [schema],
    ):
        found.setdefault(table, set()).add(column)
    problems = []
    for name, table in TABLES.items():
        if table.line is None:
            continue
        have, listed = found.get(name, set()), set(table.columns)
        if have - listed:
            problems.append(f"{name} has columns not on the list: {sorted(have - listed)}")
        if listed - have:
            problems.append(f"{name} lacks {sorted(listed - have)}")
    unknown = {t for t in found if LIKE_RATINGS.search(t)} - set(TABLES) - NOT_IN_A_SET
    if unknown:
        problems.append(f"tables not on the list: {sorted(unknown)}")
    if problems:
        raise Refused(
            "; ".join(problems) + ". Decide what is public in src/core/ratings_set.py first."
        )


def _line(row: dict) -> str:
    return json.dumps(
        row,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
        default=lambda v: v.isoformat(),
    )


class Out:
    """A gzipped file of lines being written, with its count and SHA-256."""

    def __init__(self, path: Path) -> None:
        self.path, self.rows, self.digest = path, 0, hashlib.sha256()

    def __enter__(self) -> Out:
        self.raw = self.path.open("wb")
        # No name or time in the gzip header: the same ratings make the same file.
        self.file = gzip.GzipFile("", "wb", 6, self.raw, mtime=0)
        return self

    def __exit__(self, *error) -> None:
        self.file.close()
        self.raw.close()

    def write(self, line: str) -> None:
        data = f"{line}\n".encode()
        self.digest.update(data)
        self.file.write(data)
        self.rows += 1

    def stated(self) -> dict:
        if self.path.stat().st_size >= MAX_FILE_BYTES:
            raise Refused(f"{self.path.name} is over 2 GB, too large for a release file")
        return {"rows": self.rows, "sha256": self.digest.hexdigest()}


# Values from a fixed list, a line of coordinates, or a tag: nothing in them for a person to read.
_FIXED = re.compile(
    r"kind|source|withdrawn_by|facts\..*|fingerprint\.(?:line|highway)"
    r"|value\.(?:category|visibility|annotation_status|display|walkers|surface)"
)


def _texts(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """(its field, the text) of every text in a public row."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, one in value.items():
            yield from _texts(one, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for one in value:
            yield from _texts(one, path)


@dataclass
class Keeper:
    """What an export keeps beside the public files: the count of what is withheld, the text a
    person has to read, and each row's private part."""

    made: datetime
    counts: Counter = field(default_factory=Counter)
    to_read: Counter = field(default_factory=Counter)
    out: Out | None = None

    def whole(self, name: str, row: dict, why: str) -> None:
        self.counts[name, "(whole row)", why] += 1
        self.out.write(_line({"whole": True, "why": why, "row": row}))

    def public(self, name: str, n: int, row: dict, public: dict, held: Held) -> None:
        """`row` was written as `public`, the `n`th line of its key: keep what differs from the
        row the public file alone would load."""
        table = TABLES[name]
        words = {w: WORDS_WHY for w in table.words if row[w]}
        self.counts.update((name, what, why) for what, why in {**held, **words}.items())
        if table.by_hand:
            mine = name == "override" and _from_file(row)
            for what, text in _texts(public):
                if _FIXED.fullmatch(what) or (
                    mine and (what != "value.public_note" or _digest(text) in held.published)
                ):
                    continue
                self.to_read[f"{name}.{what}", text] += 1
        alone = _loaded(name, public, self.made)
        lost = {k: v for k, v in row.items() if k not in alone or alone[k] != v}
        self.out.write(_line({"key": [row[k] for k in table.key], "n": n, "row": lost}))


def database_groups(
    conn: psycopg.Connection,
    schema: str,
    name: str,
    published: Container[bytes],
    keeper: Keeper | None = None,
) -> Iterator[tuple[tuple, list[str]]]:
    """(key, its public lines, sorted) in key order, a chunk of rows at a time."""
    table = TABLES[name]
    # Text in byte order, which is how Python sorts it too, whatever the server's language.
    text = {"kind", "junction", "source", "source_id"}
    order = ", ".join(
        {"lon": "ST_X(location)", "lat": "ST_Y(location)"}.get(k)
        or (f'"{k}" COLLATE "C"' if k in text else f'"{k}"')
        for k in table.key
    )
    point = ", ST_X(location) AS lon, ST_Y(location) AS lat" if "location" in table.columns else ""
    with conn.cursor(name=f"ratings_{name}") as cursor:
        cursor.itersize = FETCH
        cursor.execute(f'SELECT *{point} FROM "{schema}"."{name}" ORDER BY {order}')
        names = [column.name for column in cursor.description]
        rows = (dict(zip(names, record, strict=True)) for record in cursor)
        for key, group in itertools.groupby(rows, lambda r: tuple(r[k] for k in table.key)):
            found = []
            for row in group:
                row.pop("location", None)
                try:
                    if why := table.kept_back(row):
                        if keeper:
                            keeper.whole(name, row, why)
                        continue
                    held = Held(published)
                    public = table.line(row, held)
                    for what, one in _texts(public):
                        # A line is numbers, already checked, and could look like a phone's.
                        if what != "fingerprint.line" and text_problem(one):
                            raise Refused(f"{what}: {SCREEN_WHY}")
                    found.append((_line(public), row["id"], row, public, held))
                except (Refused, ValueError, TypeError, KeyError) as error:
                    at = dict(zip(table.key, key, strict=True))
                    raise Refused(f"{name}, {at}: {error}") from error
            found.sort(key=lambda one: one[:2])
            if keeper:
                for n, (_text, _id, row, public, held) in enumerate(found):
                    keeper.public(name, n, row, public, held)
            if found:
                yield key, [one[0] for one in found]


def _retired(conn: psycopg.Connection, schema: str) -> list[dict]:
    """The rows a later file withdrew, which only the audit log remembers."""
    from core.management.commands.load_access_overrides import retirements

    if not conn.execute("SELECT to_regclass(%s)", [f'"{schema}".audit_log']).fetchone()[0]:
        return []
    with conn.cursor(name="ratings_retired") as cursor:
        cursor.itersize = FETCH
        cursor.execute(
            f"""SELECT detail FROM "{schema}".audit_log WHERE model = 'override'
                AND action IN ('delete', 'retire', 'change') AND detail LIKE 'retired; way %'"""
        )
        found = retirements(detail for (detail,) in cursor)
    return [
        {"kind": kind, "osm_way_id": way, "value": json.loads(value), "decided": decided}
        for (kind, way, value), decided in sorted(found.items())
    ]


# --- Reading a set ------------------------------------------------------------------------------


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Refused(f"{path.parent} is not a ratings set: {error}") from error


def read_manifest(folder: Path) -> dict:
    manifest = _json(folder / "manifest.json")
    if manifest.get("format") != FORMAT or set(manifest["tables"]) != set(PUBLIC_TABLES):
        raise Refused(f"{folder} is not a {FORMAT} set")
    if manifest["fingerprint"] != fingerprint(manifest["tables"]):
        raise Refused(f"{folder}: the manifest's fingerprint does not match its tables")
    return manifest


def _lines(folder: Path, stated: dict, name: str) -> Iterator[str]:
    """A file's lines; its count and checksum are checked at the end."""
    digest, count = hashlib.sha256(), 0
    try:
        with gzip.open(folder / f"{name}.jsonl.gz", "rt", encoding="utf-8", newline="\n") as file:
            for line in file:
                digest.update(line.encode())
                count += 1
                yield line.rstrip("\n")
    except (OSError, EOFError, ValueError) as error:
        raise Refused(f"{folder}: {name} cannot be read: {error!r}") from error
    if {"rows": count, "sha256": digest.hexdigest()} != stated[name]:
        raise Refused(f"{folder}: {name} does not match its manifest (damaged or changed)")


def set_groups(folder: Path, manifest: dict, name: str) -> Iterator[tuple[tuple, list[str]]]:
    """`database_groups`, from a set's file."""

    def key_of(line: str) -> tuple:
        try:
            row = json.loads(line)
            return tuple(row[k] for k in TABLES[name].key)
        except (ValueError, KeyError) as error:
            raise Refused(f"{folder}: {name} cannot be read: {error!r}") from error

    last = None
    for key, group in itertools.groupby(_lines(folder, manifest["tables"], name), key_of):
        if last is not None and key <= last:
            raise Refused(f"{folder}: {name} is not in order at {key}")
        last = key
        yield key, list(group)


def fingerprint(tables: dict[str, dict]) -> str:
    """One fingerprint for the set: each table's name, row count and checksum, in name order."""
    text = "".join(f"{n} {t['rows']} {t['sha256']}\n" for n, t in sorted(tables.items()))
    return hashlib.sha256(text.encode()).hexdigest()


# --- Export -------------------------------------------------------------------------------------

READ_FIRST = "read-before-publishing.txt"


def export(
    conn: psycopg.Connection,
    out: Path,
    private: Path,
    number: int,
    came_from: int | None,
    schema: str = "public",
) -> dict:
    """Write set `number` to `out`/ratings-<number> and what it withholds to
    `private`/ratings-<number>-private. Returns the manifest."""
    if came_from is not None and came_from >= number:
        raise Refused("a set comes from one with a lower number")
    out, private = out.resolve(), private.resolve()
    if private == out or out in private.parents or private in out.parents:
        raise Refused("keep the private folder apart: --private and --out may not hold each other")
    folder, hidden = out / f"ratings-{number}", private / f"ratings-{number}-private"
    # Named .partial until whole, so a stopped export never looks like a set. The public folder
    # takes its name last: where only the private one has, the export was stopped between the
    # two, the set was never whole, and it is written again.
    partial, hidden_partial = folder.with_suffix(".partial"), hidden.with_suffix(".partial")
    if folder.exists() or (hidden.exists() and not partial.exists()):
        raise Refused(f"set {number} is already there; a set is never written twice")
    published = published_texts()
    _read_only(conn)
    check_columns(conn, schema)
    out.mkdir(parents=True, exist_ok=True)
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    for old in (hidden, hidden_partial, partial):
        shutil.rmtree(old, ignore_errors=True)
    partial.mkdir()
    hidden_partial.mkdir(mode=0o700)
    made = datetime.now(UTC).replace(microsecond=0)
    try:
        tables, kept, keeper = {}, {}, Keeper(made)
        for name, table in TABLES.items():
            with Out(hidden_partial / f"{name}.jsonl.gz") as keeper.out:
                groups = database_groups(conn, schema, name, published, keeper)
                if table.line is None:
                    for _ in groups:
                        pass
                else:
                    with Out(partial / f"{name}.jsonl.gz") as file:
                        for _key, lines in groups:
                            for line in lines:
                                file.write(line)
                    tables[name] = file.stated()
            kept[name] = keeper.out.stated()
        with Out(hidden_partial / f"{RETIRED}.jsonl.gz") as file:
            for row in _retired(conn, schema):
                file.write(_line(row))
        kept[RETIRED] = file.stated()
        manifest = {
            "format": FORMAT,
            "set": number,
            "from": came_from,
            "made": made.isoformat(),
            "license": "ODbL-1.0",
            "fingerprint": fingerprint(tables),
            "tables": tables,
            "withheld": [
                {"table": t, "field": f, "why": why, "rows": n}
                for (t, f, why), n in sorted(keeper.counts.items())
            ],
        }
        (partial / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", "utf-8")
        (partial / "README.md").write_text(readme(manifest), "utf-8")
        (partial / "LICENSE.md").write_text(LICENSE_TEXT, "utf-8")
        beside = {"fingerprint": manifest["fingerprint"], "made": manifest["made"], "tables": kept}
        (hidden_partial / "manifest.json").write_text(json.dumps(beside, indent=1) + "\n", "utf-8")
        (hidden_partial / READ_FIRST).write_text(
            f"Text set {number} makes public that no reviewed file carries. Read all of it for\n"
            "names and private details before publishing: field, rows, text.\n\n"
            + "".join(
                f"{what}\t{n}\t{' '.join(text.split())}\n"
                for (what, text), n in sorted(keeper.to_read.items())
            ),
            "utf-8",
        )
        hidden_partial.rename(hidden)
        partial.rename(folder)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        shutil.rmtree(hidden_partial, ignore_errors=True)
        raise
    return manifest


def readme(manifest: dict) -> str:
    came = f"set {manifest['from']}" if manifest["from"] is not None else "no earlier set"
    lines = [
        f"# RouteMaker ratings, set {manifest['set']}",
        "",
        "How stressful each road and junction is to ride, as RouteMaker's maps are built from. "
        f"Made {manifest['made'][:10]}, from {came}.",
        "",
        "Each table is JSON Lines, gzipped: one row a line. DuckDB, pandas and jq read it as it "
        "is. Levels run from 1 (calmest) to 4, `half` adds a half step, and 5 is Avoid. "
        "`manifest.json` has the SHA-256 of each table's unzipped text.",
        "",
        "| File | Rows | What it is |",
        "|---|---|---|",
    ]
    for name in PUBLIC_TABLES:
        rows = manifest["tables"][name]["rows"]
        lines.append(f"| `{name}.jsonl.gz` | {rows:,} | {TABLES[name].about} |")
    lines += [
        "",
        "## Withheld",
        "",
        "Not in the files, besides row numbers, dates and who made a change:",
        "",
        "| Table | Field | Rows | Why |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {w['table']} | {w['field']} | {w['rows']:,} | {w['why']} |"
        for w in manifest["withheld"]
    ]
    lines += ["", "## Credits", "", *(f"- {credit}" for credit in open_data.CREDITS)]
    lines += ["", "Linked, not included:", ""]
    lines += [f"- [{name}]({url}). {why}" for name, url, why in open_data.LINKED_NOT_INCLUDED]
    return "\n".join([*lines, ""])


# --- Load ---------------------------------------------------------------------------------------

_SCHEMA = re.compile(r"[a-z_][a-z0-9_]{0,62}")
_ACCOUNTS = ("created_by_id", "approved_by_id", "reporter_id", "decided_by_id")


def _loaded(name: str, public: dict, made: datetime) -> dict:
    """A public row as the table row a set without its private folder loads (no `id`)."""
    row = {k: made if v is MADE else v for k, v in TABLES[name].fill.items()}
    row |= {k: v for k, v in public.items() if v is not None or k not in row}
    if name == "override":
        row |= {"superseded_by_id": None, "superseded_at": made if row.pop("superseded") else None}
    return row


def _table_rows(folder: Path, manifest: dict, name: str, kept: tuple | None) -> Iterator[dict]:
    """A set's rows for one table: whole again with the private folder (`kept`), else with new
    ids, a replaced row pointing at the one in force on its way, or at itself where none is."""
    made = datetime.fromisoformat(manifest["made"])
    groups = set_groups(folder, manifest, name) if TABLES[name].line else iter(())
    if kept is None:
        ids = itertools.count(1)
        for _key, lines in groups:
            rows = [_loaded(name, json.loads(line), made) | {"id": next(ids)} for line in lines]
            live = [row["id"] for row in rows if not row.get("superseded_at")]
            for row in rows:
                if row.get("superseded_at"):
                    row["superseded_by_id"] = live[-1] if live else row["id"]
            yield from rows
        return
    public = ((list(key), n, line) for key, lines in groups for n, line in enumerate(lines))
    for record in map(json.loads, _lines(*kept, name)):
        if record.get("whole"):
            yield record["row"]
            continue
        key, n, line = next(public, (None, None, None))
        if (key, n) != (record["key"], record["n"]):
            raise Refused(f"{name}: the private folder and the set differ at {record['key']}")
        yield _loaded(name, json.loads(line), made) | record["row"]
    if next(public, None) is not None:
        raise Refused(f"{name}: the private folder lacks rows of the set")


def _copy(conn: psycopg.Connection, table: str, rows: Iterator[dict]) -> None:
    """COPY rows, which all have the first one's columns."""
    first = next(rows, None)
    if first is None:
        return
    names = [name for name in first if name not in ("lon", "lat")]
    place = ["location"] if "lon" in first else []
    columns = ", ".join(f'"{c}"' for c in names + place)
    with conn.cursor() as cursor, cursor.copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
        for row in itertools.chain([first], rows):
            out = [_line(v) if isinstance(v, dict) else v for v in (row.get(c) for c in names)]
            if place:
                # EWKB for POINT(lon lat), SRID 4326: the exact numbers.
                point = struct.pack("<BIIdd", 1, 0x20000001, 4326, row["lon"], row["lat"])
                out.append(point.hex())
            copy.write_row(out)


def _opened(folder: Path, private: Path | None) -> tuple[dict, tuple | None]:
    """A set's manifest, and its private folder with that one's, where given."""
    manifest = read_manifest(folder)
    if private is None:
        return manifest, None
    beside = _json(private / "manifest.json")
    if beside.get("fingerprint") != manifest["fingerprint"]:
        raise Refused(f"{private} is not the private folder of {folder}")
    # The times a private row leaves out are those its own export filled in.
    return {**manifest, "made": beside["made"]}, (private, beside["tables"])


def load(
    conn: psycopg.Connection, folder: Path, schema: str | None = None, private: Path | None = None
) -> dict:
    """Put a set into this database's empty rating tables, or into a new schema of its own;
    with its private folder, every column as it was, and the retirements. One transaction: a
    database that holds ratings, or a set that does not check, changes nothing. The rows are
    read back and must give the set's fingerprint."""
    from core.management.commands.load_access_overrides import retirement_detail

    manifest, kept = _opened(folder, private)
    with conn.transaction():
        check_columns(conn, "public")
        if schema is not None:
            if not _SCHEMA.fullmatch(schema) or schema.startswith("pg_"):
                raise Refused(f"{schema!r} is not a schema name")
            if conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", [schema]).fetchone():
                raise Refused(f"there is already a schema {schema}")
            conn.execute(f'CREATE SCHEMA "{schema}"')
            for name in (*TABLES, "audit_log"):
                conn.execute(
                    f'CREATE TABLE "{schema}"."{name}" (LIKE public."{name}" INCLUDING ALL)'
                )
        where = schema or "public"
        for name in TABLES:
            conn.execute(f'LOCK TABLE "{where}"."{name}" IN SHARE ROW EXCLUSIVE MODE')
            if conn.execute(f'SELECT 1 FROM "{where}"."{name}" LIMIT 1').fetchone():
                raise Refused(f"{name} already holds rows; a set loads only into empty tables")
        accounts = {i for (i,) in conn.execute("SELECT id FROM public.app_user")}
        published: set[bytes] = set()

        def rows(name: str) -> Iterator[dict]:
            columns = [c for c in TABLES[name].columns if c != "location"]
            for row in _table_rows(folder, manifest, name, kept):
                for account in _ACCOUNTS:
                    if account in row and row[account] not in accounts:
                        row[account] = None
                if not columns:
                    yield row
                    continue
                whole = {c: row.get(c) for c in columns}
                yield whole | {k: row[k] for k in ("lon", "lat") if k in row}

        for name in TABLES:
            _copy(conn, f'"{where}"."{name}"', rows(name))
            # The ids came with the rows: the next new row's follows them.
            conn.execute(
                f"""SELECT setval(pg_get_serial_sequence('"{where}"."{name}"', 'id'), max(id))
                    FROM "{where}"."{name}" HAVING count(*) > 0"""
            )
            conn.execute(f'ANALYZE "{where}"."{name}"')
        if kept:
            said = f" from ratings set {manifest['set']}"
            _copy(
                conn,
                f'"{where}".audit_log',
                (
                    {
                        "at": manifest["made"],
                        "action": "retire",
                        "model": "override",
                        "object_id": "",
                        "outcome": "allowed",
                        "detail": retirement_detail(row, row["decided"]) + ";" + said,
                    }
                    for row in map(json.loads, _lines(*kept, RETIRED))
                ),
            )
        # What was public in this set, whatever override files this checkout has.
        for _key, lines in set_groups(folder, manifest, "override"):
            for row in map(json.loads, lines):
                published.update(_digest(row[k]) for k in ("reason", "evidence") if row[k])
        for name in PUBLIC_TABLES:
            digest, count = hashlib.sha256(), 0
            for _key, lines in database_groups(conn, where, name, published):
                for line in lines:
                    digest.update(f"{line}\n".encode())
                    count += 1
            if {"rows": count, "sha256": digest.hexdigest()} != manifest["tables"][name]:
                raise Refused(
                    f"{name} read back as {count:,} rows that do not match the set; "
                    "nothing was loaded"
                )
    return manifest


# --- Replace ------------------------------------------------------------------------------------

# Times that move without a rating changing.
_NOT_A_CHANGE = {"checked_at", "last_planned_through_at"}


def _identity(name: str, row: dict) -> tuple:
    """What makes a row the same rating in two databases, whatever its number, its note and
    whether a later one replaced it."""
    key = tuple(row[k] for k in TABLES[name].key)
    if name != "override":
        return key
    value = {k: v for k, v in row["value"].items() if k != "public_note"}
    return (*key, _digest(_line(value)))


def replace(
    conn: psycopg.Connection, folder: Path, private: Path, lacks: Path, may_lack: int = 0
) -> dict:
    """Put a set, whole with its private folder, in place of this database's ratings, in one
    transaction. Refused, and nothing changed, when the set does not check, when the database has
    a rating or a change made after the set, or when it has more than `may_lack` ratings that
    the set neither holds, in force or replaced, nor says were withdrawn. Those are written to
    `lacks` either way. Returns the manifest with their number as `lacked`."""
    manifest, kept = _opened(folder, private)
    made = datetime.fromisoformat(manifest["made"])
    lacks.parent.mkdir(parents=True, exist_ok=True)
    lacked = 0
    with conn.transaction():
        check_columns(conn, "public")
        for name in TABLES:
            conn.execute(f'LOCK TABLE public."{name}" IN SHARE ROW EXCLUSIVE MODE')
        with gzip.open(lacks, "wt", encoding="utf-8") as file:
            for name, table in TABLES.items():
                held = {_identity(name, row) for row in _table_rows(folder, manifest, name, kept)}
                if name == "override":
                    withdrawn = map(json.loads, _lines(*kept, RETIRED))
                    held.update(_identity(name, row) for row in withdrawn)
                point = (
                    ", ST_X(location) AS lon, ST_Y(location) AS lat"
                    if "location" in table.columns
                    else ""
                )
                with conn.cursor(name=f"replace_{name}") as cursor:
                    cursor.itersize = FETCH
                    cursor.execute(f'SELECT *{point} FROM public."{name}"')
                    names = [column.name for column in cursor.description]
                    for record in cursor:
                        row = dict(zip(names, record, strict=True))
                        for column, at in row.items():
                            if isinstance(at, datetime) and at > made:
                                if column not in _NOT_A_CHANGE:
                                    raise Refused(
                                        f"{name} has a change of {at:%Y-%m-%d %H:%M} (UTC), after "
                                        f"set {manifest['set']} was made; export a newer set"
                                    )
                        if _identity(name, row) not in held:
                            row.pop("location", None)
                            file.write(_line({"table": name, "row": row}) + "\n")
                            lacked += 1
        if lacked > may_lack:
            raise Refused(
                f"set {manifest['set']} lacks {lacked:,} ratings this database has (allowed: "
                f"{may_lack:,}); nothing was changed. They are listed in {lacks}"
            )
        for name in TABLES:
            conn.execute(f'DELETE FROM public."{name}"')
        load(conn, folder, private=private)
    return {**manifest, "lacked": lacked}


# --- Compare ------------------------------------------------------------------------------------

LISTS = ("same", "only-in-a", "only-in-b", "different")


@dataclass
class Source:
    """One side of a comparison: a set's folder, or a database (`db`, `db:NAME`,
    `db:NAME/SCHEMA`; an empty NAME is this one)."""

    text: str
    conn: psycopg.Connection | None = None
    schema: str = "public"
    manifest: dict | None = None

    @classmethod
    def open(cls, text: str) -> Source:
        if text != "db" and not text.startswith("db:"):
            return cls(text, manifest=read_manifest(Path(text)))
        database, _, schema = text[3:].partition("/")
        source = cls(text, connect(database or None), schema or "public")
        _read_only(source.conn)
        check_columns(source.conn, source.schema)
        return source

    def groups(self, name: str) -> Iterator[tuple[tuple, list[str]]]:
        if self.conn is None:
            return set_groups(Path(self.text), self.manifest, name)
        return database_groups(self.conn, self.schema, name, published_texts())

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()


def compare(a: Source, b: Source, out: Path) -> dict[str, dict[str, int]]:
    """Write the four lists under `out`; returns {table: {list: how many roads or junctions}}.
    Only what a set carries is compared, never a private field."""
    out.mkdir(parents=True, exist_ok=True)
    if any((out / f"{which}.jsonl.gz").exists() for which in LISTS):
        raise Refused(f"{out} already holds a comparison")
    files = {w: gzip.open(out / f"{w}.jsonl.gz", "wt", 6, encoding="utf-8") for w in LISTS}
    totals = {}
    try:
        for name in PUBLIC_TABLES:
            counts = totals[name] = dict.fromkeys(LISTS, 0)
            left, right = a.groups(name), b.groups(name)
            x, y = next(left, None), next(right, None)
            while x or y:
                key = min(side[0] for side in (x, y) if side)
                in_a = x[1] if x and x[0] == key else None
                in_b = y[1] if y and y[0] == key else None
                record = {"table": name, "key": dict(zip(TABLES[name].key, key, strict=True))}
                if in_a is None or in_b is None:
                    which = "only-in-b" if in_a is None else "only-in-a"
                    record["rows"] = [json.loads(line) for line in in_a or in_b]
                elif in_a == in_b:
                    which = "same"
                else:
                    which = "different"
                    record["a"] = [json.loads(line) for line in in_a]
                    record["b"] = [json.loads(line) for line in in_b]
                files[which].write(_line(record) + "\n")
                counts[which] += 1
                if in_a is not None:
                    x = next(left, None)
                if in_b is not None:
                    y = next(right, None)
    finally:
        for file in files.values():
            file.close()
    return totals
