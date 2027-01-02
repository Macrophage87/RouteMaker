#!/usr/bin/env python3
"""Keeps a finished cloud build past the bucket's 14-day rule, by a copy inside S3.

  python3 scripts/cloud/keep_map.py [options] RUN_URL     keep that run's map
  python3 scripts/cloud/keep_map.py [options] --list      the kept maps, their size and cost

RUN_URL is s3://<bucket>/rebuild-checkpoints/transfer/<run>, any finished run still there. The
copy goes to s3://<bucket>/kept-maps/<run>/, which has the run's own layout and name, so
import-result.sh installs from that address as from RUN_URL (docs/OPERATIONS.md, "Keeping a map").
Run by hand, or by the box at the end of a run launched with --keep. Nothing is kept unasked.

Kept: out/ (what home installs, the after-build files and the reports), beta/ (the beta's bundle,
when it is whole), notes/, beta-go.txt and in/MANIFEST.txt (the areas, which the import reads).
Not kept: the inputs, the progress and the logs.

Storage class GLACIER_IR: it reads at once like any object, for $0.004 a GB-month against
STANDARD_IA's $0.0125. It bills 90 days at least (STANDARD_IA: 30) and $0.03 a GB read (against
$0.01). So it costs less from the first month for a map never read, and from the third for one read
once. (us-west-2, AWS's price list, read 2027-01-02.)

S3 makes the copy and nothing but the small lists comes here. `aws s3 sync` copies, in parts over
8 MB, so an object over 5 GB is no special case. Each copy's size and CRC64NVME, which S3 works
out from the bytes it stored, must be the source's; one that differs is copied once more. The
checksum lists go last, then KEPT.txt: a folder without KEPT.txt is unfinished. Run again, it
copies only what is missing or wrong, and once the run has expired it checks the kept copy
against KEPT.txt. It never deletes anything.

Options:
  --check         make the checks and say what would be kept; copy nothing
  --list          list the kept maps (the bucket: an s3://<bucket> argument, or CLOUD_BUCKET)
  --profile NAME  the AWS CLI profile [$CLOUD_PROFILE]
  --region R      the bucket's region [$CLOUD_BUCKET_REGION, AWS_REGION, AWS_DEFAULT_REGION or
                  us-west-2]
Environment (for tests): CLOUD_AWS [aws], CLOUD_KEEP_JOBS [8, the checksum questions at a time].
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KEPT = "kept-maps"
STORAGE = "GLACIER_IR"
GB_MONTH = 0.004  # dollars, GLACIER_IR in us-west-2
SMALL = 8 * 1024 * 1024  # read and compared whole where S3 holds no checksum of the source
SUMS = "SHA256SUMS"
HELP = 'docs/OPERATIONS.md, "Keeping a map"'


class Problem(Exception):
    """Why the map is not kept."""


class Tests:
    """The numbered checks, in the format of scripts/lib/script-format.sh."""

    def __init__(self, total: int) -> None:
        self.total, self.n, self.open = total, 0, ""

    def begin(self, what: str) -> None:
        self.n, self.open = self.n + 1, what

    def end(self, how: str = "PASS") -> None:
        if self.open:
            print(f"Test {self.n} of {self.total}: {self.open} ... {how}", flush=True)
            self.open = ""


def note(text: str) -> None:
    print(f"keep-map: {text}", flush=True)


class S3:
    def __init__(self, profile: str | None, region: str) -> None:
        self.base = [os.environ.get("CLOUD_AWS") or "aws", "--region", region]
        if profile:
            self.base += ["--profile", profile]

    def run(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([*self.base, *argv], capture_output=True, check=False)

    def must(self, what: str, *argv: str) -> bytes:
        done = self.run(*argv)
        if done.returncode:
            said = done.stderr.decode(errors="replace").strip().splitlines()
            raise Problem(f"{what}: {said[-1] if said else f'aws exited {done.returncode}'}")
        return done.stdout

    def listing(self, url: str) -> dict[str, int]:
        """Every object under the folder, by its path in it, and its size."""
        bucket, prefix = split(url + "/")
        out = self.must(
            f"cannot list {url}/",
            *("s3api", "list-objects-v2", "--bucket", bucket, "--prefix", prefix),
            *("--output", "json"),
        )
        found = json.loads(out or b"{}").get("Contents") or []
        return {o["Key"][len(prefix) :]: int(o["Size"]) for o in found if o["Key"] != prefix}

    def read(self, url: str) -> bytes:
        return self.must(f"cannot read {url}", "s3", "cp", url, "-", "--only-show-errors")

    def head(self, url: str) -> dict | None:
        bucket, key = split(url)
        done = self.run(
            *("s3api", "head-object", "--bucket", bucket, "--key", key),
            *("--checksum-mode", "ENABLED", "--output", "json"),
        )
        return json.loads(done.stdout) if done.returncode == 0 else None

    def copy(self, verb: str, source: str, target: str, *more: str) -> None:
        # --copy-props none: the source's tags are not read, which would need more permissions.
        self.must(
            f"could not copy {source} to {target}",
            *("s3", verb, source, target, "--storage-class", STORAGE, "--copy-props", "none"),
            *("--checksum-algorithm", "CRC64NVME", "--only-show-errors", *more),
        )


def split(url: str) -> tuple[str, str]:
    bucket, _, key = url.removeprefix("s3://").partition("/")
    return bucket, key


def fields(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def summed(text: str) -> set[str]:
    """The files a SHA256SUMS names."""
    return {line[66:] for line in text.splitlines() if re.match(r"[0-9a-f]{64} [ *]", line)}


class Keeper:
    def __init__(self, s3: S3, url: str) -> None:
        self.s3, self.url = s3, url
        bucket, _ = split(url)
        self.run = url.rsplit("/", 1)[1]
        self.to = f"s3://{bucket}/{KEPT}/{self.run}"
        self.files: dict[str, int] = {}  # what is kept, by its path in the run, and its size
        self.last: list[str] = []  # of those, what is copied last: the lists and manifests
        self.sources: dict[str, dict] = {}  # S3's word on each source
        self.crc: dict[str, str] = {}
        self.manifest = ""

    # --- what there is to keep ---
    def read_source(self) -> bool:
        """Whether the run is still whole in the bucket; what is kept of it, in self.files."""
        there = self.s3.listing(self.url)
        if "out/MANIFEST.txt" not in there or f"out/{SUMS}" not in there:
            return False
        parts = ["out"]
        if {"beta/MANIFEST.txt", f"beta/{SUMS}"} <= set(there):
            parts.append("beta")
        if f"notes/{SUMS}" in there:
            parts.append("notes")
        for part in parts:
            named = {f"{part}/{n}" for n in summed(self._text(f"{part}/{SUMS}"))}
            if part == "out" and not named:
                raise Problem(f"{self.url}/out/{SUMS} names no file")
            gone = sorted(named - set(there))
            if gone:
                raise Problem(
                    f"{self.url}/ lacks {gone[0]} (1 of {len(gone)}), which its {SUMS} names "
                    "(an unfinished upload, or the bucket's 14-day rule has begun on this run)"
                )
            self.files |= {k: size for k, size in there.items() if k.startswith(part + "/")}
        if "in/MANIFEST.txt" not in there:
            raise Problem(f"{self.url}/in/MANIFEST.txt is gone, and the import reads it")
        for name in ("in/MANIFEST.txt", "beta-go.txt"):
            if name in there:
                self.files[name] = there[name]
        # import-result.sh takes out/SHA256SUMS and beta/MANIFEST.txt for a finished upload.
        order = ["beta-go.txt", "out/MANIFEST.txt", "notes/notes.done", f"notes/{SUMS}"]
        order += [f"beta/{SUMS}", "beta/MANIFEST.txt", f"out/{SUMS}"]
        self.last = [name for name in order if name in self.files]
        self.manifest = self._text("out/MANIFEST.txt")
        self.read_checksums()
        return True

    def read_checksums(self) -> None:
        """S3's size and checksum of every source, or why its copy could not be checked."""
        with ThreadPoolExecutor(int(os.environ.get("CLOUD_KEEP_JOBS") or 8)) as pool:
            heads = pool.map(lambda name: self.s3.head(f"{self.url}/{name}"), self.files)
            self.sources = dict(zip(self.files, heads, strict=True))
        for name, head in self.sources.items():
            if head is None:
                raise Problem(f"{name}: the source cannot be read")
            if head["ContentLength"] > SMALL and not head.get("ChecksumCRC64NVME"):
                raise Problem(
                    f"{name}: S3 holds no CRC64NVME for the source, so a copy could not be checked"
                )

    def _text(self, name: str) -> str:
        return self.s3.read(f"{self.url}/{name}").decode()

    def parts(self) -> list[str]:
        return [
            p for p in ("out", "beta", "notes") if any(k.startswith(p + "/") for k in self.files)
        ]

    def read_kept(self) -> tuple[dict[str, int], str]:
        """What is under the kept folder now, and its KEPT.txt ('' while unfinished)."""
        there = self.s3.listing(self.to)
        kept = self.s3.read(f"{self.to}/KEPT.txt").decode() if "KEPT.txt" in there else ""
        return there, kept

    def same_build(self, there: dict[str, int], kept: str) -> None:
        """Refuses a folder that holds another build, or files this run does not have."""
        build = fields(self.manifest).get("build")
        other = fields(kept).get("build")
        if not other and "out/MANIFEST.txt" in there:
            other = fields(self.s3.read(f"{self.to}/out/MANIFEST.txt").decode()).get("build")
        if other and other != build:
            raise Problem(
                f"{self.to}/ holds build {other}, not this run's {build}. To keep this one, delete "
                "that folder in the S3 console first"
            )
        strange = sorted(set(there) - set(self.files) - {"KEPT.txt"})
        if strange:
            raise Problem(
                f"{self.to}/ holds {strange[0]} (1 of {len(strange)}), which this run does not "
                "have; delete that folder in the S3 console, then run this again"
            )

    # --- the copy ---
    def check(self, name: str) -> tuple[str, str]:
        """(name, what is wrong with its copy: '' when it is the source's)."""
        ours, copy = self.sources[name], self.s3.head(f"{self.to}/{name}")
        if copy is None:
            return name, "it is not there"
        if copy["ContentLength"] != ours["ContentLength"]:
            return name, f"{copy['ContentLength']} bytes, not {ours['ContentLength']}"
        want, got = ours.get("ChecksumCRC64NVME"), copy.get("ChecksumCRC64NVME")
        if not got:
            return name, "S3 holds no CRC64NVME for the copy"
        if want:
            if got != want:
                return name, f"its checksum is {got}, not {want}"
        elif self.s3.read(f"{self.url}/{name}") != self.s3.read(f"{self.to}/{name}"):
            return name, "its bytes differ"
        self.crc[name] = got
        return name, ""

    def check_all(self, names: list[str]) -> dict[str, str]:
        with ThreadPoolExecutor(int(os.environ.get("CLOUD_KEEP_JOBS") or 8)) as pool:
            return {name: why for name, why in pool.map(self.check, names) if why}

    def settle(self, names: list[str]) -> None:
        """Each of these copied where its copy is missing or wrong, twice at most."""
        for final in (False, False, True):
            wrong = self.check_all(names)
            for name, why in wrong.items():
                if final:
                    raise Problem(
                        f"the copy of {name} is not the original ({why}), twice. Run this again"
                    )
                if why != "it is not there":
                    note(f"copying {name} again: {why}")
                self.s3.copy("cp", f"{self.url}/{name}", f"{self.to}/{name}")
            names = list(wrong)
            if not names:
                return

    def keep(self) -> None:
        for part in self.parts():
            note(f"copying {part}/ inside S3")
            source, target = f"{self.url}/{part}/", f"{self.to}/{part}/"
            excludes = [
                x for name in ("MANIFEST.txt", SUMS, "notes.done") for x in ("--exclude", name)
            ]
            self.s3.copy("sync", source, target, *excludes)
        bulk = [name for name in self.files if name not in self.last]
        note(f"checking {len(bulk)} copies (size and checksum)")
        self.settle(bulk)
        for name in self.last:
            self.settle([name])
        facts = fields(self.manifest)
        areas = fields(self._text("in/MANIFEST.txt")).get("areas", "dc-baltimore")
        lines = [
            f"run={self.run}",
            f"build={facts.get('build', '')}",
            f"commit={facts.get('commit', '')}",
            f"areas={areas}",
            f"kept_at={time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}",
            f"from={self.url}",
            f"parts={' '.join(self.parts())}",
            f"bytes={sum(self.files.values())}",
        ]
        # One line a file: its size, S3's checksum of it, and its path (which may hold spaces).
        lines += [f"{self.files[n]}\t{self.crc[n]}\t{n}" for n in sorted(self.files)]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "KEPT.txt"
            path.write_text("\n".join(lines) + "\n")
            self.s3.must(
                "could not write KEPT.txt",
                *("s3", "cp", str(path), f"{self.to}/KEPT.txt", "--only-show-errors"),
            )

    def check_kept(self, kept: str) -> int:
        """The kept copy against its own KEPT.txt, once the run has expired: its bytes."""
        entries = [line.split("\t", 2) for line in kept.splitlines() if line.count("\t") >= 2]
        if not entries:
            raise Problem(f"{self.to}/KEPT.txt names no file")

        def wrong(entry: list[str]) -> str:
            size, crc, name = entry
            head = self.s3.head(f"{self.to}/{name}")
            same = (
                head and head["ContentLength"] == int(size) and head.get("ChecksumCRC64NVME") == crc
            )
            return "" if same else name

        with ThreadPoolExecutor(int(os.environ.get("CLOUD_KEEP_JOBS") or 8)) as pool:
            bad = [name for name in pool.map(wrong, entries) if name]
        if bad:
            raise Problem(f"{self.to}/ no longer matches its KEPT.txt: {bad[0]} (of {len(bad)})")
        return sum(int(size) for size, _, _ in entries)


def cost(size: int) -> str:
    gb = size / 1024**3
    return f"{gb:.1f} GB, about ${gb * GB_MONTH:.2f} a month"


def list_kept(s3: S3, bucket: str) -> int:
    out = s3.run("s3", "ls", f"s3://{bucket}/{KEPT}/")
    if out.returncode not in (0, 1):
        raise Problem(f"cannot list s3://{bucket}/{KEPT}/: signed in? the permissions in {HELP}?")
    runs = re.findall(r"^ *PRE ([^/\n]+)/$", out.stdout.decode(), re.M)
    for run in runs:
        url = f"s3://{bucket}/{KEPT}/{run}"
        done = s3.run("s3", "cp", f"{url}/KEPT.txt", "-", "--only-show-errors")
        if done.returncode:
            print(f"{url}  UNFINISHED: keep it again")
            continue
        f = fields(done.stdout.decode())
        print(
            f"{url}  build {f['build']}, {f['areas']}, kept {f['kept_at'][:8]} ({f['parts']}), "
            f"{cost(int(f['bytes']))}"
        )
    if not runs:
        print("no map is kept")
    return 0


def keep(s3: S3, url: str, only_check: bool) -> str:
    """Keeps the run's map, or only checks it; the last line's words."""
    keeper = Keeper(s3, url)
    tests = Tests(2 if only_check else 3)
    try:
        tests.begin(f"the finished map in {url}/ is whole, each file with a checksum")
        try:
            whole, why = keeper.read_source(), "it has no finished result"
        except Problem as e:
            whole, why = False, str(e)
        there, kept = keeper.read_kept()
        if not whole:
            if not kept:
                raise Problem(f"{why}; nothing to keep")
            tests.end(f"SKIPPED ({why})")
            tests.begin(f"the copy kept before, in {keeper.to}/, still matches its KEPT.txt")
            size = keeper.check_kept(kept)
            tests.end()
            return f"kept already, {cost(size)}: {keeper.to}"
        tests.end()
        if "beta" not in keeper.parts():
            note("WARNING: this run has no finished bundle for the beta server; kept without one")
        tests.begin(f"{keeper.to}/ holds no other map")
        keeper.same_build(there, kept)
        tests.end()
        size = sum(keeper.files.values())
        if only_check:
            return f"{len(keeper.files)} files to keep, {cost(size)}; nothing was copied"
        # The smallest file first: a missing permission shows before the gigabytes.
        tests.begin("the sign-in may write there")
        try:
            keeper.settle(["in/MANIFEST.txt"])
        except Problem as e:
            raise Problem(f"{e}. The permissions: {HELP}") from None
        tests.end()
        keeper.keep()
        return f"{len(keeper.files)} files, {cost(size)}, 90 days at least: {keeper.to}"
    except Problem:
        tests.end("FAIL")
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("url", nargs="?", metavar="RUN_URL")
    parser.add_argument("--check", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--list", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--profile", default=os.environ.get("CLOUD_PROFILE"), help=argparse.SUPPRESS
    )
    parser.add_argument("--region", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    names = ("CLOUD_BUCKET_REGION", "AWS_REGION", "AWS_DEFAULT_REGION")
    region = args.region or next((os.environ[n] for n in names if os.environ.get(n)), "us-west-2")
    s3 = S3(args.profile, region)
    try:
        if args.list:
            bucket = split(args.url or "")[0] or os.environ.get("CLOUD_BUCKET", "")
            if not bucket:
                raise Problem("--list needs s3://<bucket>, or CLOUD_BUCKET")
            return list_kept(s3, bucket)
        url = (args.url or "").rstrip("/")
        if not re.fullmatch(r"s3://[a-z0-9.-]+/[A-Za-z0-9._/-]+/[a-z0-9][a-z0-9-]{0,62}", url):
            raise Problem(
                "give the run's address, s3://<bucket>/rebuild-checkpoints/transfer/<run>"
            )
        if split(url)[1].startswith(KEPT + "/"):
            raise Problem(f"{url} is a kept map already; give the run's own address")
        said = keep(s3, url, args.check)
    except Problem as e:
        print(f"keep-map: {e}", file=sys.stderr)
        print("keep-map: FAILED", file=sys.stderr)
        return 1
    print(f"keep-map: PASSED. {said}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
