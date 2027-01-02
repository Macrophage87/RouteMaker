#!/usr/bin/env python3
"""A map's open data release, archived on Zenodo with a DOI (the owner, 2026-12-31: "having each
upcoming data release automatically port to that, with a DOI attached"; then, once figshare turned
out to have no ODbL, "we can go with Zenodo").

    zenodo_release.py publish BUILD RELEASE_URL [--draft]
    zenodo_release.py check

publish  copies every file of the GitHub release at RELEASE_URL to Zenodo, streamed (never on disk
         or whole in memory), publishes it, adds the DOI to the GitHub release's text, and appends
         "BUILD RECORD DOI" to $RM_STATE/zenodo/published. Every release is a new version of one
         Zenodo record, so each has its own DOI and one more DOI always means the newest; a map
         older than the newest one published is refused.
         A published DOI cannot be taken back. --draft stops before publishing and prints the
         draft's address; the next publish carries on with that draft.
check    says whether the stored token works. Writes nothing.

Started by scripts/beta/auto-release.sh (data_doi), detached, once a data release is on GitHub. A
run that stopped part-way is carried on by the next: $RM_STATE/zenodo/draft holds "BUILD ID" of the
draft being filled, and $RM_STATE/zenodo/copied the files that reached it whole, which are not sent
again. Each file gets a few tries: a dropped connection is likely in gigabytes. Any failure writes
"BUILD TIME" to $RM_STATE/zenodo/failed; the pass tells the
owner and tries again a day later. One run at a time (flock on $RM_STATE/zenodo/lock).

The tokens are files, never printed and never on a command line: $RM_STATE/zenodo/token (scopes
deposit:write and deposit:actions; docs/BETA-RUNBOOK.md, "Map releases") and data-release.sh's
$RM_STATE/github/data-release-token. Standard library only: it runs on the beta's own Python.
"""

from __future__ import annotations

import fcntl
import hashlib
import html
import http.client
import json
import os
import re
import signal
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ZENODO = os.environ.get("RM_ZENODO_API", "https://zenodo.org/api").rstrip("/")
GITHUB = os.environ.get("RM_GITHUB_API", "https://api.github.com").rstrip("/")
REPO = os.environ.get("RM_GITHUB_REPO", "Macrophage87/RouteMaker")
AGENT = "RouteMaker-data-release/1.0 (+https://github.com/Macrophage87/RouteMaker)"
# Zenodo's limits for one record (support.zenodo.org, read 2026-12-31).
MAX_FILES = 100
MAX_BYTES = 50 * 10**9
# Seconds waited before each further try of a file (our default, unmeasured).
WAITS = [int(wait) for wait in os.environ.get("RM_ZENODO_WAITS", "30 120 300").split()]
# The owner, 2026-12-31: "cite my own name", "add Routemaker Contributors too". Family name first,
# as Zenodo asks.
CREATORS = [{"name": "Cieply, Stephen"}, {"name": "RouteMaker contributors"}]
KEYWORDS = ["bicycling", "level of traffic stress", "bike network", "OpenStreetMap", "GIS"]


class Failed(Exception):
    """A failure said in words; the run stops."""


class Again(Failed):
    """A failure that another try may cure."""


class SameHostAuth(urllib.request.HTTPRedirectHandler):
    """Never carries a token to another host (GitHub's file downloads redirect)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and new.host != req.host:
            new.remove_header("Authorization")
        return new


OPEN = urllib.request.build_opener(SameHostAuth).open


def words_of(error: urllib.error.HTTPError) -> str:
    """What a refusal says, or nothing when its connection drops too."""
    try:
        return error.read(2000).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        return ""


def call(method: str, url: str, token: str, body=None, timeout: int = 120) -> dict | list:
    """One JSON request. A refusal is a Failed with the server's own words."""
    headers = {"User-Agent": AGENT, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with OPEN(request, timeout=timeout) as answer:
            text = answer.read()
    except urllib.error.HTTPError as error:
        failed = Failed(f"{method} {url} answered {error.code}: {words_of(error)}")
        failed.code = error.code
        raise failed from None
    except (OSError, http.client.HTTPException) as error:
        raise Failed(f"{method} {url}: {error or type(error).__name__}") from None
    return json.loads(text) if text.strip() else {}


class Hashing:
    """A download read by the upload, its size and checksums counted on the way."""

    def __init__(self, source, whole: int) -> None:
        self.source, self.whole, self.size = source, whole, 0
        self.md5, self.sha256 = hashlib.md5(usedforsecurity=False), hashlib.sha256()

    def read(self, size: int = -1) -> bytes:
        part = self.source.read(size)
        # Ended early: said now, or Zenodo waits for the rest until the upload times out.
        if not part and self.size < self.whole:
            raise Again(f"GitHub's download stopped at {self.size:,} of {self.whole:,} bytes")
        self.size += len(part)
        self.md5.update(part)
        self.sha256.update(part)
        return part


def copy_file(asset: dict, bucket: str, token: str) -> str:
    """One release file from GitHub to the draft, checked against both sides' checksums. Its MD5."""
    name = asset["name"]
    try:
        get = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": AGENT})
        with OPEN(get, timeout=300) as source:
            body = Hashing(source, asset["size"])
            put = urllib.request.Request(
                f"{bucket}/{urllib.parse.quote(name)}",
                data=body,
                method="PUT",
                headers={
                    "User-Agent": AGENT,
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(asset["size"]),
                },
            )
            with OPEN(put, timeout=1800) as answer:
                kept = json.loads(answer.read())
    except urllib.error.HTTPError as error:
        kind = Again if error.code in (408, 429) or error.code >= 500 else Failed
        raise kind(f"copying {name} answered {error.code}: {words_of(error)}") from None
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise Again(f"copying {name}: {error or type(error).__name__}") from None
    digest = asset.get("digest") or ""
    if body.size != asset["size"] or (
        digest.startswith("sha256:") and digest != f"sha256:{body.sha256.hexdigest()}"
    ):
        raise Again(f"{name} did not arrive whole from GitHub")
    if kept.get("checksum") != f"md5:{body.md5.hexdigest()}":
        raise Again(f"Zenodo's copy of {name} differs from GitHub's")
    return body.md5.hexdigest()


def copy_with_tries(asset: dict, bucket: str, token: str) -> str:
    for wait in WAITS:
        try:
            return copy_file(asset, bucket, token)
        except Again as error:
            say(f"{error}; trying again in {wait} s")
            time.sleep(wait)
    return copy_file(asset, bucket, token)


def metadata(build: str, release: dict) -> dict:
    day = f"{build[:4]}-{build[4:6]}-{build[6:8]}"
    # The README's first paragraph, which data-release.sh puts in the release's text.
    body = (release.get("body") or "").replace("\r\n", "\n")
    found = re.search(r"(?ms)^# RouteMaker open data[^\n]*\n+(.+?)\n\s*\n", body)
    about = found[1] if found else "Traffic stress (LTS) ratings and bike facilities."
    about = " ".join(about.split())
    url = html.escape(release["html_url"])
    sources = "README.md in each data zip credits every source."
    if any(asset["name"].endswith("-sources.csv") for asset in release["assets"]):
        sources = "sources.csv links every source, including those we may not pass on."
    models = ""
    if any("rating-models" in asset["name"] for asset in release["assets"]):
        models = " The rating-models zip is under the MIT license."
    return {
        "upload_type": "dataset",
        "title": f"RouteMaker data, map of {day}",
        "version": build,
        "publication_date": release["published_at"][:10],
        "creators": CREATORS,
        "description": (
            f"<p>{html.escape(about)}</p>"
            f'<p>Release notes and the same files: <a href="{url}">{url}</a></p>'
            "<p>License: ODbL 1.0. Contains information from OpenStreetMap, © OpenStreetMap "
            f"contributors. {sources}{models}</p>"
        ),
        "access_right": "open",
        "license": "odbl-1.0",
        "keywords": KEYWORDS,
        "related_identifiers": [
            {"identifier": release["html_url"], "relation": "isIdenticalTo"},
            {
                "identifier": "https://github.com/Macrophage87/RouteMaker",
                "relation": "isSupplementTo",
            },
        ],
    }


class Run:
    def __init__(self, state: Path) -> None:
        self.dir = state / "zenodo"
        self.token = self.secret(self.dir / "token", "Zenodo")
        self.github = state / "github" / "data-release-token"
        self.api = f"{ZENODO}/deposit/depositions"

    @staticmethod
    def secret(path: Path, whose: str) -> str:
        try:
            token = path.read_text().strip()
        except FileNotFoundError:
            token = ""
        if not token:
            raise Failed(f"no {whose} token at {path}")
        return token

    def lines(self, name: str) -> list[list[str]]:
        path = self.dir / name
        return [line.split() for line in path.read_text().splitlines()] if path.exists() else []

    def draft(self, build: str) -> dict:
        """The deposit to fill: the one a stopped run left, a new version, or the first ever."""
        for left_build, left in self.lines("draft"):
            try:
                deposit = call("GET", f"{self.api}/{left}", self.token)
            except Failed as error:
                if getattr(error, "code", 0) not in (404, 410):
                    raise
                continue  # deleted on Zenodo by hand
            # Published, and stopped before it was recorded. Forgetting it would publish it twice.
            if deposit["submitted"] and left_build != build:
                raise Failed(
                    f"{left_build} is on Zenodo but not recorded: run publish for it first"
                )
            self.keep_draft(build, deposit["id"])
            return deposit
        published = self.lines("published")
        if published:
            old = call(
                "POST", f"{self.api}/{published[-1][1]}/actions/newversion", self.token, timeout=600
            )
            number = int(old["links"]["latest_draft"].rstrip("/").rsplit("/", 1)[1])
            self.keep_draft(build, number)
            return call("GET", f"{self.api}/{number}", self.token)
        deposit = call("POST", self.api, self.token, {})
        self.keep_draft(build, deposit["id"])
        return deposit

    def keep_draft(self, build: str, number: int) -> None:
        (self.dir / "draft").write_text(f"{build} {number}\n")

    def publish(self, build: str, url: str, draft_only: bool) -> None:
        if any(row[0] == build for row in self.lines("published")):
            say(f"{build} already has its DOI")
            return
        newest = max((row[0] for row in self.lines("published")), default="")
        if build < newest:
            raise Failed(
                f"{newest} has its DOI already: an older map would become the newest version"
            )
        day = f"{build[:4]}-{build[4:6]}-{build[6:8]}"
        tag = url.removeprefix(f"https://github.com/{REPO}/releases/tag/")
        if tag not in (f"data-{day}", f"data-{build}"):
            raise Failed(f"not the data release of {build}: {url}")
        github = self.secret(self.github, "GitHub")
        at = f"{GITHUB}/repos/{REPO}/releases"
        release = call("GET", f"{at}/tags/{tag}", github)
        named = re.search(r"\d{8}T\d{6}Z", release.get("name") or "")
        if named and named[0] != build:
            raise Failed(f"{url} is the data of {named[0]}, not {build}")
        assets = release["assets"]
        size = sum(asset["size"] for asset in assets)
        if not assets or any(asset.get("state", "uploaded") != "uploaded" for asset in assets):
            raise Failed(f"{url} has no files, or one half uploaded")
        if len(assets) > MAX_FILES or size > MAX_BYTES:
            raise Failed(
                f"{len(assets)} files, {size / 1e9:.1f} GB: Zenodo takes {MAX_FILES} files and "
                f"{MAX_BYTES // 10**9} GB a record"
            )

        deposit = self.draft(build)
        number = deposit["id"]
        if not deposit["submitted"]:
            # A new version starts with the last one's files, a stopped run's with some of its own:
            # those this release's files went into whole stay, the rest go.
            whole = {tuple(row) for row in self.lines("copied")}
            digests = {asset["name"]: asset.get("digest") for asset in assets}
            kept = {}
            for old in call("GET", f"{self.api}/{number}/files", self.token):
                name, md5 = old["filename"], (old.get("checksum") or "").removeprefix("md5:")
                if (str(number), str(digests.get(name)), md5, name) in whole:
                    kept[name] = md5
                else:
                    call("DELETE", f"{self.api}/{number}/files/{old['id']}", self.token)
            for asset in assets:
                name, digest = asset["name"], asset.get("digest")
                if name in kept:
                    say(f"already there: {name}")
                    continue
                say(f"copying {name}")
                md5 = kept[name] = copy_with_tries(asset, deposit["links"]["bucket"], self.token)
                if digest:
                    with (self.dir / "copied").open("a") as record:
                        record.write(f"{number} {digest} {md5} {name}\n")
            # Looked at once more, as what is published can't be taken back.
            held = call("GET", f"{self.api}/{number}/files", self.token)
            if {f["filename"]: f["checksum"].removeprefix("md5:") for f in held} != kept:
                raise Failed("the draft on Zenodo does not hold exactly this release's files")
            deposit = call(
                "PUT", f"{self.api}/{number}", self.token, {"metadata": metadata(build, release)}
            )
            if draft_only:
                say(f"draft, not published: {deposit['links']['html']}")
                return
            deposit = call("POST", f"{self.api}/{number}/actions/publish", self.token, timeout=600)
        doi = deposit["doi"]
        link = f"https://doi.org/{doi}"
        # Read again: the copy takes minutes, and the text may have been edited meanwhile.
        body = call("GET", f"{at}/{release['id']}", github).get("body") or ""
        if link not in body:
            text = f"{body.rstrip()}\n\nDOI, to cite this release: {link}\n"
            call("PATCH", f"{at}/{release['id']}", github, {"body": text})
        with (self.dir / "published").open("a") as record:
            record.write(f"{build} {number} {doi}\n")
        (self.dir / "draft").unlink()
        (self.dir / "copied").unlink(missing_ok=True)
        (self.dir / "failed").unlink(missing_ok=True)
        say(f"published: {link}")


def say(words: str) -> None:
    print(f"{time.strftime('%FT%TZ', time.gmtime())} zenodo: {words}", flush=True)


def main(args: list[str]) -> int:
    draft_only = "--draft" in args
    args = [arg for arg in args if arg != "--draft"]
    publish = len(args) == 3 and args[0] == "publish" and re.fullmatch(r"\d{8}T\d{6}Z", args[1])
    if not publish and args != ["check"]:
        print(__doc__, file=sys.stderr)
        return 2
    state = Path(os.environ.get("RM_STATE") or Path.home() / "routemaker-beta-state")
    folder = state / "zenodo"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not publish:
        try:
            call("GET", f"{ZENODO}/deposit/depositions?size=1", Run(state).token)
        except Failed as error:
            print(f"FAILED: {error}")
            return 1
        print("PASSED: Zenodo takes the token")
        return 0

    with (folder / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            say("another run is at work")
            return 0

        def stopped(*_) -> None:
            raise Failed("stopped by a signal")

        signal.signal(signal.SIGTERM, stopped)
        done = False
        try:
            Run(state).publish(args[1], args[2], draft_only)
            done = True
        except Failed as error:
            say(f"FAILED: {error}")
        finally:
            # An unexpected error too, so that it is told.
            if not done and not draft_only:
                (folder / "failed").write_text(f"{args[1]} {int(time.time())}\n")
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
