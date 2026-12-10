"""Map chunks: the unit a whole-US rebuild is prepared in (docs/CHUNKED-BUILD-PLAN.md).

A chunk is one state by default, or a few states merged where a metro straddles a land
border (DC with Maryland). Each chunk will be prepared apart, with an overlap strip of its
neighbors, and every chunk then goes into one joint Valhalla graph build. This module is
the groundwork only: what the chunks are, the range of minted ids each one owns, and the
floors each one is held to. Today's rebuild is still one chunk, the whole map
(`WHOLE_MAP`), and every value it reads from here is the value it used before.

Nothing here names a map area. A chunk is made of states, and the states of a build come
from the areas being built (`pipeline.source.AREA_STATES`); the only list in this file is
the merges, which are data.

Standard library only, like `pipeline.source`, so anything may import it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

# Each state's two-digit FIPS code (Census Bureau, ANSI INCITS 38). A code never changes and
# never repeats, so a chunk's slot derived from it is the same in every build, whichever
# other chunks are in it. The 50 states, the District and Puerto Rico.
STATE_FIPS: dict[str, int] = {
    "AL": 1, "AK": 2, "AZ": 4, "AR": 5, "CA": 6, "CO": 8, "CT": 9, "DE": 10, "DC": 11,
    "FL": 12, "GA": 13, "HI": 15, "ID": 16, "IL": 17, "IN": 18, "IA": 19, "KS": 20,
    "KY": 21, "LA": 22, "ME": 23, "MD": 24, "MA": 25, "MI": 26, "MN": 27, "MS": 28,
    "MO": 29, "MT": 30, "NE": 31, "NV": 32, "NH": 33, "NJ": 34, "NM": 35, "NY": 36,
    "NC": 37, "ND": 38, "OH": 39, "OK": 40, "OR": 41, "PA": 42, "RI": 44, "SC": 45,
    "SD": 46, "TN": 47, "TX": 48, "UT": 49, "VT": 50, "VA": 51, "WA": 53, "WV": 54,
    "WI": 55, "WY": 56, "PR": 72,
}  # fmt: skip

# States prepared together because a metro straddles the land border between them. Every
# other state is a chunk of its own. A cut is best along a river, where few roads cross:
# Virginia stays apart from DC and Maryland, cut along the Potomac (the proof that this cut
# changes nothing is in docs/CHUNKED-BUILD-PLAN.md). Florida is a chunk of its own.
MERGED_CHUNKS: dict[str, tuple[str, ...]] = {
    "dc-md": ("DC", "MD"),
}

# The whole map as one chunk: what every rebuild is today. Slot 0, which no FIPS code
# takes, so its ids are exactly the ones the single counter gave before chunks existed.
WHOLE_MAP_KEY = "whole-map"
WHOLE_MAP_SLOT = 0

# Each chunk's share of a minted-id range: 2**32 ids (about 4.3 billion) a slot, 256 slots.
# Our default (unmeasured). The largest state's border nodes and median U-turn relations
# are in the thousands, so a slot is far wider than any state needs; 256 slots of 2**32 is
# exactly the 2**40 ids from `borders.SYNTHETIC_NODE_ID_FLOOR` (2**40) to its ceiling
# (2**41 - 1), and the highest slot a chunk can take is 72, Puerto Rico's.
ID_SLOT_WIDTH = 2**32
ID_SLOTS = 256


@dataclass(frozen=True)
class Chunk:
    """A unit of preparation: its key, its states and its slot in the minted-id ranges."""

    key: str
    states: tuple[str, ...]
    slot: int


def _check_table() -> dict[str, Chunk]:
    """{state: its chunk} for every state, refusing a merge table that cannot work."""
    by_state: dict[str, Chunk] = {}
    for key, states in MERGED_CHUNKS.items():
        unknown = [s for s in states if s not in STATE_FIPS]
        if unknown or len(states) < 2:
            raise ValueError(f"merged chunk {key!r} must be two or more known states: {states}")
        chunk = Chunk(key, tuple(states), min(STATE_FIPS[s] for s in states))
        for state in states:
            if state in by_state:
                raise ValueError(f"state {state} is in two merged chunks")
            by_state[state] = chunk
    for state, fips in STATE_FIPS.items():
        by_state.setdefault(state, Chunk(state.lower(), (state,), fips))
    slots = {c.slot for c in by_state.values()}
    if WHOLE_MAP_SLOT in slots or max(slots) >= ID_SLOTS:
        raise ValueError("a chunk's slot must lie in 1 .. ID_SLOTS - 1")
    return by_state


_CHUNK_OF_STATE = _check_table()


def chunk_of(state: str) -> Chunk:
    """The chunk a state is prepared in."""
    try:
        return _CHUNK_OF_STATE[state.upper()]
    except KeyError:
        raise ValueError(f"{state!r} is not a state code chunks.STATE_FIPS knows") from None


def chunks_of(states: Iterable[str]) -> tuple[Chunk, ...]:
    """The chunks that hold these states, each once, in slot order."""
    found = {chunk_of(s) for s in states}
    return tuple(sorted(found, key=lambda c: c.slot))


def whole_map(states: Iterable[str] = ()) -> Chunk:
    """Every state of the build as one chunk, slot 0: today's rebuild."""
    return Chunk(WHOLE_MAP_KEY, tuple(dict.fromkeys(states)), WHOLE_MAP_SLOT)


def id_range(slot: int, floor: int) -> range:
    """The minted ids a chunk's slot owns above a reserved `floor`.

    Slot 0 starts at the floor itself, so the whole-map chunk mints exactly the ids the
    single counter did. Ranges of different slots never overlap, so chunks prepared apart
    can be joined without renumbering.
    """
    if not 0 <= slot < ID_SLOTS:
        raise ValueError(f"slot {slot} is outside 0 .. {ID_SLOTS - 1}")
    start = floor + slot * ID_SLOT_WIDTH
    return range(start, start + ID_SLOT_WIDTH)


def floors_for(setting, chunk_key: str = WHOLE_MAP_KEY) -> tuple[int, ...]:
    """A chunk's floors from a floor setting (`REBUILD_CALM_RUN_FLOORS`,
    `REBUILD_LONG_TRAIL_FLOORS`).

    The setting is either one tuple, the whole map's floors as today, or a mapping of chunk
    key to tuple. A whole-map tuple is never applied to a single chunk: a state's share of
    the map is not the whole map's count, and a floor that does not fit would either stop
    every build or pass a chunk that lost its trails. A chunk with no floor of its own is
    refused, not waved through, so a new chunk is measured before it is built.
    """
    if isinstance(setting, Mapping):
        if chunk_key not in setting:
            raise KeyError(
                f"no floors for chunk {chunk_key!r}: measure the chunk and add them to the setting"
            )
        return tuple(setting[chunk_key])
    if chunk_key != WHOLE_MAP_KEY:
        raise KeyError(
            f"the setting holds the whole map's floors only, not chunk {chunk_key!r}'s: "
            "give the floors as a mapping of chunk key to floors"
        )
    return tuple(setting)
