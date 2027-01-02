"""The source extract: downloaded from Geofabrik, merged, then clipped.

Nothing produced this file before. `FETCH_EXTRACT` checked that
`<DATA_ROOT>/extracts/source.osm.pbf` existed and failed the rebuild when it did
not, so a fresh deployment's first rebuild stopped at stage one with
`ReferenceDataMissing` and no document said how to make the file; wherever
somebody had made one by hand, every weekly rebuild after that re-derived the
whole map from that one frozen snapshot, so the "weekly refresh" refreshed
nothing. This module is the missing step.

PLAN:13 is the specification and it is exact about the order:

    Geofabrik extracts for DC, Maryland, and Virginia, merged then clipped with
    `osmium extract -s smart -S types=any` so boundary relations stay complete.
    Admin data is built with `valhalla_build_admins` from the merged extract
    before clipping.

The order is followed; the `-S` option is narrowed, deliberately. PLAN:13 gives
the purpose - "so boundary relations stay complete" - and `types=any` does more
than that: it completes *every* relation type with a member in the region, route
relations included. The East Coast Greenway and the US Bicycle Routes are
relations hundreds of miles long, so a box touching them took in their whole
length - about 5,100 mi of route outside the 38.2-39.72 N, 78.05-76.02 W box in
the v0.8.0 rebuild (southwest Virginia, Pennsylvania, Delmarva), every way of it
built into the graph as if it were in the region. The clip is
`-S types=boundary,multipolygon` (`CLIP_RELATION_TYPES`): the boundary
relations PLAN:13 names, and the multipolygons that are osmium's default and are
what large areas such as a military site or a park are drawn with. A route
relation that reaches into the region is still in the extract with its whole
member list; only its members outside the region are not, so a way inside the
region still reads as a member of it (`pipeline.route_relations`,
`pipeline.trail_routes` and `pipeline.scenic_layer` read member ids only).

So two files come out of this stage and both are kept:

    <extracts>/merged.osm.pbf   the three states, merged, *not* clipped
    <extracts>/source.osm.pbf   that file clipped to the coverage region

The merged one is what `valhalla_build_admins` reads. That is not a detail: an
admin polygon is a boundary relation, the clip cuts relations at the region's
edge even under `-s smart` with boundaries among its types (which keeps
*referenced* members complete, not members outside the region), and an admin
database built from the clipped file describes administrative areas that stop
at the bounding box. The tile build then charges a country- or state-crossing
cost wherever a real boundary was truncated. `pipeline/tiles.py` already said
the admin build must not read a variant extract; it read the clipped one
instead, and cited PLAN:13 as endorsing that.

ONE POINT IN TIME, ASSUMED. `osmium merge` is for files from the same moment:
its man page says "Do not use this command to merge non-history files with data
from different points in time. It will not work correctly", because two files
carrying different versions of the same object both survive into the output and
the result is a small history file rather than a snapshot. Geofabrik's three
state extracts are three separate files, and they are three separate daily
*runs* of the extractor - but all three are cut from the same daily planet
snapshot, so an object that spans the Potomac carries the same version in the DC
file and the Virginia file and osmium sees one object, not two. That is the
assumption this stage makes, and it is Geofabrik's published arrangement rather
than anything this code enforces. It is acceptable because the three downloads
happen minutes apart in one rebuild, so they are the same day's build; a
deployment pointing `SOURCE_EXTRACT_URLS` at mirrors that are days out of step
with each other would break it. A mismatch is not silent, and this module is
what makes that true: osmium warns on multiple versions of an object unless it
is given `-H/--with-history` (which this does not pass), and the warning goes
to stderr, which the pipeline's command runner captures. Captured and
discarded, the argument above was an assumption nobody could check - the
warning existed and no human being would ever see it. So every command run from
here has its stderr logged, by `log_command_output`, on the `pipeline.source`
logger: osmium's progress at INFO, and a line naming multiple versions or
`--with-history` at WARNING, in the rebuild's own log. That is the place to
look when admin polygons or geometry come out wrong after a refresh.

Nothing here has been executed: this environment has neither `osmium` nor
`curl` on PATH nor any route to Geofabrik, so the command lines are from the
osmium-tool and curl documentation and the first real rebuild is what confirms
them. They are built as argument lists and asserted by tests for that reason.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

# Geofabrik's per-state daily extracts. `-latest` is the current build; it moves
# under the same URL, which is what makes the freshness rule below mean
# something.
GEOFABRIK_BASE_URL = "https://download.geofabrik.de/north-america/us/"
# West Virginia since v0.7.0: the Eastern Panhandle (Martinsburg, Harpers Ferry, Shepherdstown,
# Charles Town) inside the coverage box's -78.05 west edge (config.settings.COVERAGE_BBOX). Small
# next to Virginia and Maryland; the clip drops all but the panhandle.
#
# The states of each map area (`config.settings.COVERAGE_AREAS`), in the order their
# extracts are downloaded, and the Geofabrik extract each state is cut from. A build requires
# every state of the areas it builds (`pipeline.states.required_states`), and each has its
# law in `routemaker.state_law` (tests/test_states.py holds the two together; this module
# imports nothing outside the standard library, `tests/test_source_is_stdlib_only.py`).
# Southwest Florida's is Florida, of which the clip keeps only the area's box. Virginia, a
# joined area (`config.settings.COVERAGE_JOINED`), is more of a state the home area already
# downloads, so it adds no download.
AREA_STATES: dict[str, tuple[str, ...]] = {
    "dc-baltimore": ("DC", "MD", "VA", "WV"),
    "southwest-florida": ("FL",),
    "virginia": ("VA",),
    # Western Maryland and greater Pittsburgh: Maryland's and West Virginia's extracts are the
    # home area's already; Pennsylvania's is the one it adds.
    "western-md-pittsburgh": ("MD", "PA", "WV"),
    # The rest of Virginia (2026-12-22): the home area's extract already.
    "virginia-rest": ("VA",),
    # The rest of West Virginia (2026-12-22): the home area's extract already.
    "west-virginia": ("WV",),
    # Delaware and the rest of Maryland (2026-12-22): Delaware's is the extract it adds.
    "maryland-delaware": ("MD", "DE"),
    # Pennsylvania to Maine (2026-12-24); the last four go on in one build (2026-12-31).
    "pennsylvania-south-jersey": ("PA", "NJ"),
    "northern-pennsylvania": ("PA", "NJ"),
    "new-york-city": ("NY", "NJ"),
    "new-england": ("CT", "RI", "MA", "VT", "NH", "ME", "NY"),
    "upstate-new-york": ("NY",),
    # North Carolina to Florida (2027-01-02); Florida's is southwest-florida's extract.
    "carolinas": ("NC", "SC"),
    "georgia": ("GA",),
    "florida": ("FL",),
}
GEOFABRIK_REGION = {
    "DC": "district-of-columbia",
    "MD": "maryland",
    "VA": "virginia",
    "WV": "west-virginia",
    "FL": "florida",
    "PA": "pennsylvania",
    "DE": "delaware",
    "NJ": "new-jersey",
    "NY": "new-york",
    "CT": "connecticut",
    "RI": "rhode-island",
    "MA": "massachusetts",
    "VT": "vermont",
    "NH": "new-hampshire",
    "ME": "maine",
    "NC": "north-carolina",
    "SC": "south-carolina",
    "GA": "georgia",
}
AREA_GEOFABRIK_REGIONS = {
    area: tuple(GEOFABRIK_REGION[s] for s in states) for area, states in AREA_STATES.items()
}
GEOFABRIK_REGIONS = AREA_GEOFABRIK_REGIONS["dc-baltimore"]
# Each state sits in a folder of its own (Geofabrik, by 2026-11-20: the old flat
# `us/<state>-latest.osm.pbf` now redirects to a 404, which failed cloud-20261120).


def geofabrik_extracts(areas=("dc-baltimore",)) -> tuple[str, ...]:
    """The download URLs for the named map areas, each state once, in order."""
    regions = dict.fromkeys(r for area in areas for r in AREA_GEOFABRIK_REGIONS[area])
    return tuple(f"{GEOFABRIK_BASE_URL}{region}/{region}-latest.osm.pbf" for region in regions)


GEOFABRIK_EXTRACTS = geofabrik_extracts()

# The two files this stage leaves behind, by fixed name. Fixed rather than
# derived from the configured path because the second one is what the rest of
# the rebuild reads and the first is what the admin build reads, and both have
# to be findable by the next rebuild's freshness check without being told where
# the last one put them.
MERGED_NAME = "merged.osm.pbf"
CLIPPED_NAME = "source.osm.pbf"
# What the two files were made from: the download URLs, the clip area and the clip's
# relation types, written last.
# A recent extract made from other regions or another area (v0.7.0 added West Virginia and
# moved the west edge) is rebuilt rather than kept for its age; one without this record,
# from before it was written, is rebuilt once. The relation types joined the record when
# the clip stopped keeping route relations whole, so an extract clipped with
# `types=any` is rebuilt rather than kept for its age.
MADE_FROM_NAME = "source.made-from.json"

# The relation types `-s smart` keeps complete across the clip's edge (`clip_command`):
# boundaries for the admin and state lookups, multipolygons for the areas (military
# sites, parks) ways are tested against. Not `any`: that takes in the whole length of
# every long-distance route relation touching the region.
CLIP_RELATION_TYPES = ("boundary", "multipolygon")
CLIP_STRATEGY_OPTION = "types=" + ",".join(CLIP_RELATION_TYPES)

# Every osmium output here is written to `<name>.part` and renamed on success,
# and osmium cannot guess a format from that name - so each one says `-f pbf`.
#
# osmium normally takes the format from the output file's suffix. libosmium's
# `detect_format_from_suffix` (include/osmium/io/file.hpp) splits the name on
# dots and looks at the *last* element only: it strips `gz`/`bz2`, then matches
# `pbf`/`xml`/`opl`/..., then `osm`/`osh`/`osc`. `part` is none of those, so the
# format stays `unknown`, and `File::check()` throws "Could not detect file
# format for filename". osmium-tool calls that during argument setup, before it
# reads a byte - `with_osm_output::check_output_file` (src/io.cpp:157-171),
# reached from `setup_output_file` in both command_merge.cpp and
# command_extract.cpp - so `merge` and `extract` both exited non-zero on the
# very first rebuild, at the merge, with three freshly downloaded state files
# on disk and nothing to show for them.
#
# `-f, --output-format=FORMAT` is documented for exactly this: "Can be used to
# set the output file format if it can't be autodetected from the output file
# name" (osmium-tool man/output-options.md, the OUTPUT OPTIONS block that
# `osmium-merge.md` and `osmium-extract.md` both include as
# @MAN_OUTPUT_OPTIONS@, and `src/io.cpp:182` registers `output-format,f` for
# every command that writes an OSM file). It is *ignored* by `osmium extract`
# only when `--config/-c` names an extract config (osmium-extract.md, the -c
# entry), which this clip does not use: it passes `--bbox` or `--polygon` and
# one `-o`.
#
# The alternative - dropping the `.part` discipline and writing straight to the
# final name - is the one this cannot do: a killed merge would leave a
# truncated `merged.osm.pbf` that the next week's freshness check accepts and
# `valhalla_build_admins` reads.
OUTPUT_FORMAT_FLAG = ("-f", "pbf")

# How old the extract may be before it is rebuilt.
#
# Six days rather than seven: the rebuild is weekly (Tuesdays 08:00 UTC), so a
# figure at or above the cadence would let a week-old snapshot through on the
# ordinary path and the map would age by a week every week. Below it, and a
# re-run in the same week - a retry, a hand-fired rebuild, a second attempt
# after a validation failure - reuses the extract instead of pulling 1-2 GB
# again. Six days is the largest value that does both.
DEFAULT_MAX_AGE = timedelta(days=6)

# What the extract is assumed to cost on the data volume before there is one to
# measure. Geofabrik's three state extracts are on the order of 1-2 GB together
# today, the merged file is about the same again and the clip is a fraction of
# it. `tiles.check_disk_gate` reserves four times the source size - for the
# three variant extracts the build writes plus scratch - so charging four times
# this covers the production's own files as well. Approximate by construction:
# it is a pre-flight for a file that does not exist yet, not a measurement.
#
# Widening the region to Baltimore and the Mason-Dixon line (PLAN:13, the
# owner's amendment of 2026-09-24) does not move it, by construction rather than
# by a new estimate. What it stands in for is the clip (run.py sizes the gate
# from `source.osm.pbf` once there is one), and the clip is a subset of the
# merge whatever the box is, while the merge is at most the three downloads
# together, which are whole states and do not depend on the box at all. A
# larger box can only bring the clip closer to the merged file, never past it.
# The assumption is the one above - the three states at 1-2 GB together - and
# it is a state-size question: the figure needs revisiting when Geofabrik's DC,
# Maryland and Virginia files approach 2 GiB between them, not when the region
# moves inside them.
#
# The gate measures `TILES_DIR` while the extract lands in `<DATA_ROOT>/extracts`,
# which is only the same free-space figure because they are the same volume: the
# rebuild service binds `/data/tiles` and `/data/extracts` (and the other
# directories it writes) each from a subdirectory of the one `${DATA_ROOT}`
# (compose.yaml), so they are two directories on one filesystem.
# Bind either from somewhere else and the gate would be measuring a volume the
# download does not touch. `tests/test_source.py` holds compose to that.
ESTIMATED_BYTES = 2 * 1024**3
# The states that figure stands for: those of the areas before Pennsylvania to Maine.
ESTIMATED_STATES = ("DC", "MD", "VA", "WV", "FL", "PA", "DE")
# Each state beyond them adds this. Our default, unmeasured: the real sizes could not be read
# when it was set (2026-12-24).
ESTIMATED_BYTES_PER_STATE = 512 * 1024**2


def estimated_bytes(urls: Sequence[str]) -> int:
    """`ESTIMATED_BYTES`, grown by each download that is not one of `ESTIMATED_STATES`."""
    counted = {f"{GEOFABRIK_REGION[state]}-latest.osm.pbf" for state in ESTIMATED_STATES}
    named = {f"{region}-latest.osm.pbf" for region in GEOFABRIK_REGION.values()}
    added = {download_name(url) for url in urls} & named - counted
    return ESTIMATED_BYTES + len(added) * ESTIMATED_BYTES_PER_STATE


# What osmium says when the files it was handed are not one snapshot, matched
# case-insensitively as substrings of a line.
#
# Two fragments rather than one message, because what has to be caught is the
# condition and not a wording: osmium-tool names the remedy (`--with-history`)
# and the symptom ("multiple versions") in the warning it writes when a merge
# of non-history files meets two versions of one object, and a release that
# rephrases one of them is unlikely to drop both. Nothing here has run osmium
# - see the module docstring - so a match that is too narrow would fail in the
# direction of saying nothing, which is the failure this exists to end.
MULTIPLE_VERSION_MARKERS = ("multiple versions", "with-history", "with_history")


def log_command_output(what: str, output: object) -> None:
    """Put a command's stderr in the rebuild's log, one record per line.

    `what` names the step, because three commands write to this log in one
    stage and "downloading" and "merging" are different problems.

    At INFO, since this is ordinary progress - curl says nothing under `-sS`
    unless something went wrong, and osmium's is a progress bar and a summary.
    At WARNING for the one line that changes what the output *is*: a merge that
    saw two versions of an object produced a small history file rather than a
    snapshot, and everything built from it - the admin database above all -
    describes a map that never existed at any one moment.

    `output` is whatever the injected runner returned. Read by attribute rather
    than by type: this module is imported by `config/settings.py` at settings
    time and must not import `pipeline.tiles` (which would import Django's
    settings back), and a runner that returns None - a test's, an operator's
    hand-wired one - is not a reason to fail a download.
    """
    stderr = getattr(output, "stderr", None)
    if not isinstance(stderr, str):
        return
    for line in stderr.splitlines():
        if not line.strip():
            continue
        if any(marker in line.lower() for marker in MULTIPLE_VERSION_MARKERS):
            logger.warning(
                "%s: osmium reports more than one version of an object, so the files it was "
                "given are not one point in time and what came out is a small history file "
                "rather than a snapshot: %s",
                what,
                line,
            )
        else:
            logger.info("%s: %s", what, line)


class SourceExtractFailed(RuntimeError):
    """A download, merge or clip did not leave the file it was asked for.

    Deliberately not one of `config.procrastinate.terminal_causes`: a download
    that dropped or a mirror that was briefly unreachable is exactly the failure
    a retry fixes, which is the opposite of a missing reference file or a failed
    validation.
    """


@dataclass(frozen=True)
class SourceExtract:
    """What the stage produced or reused."""

    merged: Path
    clipped: Path
    downloads: tuple[Path, ...]
    # False when both files were already present and fresh enough to keep.
    refreshed: bool


def download_name(url: str) -> str:
    """The file name a URL is downloaded to."""
    return url.rsplit("/", 1)[-1]


def curl_command(url: str, partial: Path) -> list[str]:
    """`curl`, quiet, failing on an HTTP error, retrying a dropped transfer.

    `-f` so a 404 or a 5xx is a non-zero exit rather than an HTML error page
    written into the file, `-sS` so the progress meter stays out of the log but
    an error message does not, `-L` because Geofabrik redirects to its mirrors,
    and `--retry 3` for the transient half of the failures. The output name is
    a `.part`; see `download`.
    """
    return ["curl", "-fsSL", "--retry", "3", "-o", str(partial), url]


def checksum_url(url: str) -> str | None:
    """Where the published MD5 of a download is, or None where none is known.

    Geofabrik publishes `<file>.md5` beside every extract. A mirror named in
    SOURCE_EXTRACT_URLS may not, so only Geofabrik's own downloads are checked.
    """
    return f"{url}.md5" if url.startswith("https://download.geofabrik.de/") else None


def file_md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, destination: Path, run: Callable[[Sequence[str]], object]) -> Path:
    """Fetch one extract, through the pipeline's command runner.

    Through the runner rather than `urllib` so the rebuild's own deadline
    applies to it: this is the one stage that can sit for an hour on somebody
    else's bandwidth, and a wedged download has to be killed by the same budget
    that kills a wedged tile build.

    Written to `<name>.part` and moved into place only once curl has exited
    zero. A 1-2 GB transfer interrupted by a killed container, a full volume or
    a dropped connection otherwise leaves a truncated file under the real name,
    and nothing downstream can tell a truncated PBF from a small region: osmium
    would read what there is of it and the rebuild would carry on with part of
    Virginia missing. A `.part` from such a run is removed here rather than
    resumed, because it is unknown how much of it is good.

    A Geofabrik download is also checked against the MD5 Geofabrik publishes,
    fetched first, so a transfer that was cut short or altered on the way is
    refused rather than read as a smaller region. A mismatch is a
    `SourceExtractFailed`, which is retried: the usual cause is a new daily file
    replacing the old one between the two fetches.
    """
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    partial.unlink(missing_ok=True)
    expected = None
    published = checksum_url(url)
    if published is not None:
        checksum = destination.with_name(destination.name + ".md5.part")
        checksum.unlink(missing_ok=True)
        log_command_output(f"downloading {published}", run(curl_command(published, checksum)))
        try:
            expected = checksum.read_text(encoding="ascii").split()[0].lower()
        except (OSError, UnicodeDecodeError, IndexError):
            expected = ""
        finally:
            checksum.unlink(missing_ok=True)
        if len(expected) != 32:
            raise SourceExtractFailed(f"{published} did not give an MD5 to check {url} against")
    log_command_output(f"downloading {url}", run(curl_command(url, partial)))
    if not partial.is_file() or partial.stat().st_size == 0:
        partial.unlink(missing_ok=True)
        raise SourceExtractFailed(f"curl left nothing at {partial} for {url}")
    if expected is not None:
        actual = file_md5(partial)
        if actual != expected:
            partial.unlink(missing_ok=True)
            raise SourceExtractFailed(
                f"{url} has MD5 {actual}, not the published {expected}; it was not kept"
            )
    partial.replace(destination)
    return destination


def merge_command(inputs: Sequence[Path], output: Path) -> list[str]:
    """`osmium merge`, which is the one that keeps the three states one file.

    `--overwrite` because osmium refuses to write a file that exists
    (`pipeline/extract.py:152` is the same refusal met from the Python
    bindings), and this runs every week into the same directory.

    `-f pbf` because the output name is a `.part`. See `OUTPUT_FORMAT_FLAG`.
    """
    return [
        "osmium",
        "merge",
        "--overwrite",
        *OUTPUT_FORMAT_FLAG,
        *[str(path) for path in inputs],
        "-o",
        str(output),
    ]


def merge(inputs: Sequence[Path], merged: Path, run: Callable[[Sequence[str]], object]) -> Path:
    """Merge the state extracts into one file, via a `.part` name."""
    merged = Path(merged)
    partial = merged.with_name(merged.name + ".part")
    partial.unlink(missing_ok=True)
    log_command_output("osmium merge", run(merge_command([Path(p) for p in inputs], partial)))
    if not partial.is_file():
        raise SourceExtractFailed(f"osmium merge left nothing at {partial}")
    partial.replace(merged)
    return merged


def clip_command(merged: Path, output: Path, region: Path | Sequence[float]) -> list[str]:
    """PLAN:13's clip, with its relation types narrowed: `-s smart -S
    types=boundary,multipolygon`.

    The strategy is what keeps boundary relations usable. `complete_ways` alone
    cuts a relation at the region's edge; `smart` completes the relations of the
    types `-S types=` names whose members reach outside, and osmium's default is
    multipolygons only - without `boundary` among them the administrative
    boundaries this project cares about are exactly the relations that get cut.
    PLAN:13 writes `types=any`, which completes route relations as well and so
    pulled the whole East Coast Greenway and every US Bicycle Route touching the
    region into the extract (the module docstring has the figure); the two types
    named here are the ones the clip means to keep whole. osmium takes the list
    as one comma-separated value.

    A coverage polygon is preferred over the bounding box when there is one:
    the plan's region is a polygon - Frederick and western Loudoun, Baltimore and the
    Mason-Dixon line, Annapolis, Fredericksburg - and the box around it reaches
    past them.
    The repository carries no polygon file yet, so `settings.COVERAGE_POLYGON`
    is None and `settings.COVERAGE_BBOX` is what is clipped to.

    `-f pbf` because the output name is a `.part`. See `OUTPUT_FORMAT_FLAG`.
    """
    if isinstance(region, (str, Path)):
        bounds = ["--polygon", str(region)]
    else:
        west, south, east, north = region
        bounds = ["--bbox", f"{west},{south},{east},{north}"]
    return [
        "osmium",
        "extract",
        "--overwrite",
        *OUTPUT_FORMAT_FLAG,
        "-s",
        "smart",
        "-S",
        CLIP_STRATEGY_OPTION,
        *bounds,
        "-o",
        str(output),
        str(merged),
    ]


def clip(
    merged: Path,
    clipped: Path,
    region: Path | Sequence[float],
    run: Callable[[Sequence[str]], object],
) -> Path:
    """Clip the merged extract to the coverage region, via a `.part` name."""
    clipped = Path(clipped)
    partial = clipped.with_name(clipped.name + ".part")
    partial.unlink(missing_ok=True)
    log_command_output("osmium extract", run(clip_command(Path(merged), partial, region)))
    if not partial.is_file():
        raise SourceExtractFailed(f"osmium extract left nothing at {partial}")
    partial.replace(clipped)
    return clipped


def age(path: Path, now: datetime) -> timedelta | None:
    """How old a file is, or None when it is not there."""
    path = Path(path)
    if not path.is_file():
        return None
    return now - datetime.fromtimestamp(path.stat().st_mtime, UTC)


def made_from(urls: Sequence[str], region: Path | Sequence[float]) -> str:
    """The record of what an extract is made from: the URLs, the clip box or the
    polygon file's contents (its hash, so an edited polygon counts as another area),
    and the relation types the clip keeps whole."""
    if isinstance(region, (str, Path)):
        area: object = {"polygon": hashlib.sha256(Path(region).read_bytes()).hexdigest()}
    else:
        area = {"bbox": [float(v) for v in region]}
    return json.dumps(
        {"urls": list(urls), "area": area, "clip": CLIP_STRATEGY_OPTION}, sort_keys=True
    )


def write_made_from(directory: Path, urls: Sequence[str], region: Path | Sequence[float]) -> Path:
    path = Path(directory) / MADE_FROM_NAME
    partial = path.with_name(path.name + ".part")
    partial.write_text(made_from(urls, region) + "\n", encoding="utf-8")
    partial.replace(path)
    return path


def refresh_reason(
    merged: Path,
    clipped: Path,
    *,
    max_age: timedelta = DEFAULT_MAX_AGE,
    now: datetime | None = None,
    force: bool = False,
    urls: Sequence[str] | None = None,
    region: Path | Sequence[float] | None = None,
) -> str | None:
    """Why the extract has to be rebuilt, or None to reuse what is on disk.

    A reason rather than a boolean because it goes in the log: "the extract was
    rebuilt" and "the extract was rebuilt because the merged file somebody
    deleted is the one the admin build reads" are different operational facts.

    Both files are checked. The clipped one is what the rebuild reads and the
    merged one is what `valhalla_build_admins` reads, so a deployment that has
    the second but not the first has no working extract either way.
    """
    now = now or datetime.now(UTC)
    if force:
        return "a refresh was forced"
    for path, what in ((clipped, "clipped"), (merged, "merged")):
        file_age = age(path, now)
        if file_age is None:
            return f"the {what} extract {path} is absent"
        if file_age > max_age:
            return (
                f"the {what} extract {path} is {file_age.days} days old, past the "
                f"{max_age.days}-day limit"
            )
    if urls is not None and region is not None:
        record = Path(clipped).parent / MADE_FROM_NAME
        try:
            held = record.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return f"the extract has no record of what it was made from ({record})"
        if held != made_from(urls, region):
            return "the extract was made from other regions or another clip area or strategy"
    return None


def ensure_extract(
    directory: Path,
    region: Path | Sequence[float],
    run: Callable[[Sequence[str]], object],
    *,
    urls: Sequence[str] = GEOFABRIK_EXTRACTS,
    max_age: timedelta = DEFAULT_MAX_AGE,
    now: datetime | None = None,
    force: bool = False,
) -> SourceExtract:
    """Make a merged and a clipped extract present and recent enough to build
    from, downloading only when they are not.

    An operator forces a refresh by deleting either file or by setting
    `SOURCE_EXTRACT_FORCE_REFRESH=1`; there is no third mechanism to remember.
    """
    directory = Path(directory)
    merged = directory / MERGED_NAME
    clipped = directory / CLIPPED_NAME

    reason = refresh_reason(
        merged, clipped, max_age=max_age, now=now, force=force, urls=urls, region=region
    )
    if reason is None:
        logger.info("reusing the source extract at %s; nothing downloaded", clipped)
        return SourceExtract(merged=merged, clipped=clipped, downloads=(), refreshed=False)

    logger.info("rebuilding the source extract: %s", reason)
    directory.mkdir(parents=True, exist_ok=True)
    downloads = tuple(download(url, directory / download_name(url), run) for url in urls)
    merge(downloads, merged, run)
    clip(merged, clipped, region, run)
    write_made_from(directory, urls, region)
    logger.info(
        "source extract rebuilt: %s (%.1f GiB) from %d regions, clipped to %s (%.1f GiB)",
        merged,
        merged.stat().st_size / 1024**3,
        len(downloads),
        clipped,
        clipped.stat().st_size / 1024**3,
    )
    return SourceExtract(merged=merged, clipped=clipped, downloads=downloads, refreshed=True)
