#!/usr/bin/env python3
"""Download the region's static GTFS feeds.

The beta's worker runs this for each feed (core.transit_refresh); it also runs by hand on a PC.

TRANSIT-ASSIST. One zip per feed in src/core/transitdata/systems.json (WMATA Metro and Metrobus,
MDOT MTA, VRE, the region's bus agencies, Pittsburgh Regional Transit and the rest; a zip several
systems share is fetched once; docs/SOURCES.md has each one's bike rule and page). WMATA's feeds
need a developer key (WMATA Transit Data Terms of Use,
<https://developer.wmata.com/license>; register at <https://developer.wmata.com/signup/>): it is
read from the environment variable the system names (`WMATA_API_KEY`) and sent only as WMATA's
`api_key` request header, never to another host by a redirect; it is never printed, logged or
written. The other feeds need none. A feed marked `by_hand` (NJ TRANSIT's) is never fetched: save
it in a browser and put it in the folder yourself (docs/OPERATIONS.md, "Files saved by hand").

    export WMATA_API_KEY=...   # in the shell, from the operator's own records
    python3 scripts/fetch_transit_gtfs.py --out-dir ~/rmdata/transit

writes each system's zip under the name systems.json gives it, and a README beside them with
the URL, size, sha256 and retrieval time of each. Then `scripts/build_transit_schedule.py`
compacts them into the file the API reads (docs/OPERATIONS.md, "Transit schedule"). The zips
are the agencies' data: they are never committed (LeeTran's seed is the one exception).

Standard library only, so it runs on the host without the virtualenv.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

SYSTEMS = Path(__file__).resolve().parents[1] / "src" / "core" / "transitdata" / "systems.json"
USER_AGENT = "RouteMaker-data-fetch/1.0 (bike route planner)"
RETRIES = 3
REQUIRED = {"stops.txt", "trips.txt", "stop_times.txt", "routes.txt"}
# The most one feed may weigh: the largest measured is 20 MB (2026-12-23), and Metrobus' is not
# known.
MAX_BYTES = 100_000_000


class Refused(RuntimeError):
    """An answer not taken, and not worth asking for again."""


class _SameHostOnly(urllib.request.HTTPRedirectHandler):
    """For a request with a key in its headers: urllib sends them on wherever it is redirected."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        was, to = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if (was.scheme, was.netloc) != (to.scheme, to.netloc):
            raise Refused("a redirect to another host was refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request: urllib.request.Request, keyed: bool):
    if keyed:
        return urllib.request.build_opener(_SameHostOnly).open(request, timeout=300)
    return urllib.request.urlopen(request, timeout=300)  # noqa: S310 - fixed https URLs


def fetch(url: str, headers: dict[str, str]) -> bytes:
    """The feed at `url`. `headers` hold its key, if it needs one."""
    last = "no answer"
    for attempt in range(RETRIES):
        try:
            request = urllib.request.Request(url, headers={**headers, "User-Agent": USER_AGENT})
            with _open(request, bool(headers)) as response:
                body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise Refused(f"it is over {MAX_BYTES // 1_000_000} MB")
            return body
        except Refused as error:
            last = str(error)
            break
        except urllib.error.HTTPError as error:
            # The status only: it tells a rejected key (401, 403) from an outage (5xx).
            last = f"HTTP {error.code}"
            if 400 <= error.code < 500 and error.code != 429:
                break  # asking again gets the same refusal
        except Exception as error:  # noqa: BLE001 - retried, then raised
            last = type(error).__name__  # the error text could echo a header
        if attempt + 1 < RETRIES:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def main(argv: list[str] | None = None) -> int:
    systems = json.loads(SYSTEMS.read_text())["systems"]
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--only",
        choices=sorted(s["id"] for s in systems),
        action="append",
        help="fetch only this system (repeatable)",
    )
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Transit static GTFS",
        "",
        "| System | File | URL | Bytes | sha256 | Retrieved (UTC) |",
        "|---|---|---|---|---|---|",
    ]
    # The README's rows from earlier runs, by file: a feed not fetched this time (--only, a
    # failure) keeps the row that describes the zip still on disk.
    rows = readme_rows(args.out_dir / "README.md")
    failed = 0
    # One agency's zip can hold several systems (PRT's buses, light rail and inclines): it is
    # fetched once.
    asked: set[str] = set()
    for system in systems:
        if args.only and system["id"] not in args.only:
            continue
        feed = system["feed"]
        if feed["file"] in asked:
            continue
        asked.add(feed["file"])
        if feed.get("by_hand"):
            print(f"{feed['file']}: saved by hand, never fetched (docs/OPERATIONS.md)")
            continue
        headers = {}
        if feed.get("key_env"):
            key = os.environ.get(feed["key_env"], "").strip()
            if not key:
                print(
                    f"{system['id']}: set {feed['key_env']} in the shell first; skipped",
                    file=sys.stderr,
                )
                failed += 1
                continue
            headers[feed["key_header"]] = key
        try:
            body = fetch(feed["url"], headers)
        except RuntimeError as error:
            print(f"{system['id']}: {error}", file=sys.stderr)
            failed += 1
            continue
        target = args.out_dir / feed["file"]
        # Written beside the last good zip and checked there; only a zip that passes replaces
        # it, so an error page or a truncated body never takes its place (review pipeline-2).
        part = target.with_name(target.name + ".part")
        part.write_bytes(body)
        try:
            with zipfile.ZipFile(part) as found:
                # By last name: a zip may hold its files in a folder (the Staten Island Ferry).
                missing = REQUIRED - {n.rpartition("/")[2] for n in found.namelist()}
        except zipfile.BadZipFile:
            missing = None
        if missing is None or missing:
            part.unlink()
            kept = "; the last good copy is kept" if target.exists() else ""
            why = "not a zip (an error page?)" if missing is None else f"missing {sorted(missing)}"
            print(f"{feed['file']}: {why}{kept}; try again", file=sys.stderr)
            failed += 1
            continue
        os.replace(part, target)
        digest = hashlib.sha256(body).hexdigest()
        when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        rows[feed["file"]] = (
            f"| {system['name']} | `{feed['file']}` | {feed['url']} | {len(body):,}"
            f" | `{digest}` | {when} |"
        )
        print(f"{feed['file']}: {len(body):,} bytes, sha256 {digest}")
    order = list(dict.fromkeys(s["feed"]["file"] for s in systems))
    for file in sorted(rows, key=lambda f: (order.index(f) if f in order else len(order), f)):
        if (args.out_dir / file).exists():
            lines.append(rows[file])
    lines += [
        "",
        "Terms: docs/SOURCES.md, one entry per system. The agencies' data: kept on this host,",
        "never committed or published as a dataset.",
        "",
    ]
    (args.out_dir / "README.md").write_text("\n".join(lines))
    return 3 if failed else 0


def readme_rows(path: Path) -> dict[str, str]:
    """The table rows of an earlier README, by the file each names."""
    try:
        text = path.read_text()
    except OSError:
        return {}
    found = {}
    for line in text.splitlines():
        match = re.match(r"^\| [^|]* \| `([^`]+)` \|", line)
        if match:
            found[match.group(1)] = line
    return found


if __name__ == "__main__":
    sys.exit(main())
