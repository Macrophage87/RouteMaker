#!/usr/bin/env python3
"""Download one state's traffic figures from FHWA's HPMS, once, and record where they came from.

The Highway Performance Monitoring System 2024 (data.transportation.gov, dataset 42um-tgh5, a
U.S. government work in the public domain): each road section that has a daily traffic figure
(`aadt`), with the few fields `routemaker.hpms` reads. Pages the dataset in a fixed order (or,
with `--by-county`, asks for one county at a time), refuses a short download and a second one,
and writes `hpms-<state>.jsonl.gz` (one section a line, as the service returned it) with a
README holding the source, the license as the dataset states it, the time, the count and the
sha256.

    python scripts/fetch_hpms.py --state PA --bbox=-81.0,39.3,-78.3,41.2 --out-dir ~/rmdata/datasets

`--bbox` keeps only the sections touching the box; `--slug` names a second box of one state.
`--by-county` is for a state whose ordered pages time out (Pennsylvania, 2026-12-24: even a
100-row page with `$order` timed out on every try): no order and no paging, one request per county
(two at a time) and one for the sections with no county, each checked for its state and county.
Standard library only.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fetch_agency_layer import parse_bbox  # noqa: E402

from pipeline.chunks import STATE_FIPS  # noqa: E402
from routemaker import hpms  # noqa: E402

BASE = "https://data.transportation.gov"
PAGE = 20_000
RETRIES = 4
TIMEOUT = 180
# --by-county: one county's sections in one answer (Pennsylvania's biggest county, Allegheny,
# is well under this), a longer wait since the server reads the whole county first, two at once.
COUNTY_LIMIT = 1_000_000
COUNTY_TIMEOUT = 240
COUNTY_WORKERS = 2
# When the service will not list a state's counties: FIPS county codes are odd (Pennsylvania's
# run 1 to 133). A state with even codes (Virginia's cities) is then short, and the count
# check refuses it.
ODD_COUNTIES = tuple(str(n) for n in range(1, 200, 2))
USER_AGENT = "RouteMaker-data-fetch/1.0 (bike route planner)"


def _get(
    url: str,
    params: dict[str, str] | None = None,
    *,
    timeout: float = TIMEOUT,
    tries: int = RETRIES,
):
    full = f"{url}?{urllib.parse.urlencode(params)}" if params else url
    last: Exception | None = None
    for attempt in range(tries):
        try:
            request = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except Exception as error:  # noqa: BLE001 - retried, then raised
            last = error
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}: {last}")


def where(state: str, bbox: tuple[float, float, float, float] | None) -> str:
    text = f"stateid='{STATE_FIPS[state]}' and aadt > 0"
    if bbox:
        west, south, east, north = bbox
        ring = ((west, south), (east, south), (east, north), (west, north), (west, south))
        text += f" and intersects(line, 'POLYGON(({', '.join(f'{x} {y}' for x, y in ring)}))')"
    return text


def counties(resource: str, chosen: str) -> tuple[str, ...]:
    """The state's county codes as the service groups them, or ODD_COUNTIES if it will not.

    Tried live 2026-12-24 on Pennsylvania: answered in 34 s, while ordered pages timed out."""
    try:
        groups = _get(
            resource,
            {"$select": "county_id, count(*) as n", "$where": chosen, "$group": "county_id"},
            timeout=COUNTY_TIMEOUT,
            tries=2,
        )
    except RuntimeError as error:
        print(f"could not list the counties ({error}); asking for odd codes 1 to 199", flush=True)
        return ODD_COUNTIES
    found = sorted(
        (str(g["county_id"]) for g in groups if g.get("county_id") not in (None, "")),
        key=lambda c: (len(c), c),
    )
    return tuple(found) or ODD_COUNTIES


def county_sections(resource: str, chosen: str, state: str, county: str | None) -> list[dict]:
    """One county's sections (None: those with no county), checked for state and county."""
    clause = " and county_id is null" if county is None else f" and county_id='{county}'"
    rows = _get(
        resource,
        {"$select": ",".join(hpms.FIELDS), "$where": chosen + clause, "$limit": str(COUNTY_LIMIT)},
        timeout=COUNTY_TIMEOUT,
    )
    name = "no county" if county is None else f"county {county}"
    if len(rows) >= COUNTY_LIMIT:
        raise RuntimeError(f"{name}: {len(rows):,} sections, the limit; it may hold more")
    fips = str(STATE_FIPS[state])
    for row in rows:
        got = row.get("county_id")
        if str(row.get("stateid")) != fips or (None if got is None else str(got)) != county:
            raise RuntimeError(
                f"{name}: a section of state {row.get('stateid')}, county {row.get('county_id')}"
            )
    return rows


def by_county(resource: str, chosen: str, state: str):
    """Every section of the state, a county at a time, then those with no county."""
    codes: list[str | None] = [*counties(resource, chosen), None]
    pool = ThreadPoolExecutor(COUNTY_WORKERS)
    try:
        yield from pool.map(lambda c: county_sections(resource, chosen, state, c), codes)
    finally:
        # A failed county stops the rest rather than downloading them for nothing.
        pool.shutdown(wait=False, cancel_futures=True)


def ordered(resource: str, chosen: str, expected: int, page_size: int):
    written = 0
    while written < expected:
        page = _get(
            resource,
            {
                "$select": ",".join(hpms.FIELDS),
                "$where": chosen,
                "$order": ":id",
                "$limit": str(page_size),
                "$offset": str(written),
            },
        )
        if not page:
            return
        written += len(page)
        yield page


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--state", required=True, choices=sorted(STATE_FIPS))
    parser.add_argument("--bbox", type=parse_bbox, default=None, help="west,south,east,north")
    parser.add_argument("--slug", default=None, help="the folder and file name [hpms-<state>]")
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument(
        "--by-county",
        action="store_true",
        help="one request per county, unordered, for a state whose ordered pages time out",
    )
    # A test points it at a local server.
    parser.add_argument("--base", default=BASE, help=argparse.SUPPRESS)
    parser.add_argument("--page", type=int, default=PAGE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    slug = args.slug or f"hpms-{args.state.lower()}"
    directory = args.out_dir / slug
    target = directory / f"{slug}.jsonl.gz"
    if target.exists():
        print(f"{target} exists: already downloaded once", file=sys.stderr)
        return 2
    directory.mkdir(parents=True, exist_ok=True)

    meta = _get(f"{args.base}/api/views/{hpms.DATASET}.json")
    resource = f"{args.base}/resource/{hpms.DATASET}.json"
    chosen = where(args.state, args.bbox)
    expected = int(_get(resource, {"$select": "count(*) as n", "$where": chosen})[0]["n"])
    retrieved = datetime.now(UTC)
    if not expected:
        print(f"no section with a figure for {args.state} there; not stored", file=sys.stderr)
        return 3

    temp = target.with_suffix(".part")
    written = 0
    pages = (
        by_county(resource, chosen, args.state)
        if args.by_county
        else ordered(resource, chosen, expected, args.page)
    )
    try:
        with gzip.open(temp, "wt", encoding="utf-8") as out:
            for page in pages:
                for section in page:
                    out.write(json.dumps(section, separators=(",", ":")) + "\n")
                written += len(page)
                print(f"{written:,} of {expected:,}", flush=True)
    except RuntimeError as error:
        print(f"{temp}: {error}; not stored", file=sys.stderr)
        return 3
    if written != expected:
        # Never stored under the real name: a rerun would refuse it as already downloaded.
        print(
            f"{temp}: {written} sections, but the service reported {expected}; not stored",
            file=sys.stderr,
        )
        return 3
    temp.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    stated = meta.get("license") or {}
    license_line = f"{stated.get('name') or '(none stated)'} (`{meta.get('licenseId')}`)"
    if stated.get("termsLink"):
        license_line += f", <{stated['termsLink']}>"
    how = "one request per county and one for no county" if args.by_county else "ordered by `:id`"
    (directory / "README.md").write_text(
        f"""# {meta.get("name") or slug}

| | |
| --- | --- |
| Stored file | `{target.name}` ({target.stat().st_size:,} bytes) |
| sha256 | `{digest}` |
| Retrieved (UTC) | {retrieved:%Y-%m-%d %H:%M:%S} |
| Source | <{BASE}/d/{hpms.DATASET}> |
| Query | `$where={chosen}`, {how}, fields {", ".join(hpms.FIELDS)} |
| Sections | {written:,} stored; the service reported {expected:,} |
| Publisher | {meta.get("attribution") or "(none stated)"} |
| License | {license_line} |

The sections are as the service returned them, one a line, not edited.
""",
        encoding="utf-8",
    )
    print(f"{target}: {written} sections, sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
