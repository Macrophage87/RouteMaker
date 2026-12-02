"""Which override files are live: `fixtures/overrides-manifest.json` (review 2026-12-02, R9).

`fixtures/overrides/` holds every file ever decided, and some of them must never be loaded
on a fresh host: drafts the owner has not approved, a trial file written for one database,
files the 2026-11-13 re-rate replaced before they were loaded, and files every row of which a
later file withdraws. Which is which used to be prose in each file's `status` and in the
README, and the fresh-host step loaded "every file". The manifest says it in one place, in
load order, and is what the load step (`scripts/load_overrides.py`) and the rebuild's own
readers of the folder (the block corrections, `routemaker.agency_roads.withheld_blocks`; the
rated facts, `pipeline.rated_facts`) go by.

The manifest is `{"version": 1, "files": [{"file", "state", "note", "facts"?}, ...]}`:

- `file`: a file name in the folder; every `*.json` there is listed exactly once.
- `state`: one of `STATES`. Only `live` files are loaded, in the order listed.
- `note`: why it has that state, for the reader.
- `facts`: optional, a file (relative to the manifest's folder) holding the facts each group
  of this file was rated from, by adjustment id (`pipeline.rated_facts`).

A folder without a manifest (a test's) is read whole, in name order.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

# The states a file can be in.
STATES = {
    # Loaded on the PC with the owner's go; a fresh host loads it, in manifest order.
    "live": "loaded; a fresh host loads it in this order",
    # Decided by the owner but not loaded yet: loaded only with the owner's go for this
    # file, after which it is marked live in a reviewed change.
    "pending": "decided, not loaded yet; load only with the owner's go for this file",
    # Not approved: never loaded.
    "draft": "not approved; do not load",
    # Written for one database's trial and loaded there; nothing to do on a fresh host.
    "trial": "loaded for a trial on one database; not for a fresh host",
    # Never loaded: a later live file rates the same ways instead.
    "superseded": "not loaded; a later live file replaced it",
    # Every row withdrawn by a later live file, and it withdraws nothing a live file loads.
    "retired": "every row withdrawn by a later live file; nothing to load",
}
LOADED = "live"

logger = logging.getLogger(__name__)


class ManifestRefused(ValueError):
    """The manifest is malformed or does not match its folder."""


@dataclass(frozen=True)
class Entry:
    file: str
    state: str
    note: str
    facts: str | None = None


def manifest_path(directory: Path | str) -> Path:
    """The manifest of an override folder: `<folder>-manifest.json` beside it, so the
    folder's own `*.json` stays override files only."""
    directory = Path(directory)
    return directory.parent / f"{directory.name}-manifest.json"


def read(directory: Path | str, strict: bool = True) -> list[Entry] | None:
    """The folder's manifest, checked against the folder; None where it has none.

    `strict` (the load step, the test suite) refuses a file the manifest does not list or
    lists but the folder lacks. Not strict (the rebuild's readers), such a file is not live
    and a warning says so: a file added without its manifest line must not stop a rebuild,
    and is not read until it has one."""
    path = manifest_path(directory)
    if not path.exists():
        return None
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("version") != 1:
        raise ManifestRefused(f"{path.name} is not a version 1 manifest")
    files = document.get("files")
    if not isinstance(files, list) or not files:
        raise ManifestRefused(f"{path.name}: files must be a non-empty list")
    entries: list[Entry] = []
    seen: set[str] = set()
    for index, item in enumerate(files):
        where = f"{path.name} files[{index}]"
        if not isinstance(item, dict) or set(item) - {"file", "state", "note", "facts"}:
            raise ManifestRefused(f"{where}: an object of file, state, note and facts")
        name, state, note = item.get("file"), item.get("state"), item.get("note")
        if not isinstance(name, str) or "/" in name or not name.endswith(".json"):
            raise ManifestRefused(f"{where}: file is a .json name in the folder")
        if name in seen:
            raise ManifestRefused(f"{where}: {name} is listed twice")
        seen.add(name)
        if state not in STATES:
            raise ManifestRefused(f"{where}: state is one of {sorted(STATES)}, not {state!r}")
        if not isinstance(note, str) or not note.strip():
            raise ManifestRefused(f"{where}: note (why it is {state}) is required")
        facts = item.get("facts")
        if facts is not None and not isinstance(facts, str):
            raise ManifestRefused(f"{where}: facts is a path")
        entries.append(Entry(name, state, note, facts))
    on_disk = {p.name for p in Path(directory).glob("*.json")}
    missing = sorted(seen - on_disk)
    unlisted = sorted(on_disk - seen)
    problems = []
    if missing:
        problems.append(f"{path.name} lists files the folder lacks: {missing}")
    if unlisted:
        problems.append(
            f"{path.name} does not list {unlisted}: give each file a state (live, pending, "
            "draft, trial, superseded or retired)"
        )
    if problems and strict:
        raise ManifestRefused("; ".join(problems))
    for problem in problems:
        logger.warning("%s; read as not live", problem)
    return [e for e in entries if e.file not in missing]


def live(directory: Path | str) -> list[Entry]:
    """The live entries in load order; every file, in name order, where there is no
    manifest."""
    entries = read(directory, strict=False)
    if entries is None:
        return [
            Entry(p.name, LOADED, "no manifest") for p in sorted(Path(directory).glob("*.json"))
        ]
    return [e for e in entries if e.state == LOADED]


def live_paths(directory: Path | str) -> list[Path]:
    """The live files' paths, in load order (`live`)."""
    return [Path(directory) / e.file for e in live(directory)]
