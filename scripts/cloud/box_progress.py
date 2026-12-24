#!/usr/bin/env python3
"""A cloud rebuild's progress, copied off the box as it is made and picked up by another box.

Run ON THE BOX by scripts/cloud/box-rebuild.sh, as root (the rebuild's files are the
container's own user's); docs/OPERATIONS.md, "A run moved to another box". Standard library
only, never imported by the pipeline.

    box_progress.py push     copy what is new, once: the newest save point (a manifest in
                             <DATA_ROOT>/rebuild/checkpoint/, `pipeline.checkpoint`), its files, a
                             dump of the staging schema where it names one, and each finished
                             graph of its build
    box_progress.py peek     "take" when RUN_URL/progress/ is newer than what this box holds
                             (without --holds: than nothing), "keep" when not, "none" when there
                             is none
    box_progress.py restore  put it on this box, every byte checked, so that a new job with the
                             run's key resumes it

In the bucket, one object names the rest and is written last:

    RUN_URL/progress/PROGRESS.json   the manifests' own text, and for each file its path under
                                     DATA_ROOT, size, sha256, mtime, owner and mode
    RUN_URL/progress/files/<sha256>  the bytes, by content: the eight graphs share one timezone
                                     and one admin database, sent once

So a copy that stops part way leaves the last whole one named, and the files it no longer names
are deleted only after the new PROGRESS.json is up. mtimes are put back to the nanosecond: the
rebuild's fingerprints hold them (`checkpoint.measure_classification_fingerprint`).

Exit codes: 0 done, nothing new to copy, or it changed while it was copied (the next try takes
it); 10 (push) something was copied; 3 another box has the run now (RUN_URL/owner.txt);
1 anything else, with one line on why.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

FORMAT = 1
CHUNK = 8 * 1024 * 1024
GRAPH_MANIFEST = "routemaker-graph.json"
# The source and merged extracts every save point needs, by their entry in its fingerprint, and
# the record of what they were made from (`pipeline.source`), which a new job reads.
EXTRACTS = {
    "source_extract": "extracts/source.osm.pbf",
    "merged_extract": "extracts/merged.osm.pbf",
}
MADE_FROM = "extracts/source.made-from.json"
# Made by stages a resumed job skips, and sent home by box-rebuild.sh's export.
SETTING = "rebuild/setting.json"
REPORTS = "rebuild/reports"
SCHEMA = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
VARIANT = re.compile(r"^[a-z][a-z-]{0,30}$")
BUILD_ID = re.compile(r"^\d{8}T\d{6}Z(-\d+)?$")
SENT, OTHER_BOX = 10, 3
COPY_LIMIT_S = 3 * 3600


class Problem(Exception):
    """Why it cannot be done, in one line."""


class Changed(Exception):
    """What was being copied moved on; the next try copies what is there then."""


class OtherBox(Exception):
    """RUN_URL/owner.txt names another box."""


def say(text: str) -> None:
    print(f"{time.strftime('%H:%M:%SZ', time.gmtime())} {text}", flush=True)


# --- commands: one at a time, each ended with this script -----------------------------------
_child: subprocess.Popen | None = None


def _stopped(signum, frame) -> None:
    if _child is not None and _child.poll() is None:
        try:
            os.killpg(_child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    sys.exit(143)


def command(argv, *, cwd=None, stdout=subprocess.PIPE, limit=COPY_LIMIT_S):
    """Run it: (exit code, its output, its errors' last line)."""
    global _child
    with tempfile.TemporaryFile() as errors:
        _child = subprocess.Popen(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=errors,
            start_new_session=True,
        )
        try:
            out, _ = _child.communicate(timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(_child.pid, signal.SIGKILL)
            _child.wait()
            return 124, b"", f"no end after {limit} s"
        errors.seek(0)
        lines = errors.read().decode("utf-8", "replace").strip().splitlines()
        return _child.returncode, out or b"", lines[-1] if lines else ""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def inside(relative) -> str:
    """The path as given, when it is one under DATA_ROOT."""
    parts = Path(relative).parts if isinstance(relative, str) else ()
    if not parts or parts[0] == "/" or ".." in parts:
        raise Problem(f"a file's path is not one under DATA_ROOT: {relative!r}")
    return relative


class Box:
    def __init__(self, args) -> None:
        self.args = args
        self.root = Path(args.data_root)
        self.url = args.run_url.rstrip("/")
        self.run = self.url.rsplit("/", 1)[-1]
        self.progress = f"{self.url}/progress"
        self.record_path = Path(args.record)
        self.record = self._read_record()

    # --- the bucket ---------------------------------------------------------------------
    def aws(self, *argv, limit=COPY_LIMIT_S):
        return command([self.args.aws, *argv], limit=limit)

    def put(self, path: Path, key: str) -> None:
        rc, _, why = self.aws("s3", "cp", str(path), f"{self.progress}/{key}", "--only-show-errors")
        if rc != 0:
            raise Problem(f"could not copy {path.name} to the bucket: {why or f'aws exited {rc}'}")

    def get(self, key: str, path: Path) -> None:
        for wait in (self.args.retry_s, 2 * self.args.retry_s, None):
            rc, _, why = self.aws(
                "s3", "cp", f"{self.progress}/{key}", str(path), "--only-show-errors"
            )
            if rc == 0:
                return
            if wait is not None:
                time.sleep(wait)
        raise Problem(f"could not fetch progress/{key}: {why or f'aws exited {rc}'}")

    def check_owner(self) -> None:
        """Raises unless this box still has the run. No owner.txt: nobody took it."""
        rc, out, why = self.aws("s3", "cp", f"{self.url}/owner.txt", "-", limit=120)
        if rc != 0:
            # `ls` exits 1 when there is no such object, and 255 when S3 gave no answer.
            if self.aws("s3", "ls", f"{self.url}/owner.txt", limit=120)[0] == 1:
                return
            raise Problem(f"cannot read owner.txt: {why or f'aws exited {rc}'}")
        found = re.search(r"^box=(\S+)$", out.decode("utf-8", "replace"), re.M)
        if found and found[1] != self.args.box:
            raise OtherBox(found[1])

    def remote(self) -> dict | None:
        """The bucket's PROGRESS.json, or None when there is none for this run."""
        if self.aws("s3", "ls", f"{self.progress}/PROGRESS.json", limit=120)[0] == 1:
            return None
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "PROGRESS.json"
            self.get("PROGRESS.json", path)
            try:
                found = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                raise Problem("PROGRESS.json is not JSON") from None
        if not isinstance(found, dict) or found.get("format") != FORMAT:
            raise Problem("PROGRESS.json is of another format")
        if found.get("run") != self.run or not isinstance(found.get("newest_ns"), int):
            raise Problem("PROGRESS.json is not this run's")
        return found

    # --- this box's record: what it sent or restored ------------------------------------
    def _read_record(self) -> dict:
        try:
            found = json.loads(self.record_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = {}
        return found if isinstance(found, dict) and found.get("url") == self.url else {}

    def write_record(self, **fields) -> None:
        self.record = {**self.record, **fields, "url": self.url}
        part = self.record_path.with_name(self.record_path.name + ".part")
        part.write_text(json.dumps(self.record), encoding="utf-8")
        os.replace(part, self.record_path)

    # --- what is on this box ------------------------------------------------------------
    def manifest(self, path: Path) -> dict | None:
        """{text, mtime_ns, data}: a manifest of this run, or None for any other file."""
        try:
            mtime_ns = path.stat().st_mtime_ns
            text = path.read_text(encoding="utf-8")
            data = json.loads(text)
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return None
        if data.get("run_key") != self.run or not BUILD_ID.match(str(data.get("build_id"))):
            return None
        return {"text": text, "mtime_ns": mtime_ns, "data": data}

    def save_point(self) -> dict | None:
        """The newest save point. A file there without `written_at` (the count of retried
        timeouts) is not one."""
        found = []
        for path in sorted((self.root / "rebuild" / "checkpoint").glob("*.json")):
            manifest = self.manifest(path)
            if manifest and isinstance(manifest["data"].get("written_at"), str):
                found.append({**manifest, "name": path.name})
        return max(found, key=lambda m: m["mtime_ns"], default=None)

    def graphs(self, build_id: str) -> dict[str, dict]:
        found = {}
        for path in sorted((self.root / "tiles").glob(f"*/{build_id}/{GRAPH_MANIFEST}")):
            manifest = self.manifest(path)
            variant = path.parent.parent.name
            if manifest and VARIANT.match(variant) and manifest["data"]["build_id"] == build_id:
                found[variant] = manifest
        return found

    def entry(self, relative: str, facts: dict | None = None) -> dict:
        """A file's size, sha256, mtime, owner and mode. `facts` is what a manifest recorded:
        a file that no longer has that size (or mtime) is not the one it means."""
        path = self.root / inside(relative)
        try:
            stat = path.stat()
        except FileNotFoundError:
            raise Changed(f"{relative} is gone") from None
        facts = facts or {}
        for name, now in (("size", stat.st_size), ("mtime_ns", stat.st_mtime_ns)):
            if facts.get(name) not in (None, now):
                raise Changed(f"{relative} is not the file its manifest records ({name})")
        sha = facts.get("sha256") or self.hashed(relative, stat)
        return {
            "size": stat.st_size,
            "sha256": sha,
            "mtime_ns": stat.st_mtime_ns,
            "uid": stat.st_uid,
            "gid": stat.st_gid,
            "mode": stat.st_mode & 0o777,
        }

    def hashed(self, relative: str, stat) -> str:
        memo = self.record.get("hashed") or {}
        key = f"{relative} {stat.st_size} {stat.st_mtime_ns}"
        if key not in memo:
            memo[key] = file_sha256(self.root / relative)
            self.record["hashed"] = memo
        return memo[key]

    def files_of(self, data: dict) -> dict[str, dict]:
        """Every file a save point needs: its `files`; else (classification.json, which has
        none) its variant extracts; and both extracts."""
        files = {}
        for relative, facts in (data.get("files") or {}).items():
            files[relative] = self.entry(relative, facts)
        for variant, facts in (data.get("variant_pbfs") or {}).items():
            relative = f"rebuild/{variant}.osm.pbf"
            files.setdefault(relative, self.entry(relative, facts))
        fingerprint = data.get("fingerprint") or {}
        inputs = fingerprint.get("inputs") or fingerprint
        for name, relative in EXTRACTS.items():
            if relative not in files:
                facts = inputs.get(name)
                files[relative] = self.entry(relative, facts if isinstance(facts, dict) else None)
        if (self.root / MADE_FROM).is_file():
            files.setdefault(MADE_FROM, self.entry(MADE_FROM))
        return files

    def new_elevation(self) -> dict[str, dict]:
        """The elevation tiles the rebuild fetched: a graph's fingerprint holds each tile's
        mtime. The others come from in/elevation.tar with the same (whole-second) mtime on
        every box."""
        sent = {}
        try:
            with tarfile.open(self.args.elevation_tar) as tar:
                sent = {m.name: (m.size, int(m.mtime) * 10**9) for m in tar if m.isfile()}
        except (OSError, tarfile.TarError) as error:
            say(f"cannot read {self.args.elevation_tar} ({error}); new elevation tiles stay here")
            return {}
        found = {}
        for path in sorted((self.root / "elevation").rglob("*")):
            relative = path.relative_to(self.root).as_posix()
            if not path.is_file() or path.name.endswith((".tmp", ".part")):
                continue
            stat = path.stat()
            if sent.get(relative) != (stat.st_size, stat.st_mtime_ns):
                found[relative] = self.entry(relative)
        return found

    # --- the staging schema -------------------------------------------------------------
    def compose(self, *argv, **more):
        return command(
            [self.args.docker, "compose", "exec", "-T", "postgis", *argv],
            cwd=self.args.build_dir,
            **more,
        )

    def sql(self, statement: str) -> str:
        connect = ["-U", self.args.pguser, "-d", self.args.pgdb]
        rc, out, why = self.compose(
            "psql", *connect, "-AtX", "-v", "ON_ERROR_STOP=1", "-c", statement
        )
        if rc != 0:
            raise Problem(f"the database did not answer: {why or f'psql exited {rc}'}")
        return out.decode("utf-8", "replace").strip()

    def token_there(self, staging: dict) -> bool:
        comment = self.sql(
            "SELECT obj_description(oid, 'pg_namespace') FROM pg_namespace "
            f"WHERE nspname = '{staging['schema']}'"
        )
        token = staging.get("token")
        return bool(token) and comment.endswith(f":{token}")

    def mark(self, schema: str) -> str:
        """Moves when a row or a table of the schema does: a later step of the rebuild has
        worked on it, so the last dump is behind."""
        return self.sql(
            "SELECT md5(coalesce(string_agg(concat_ws(',', c.relname, c.relfilenode, s.n_tup_ins, "
            "s.n_tup_upd, s.n_tup_del), ';' ORDER BY c.relname), '')) FROM pg_class c "
            "LEFT JOIN pg_stat_all_tables s ON s.relid = c.oid "
            f"WHERE c.relnamespace = to_regnamespace('{schema}')"
        )

    def dump(self, staging: dict, path: Path) -> str:
        """The schema as pg_dump sees it: one snapshot, so it is whole whatever the rebuild
        writes meanwhile. The token before and after says it is this save point's."""
        schema = staging["schema"]
        if not self.token_there(staging):
            raise Changed(f"the {schema} schema does not carry the save point's token")
        mark = self.mark(schema)
        size = int(
            self.sql(
                "SELECT coalesce(sum(pg_total_relation_size(oid)), 0) FROM pg_class "
                f"WHERE relkind = 'r' AND relnamespace = to_regnamespace('{schema}')"
            )
            or 0
        )
        free = shutil.disk_usage(path.parent).free
        if free < size + self.args.min_free:
            raise Problem(f"{free >> 30} GB free is too little for a dump of the {schema} schema")
        connect = ["-U", self.args.pguser, "-d", self.args.pgdb]
        with open(path, "wb") as out:
            rc, _, why = self.compose(
                *("nice", "-n", "19", "pg_dump", *connect, "-Fc", "-n", schema),
                "--lock-wait-timeout=60s",
                stdout=out,
            )
        if not self.token_there(staging):
            raise Changed(f"the {schema} schema was built again under the dump")
        if rc != 0:
            raise Problem(f"pg_dump failed: {why or f'exit {rc}'}")
        return mark

    # --- push ---------------------------------------------------------------------------
    def send(self, entry: dict, path: Path) -> None:
        if entry["sha256"] in self.record.get("sent", ()):
            return
        self.put(path, f"files/{entry['sha256']}")
        self.write_record(sent=sorted({*self.record.get("sent", ()), entry["sha256"]}))

    def send_all(self, files: dict[str, dict]) -> None:
        for relative, entry in files.items():
            self.send(entry, self.root / relative)
            if self.entry(relative, entry) != entry:
                raise Changed(f"{relative} changed while it was copied")

    def reports(self, path: Path) -> dict:
        """The rebuild's reports as one tar: many, small, and rewritten at each stage."""
        with tarfile.open(path, mode="w") as tar:
            for report in sorted((self.root / REPORTS).rglob("*")):
                if report.is_file():
                    tar.add(report, report.relative_to(self.root).as_posix())
        return {"size": path.stat().st_size, "sha256": file_sha256(path)}

    def publish(self, progress: dict, folder: Path) -> None:
        """PROGRESS.json, last; then what it no longer names goes."""
        reports = folder / "reports.tar"
        progress["reports"] = self.reports(reports)
        self.send(progress["reports"], reports)
        progress["others"] = self.new_elevation()
        if (self.root / SETTING).is_file():
            progress["others"][SETTING] = self.entry(SETTING)
        self.send_all(progress["others"])
        times = [progress["save_point"]["mtime_ns"], progress.get("dumped_ns") or 0]
        times += [graph["mtime_ns"] for graph in progress["graphs"].values()]
        progress["newest_ns"] = max(times)
        progress["box"] = self.args.box
        path = folder / "PROGRESS.json"
        path.write_text(json.dumps(progress, sort_keys=True), encoding="utf-8")
        self.check_owner()
        self.put(path, "PROGRESS.json")
        self.write_record(progress=progress, newest_ns=progress["newest_ns"])
        self.sweep(progress)

    def sweep(self, progress: dict) -> None:
        named = {entry["sha256"] for _, entry in all_files(progress)}
        rc, out, _ = self.aws("s3", "ls", f"{self.progress}/files/", limit=300)
        listed = {line.split()[-1] for line in out.decode().splitlines() if line.split()}
        for sha in sorted(listed - named) if rc == 0 else ():
            if SHA.match(sha):
                self.aws("s3", "rm", f"{self.progress}/files/{sha}", "--only-show-errors")
        self.write_record(sent=sorted(named & set(self.record.get("sent", ()))))

    def push(self) -> int:
        self.check_owner()
        with tempfile.TemporaryDirectory(dir=self.args.scratch) as folder:
            return self._push(Path(folder))

    def _push(self, folder: Path) -> int:
        copied = False
        point, last = self.save_point(), self.record.get("progress")
        if point is not None:
            staging = point["data"].get("staging")
            if staging is not None and not SCHEMA.match(str(staging.get("schema"))):
                raise Problem(f"{point['name']} names no usable staging schema")
            new = last is None or last["save_point"]["text"] != point["text"]
            due = time.time() - self.record.get("dumped_at", 0) >= self.args.dump_every_s
            if new:
                last = self.send_save_point(point, folder)
                copied = True
            elif staging and due and self.mark(staging["schema"]) != self.record.get("mark"):
                # Same save point, more of its later steps done in the schema.
                progress = {**last, **self.send_dump(staging, folder)}
                self.still_there(point)
                self.publish(progress, folder)
                last, copied = progress, True
                say(f"copied the {staging['schema']} schema again")
        # The swap deletes the save point's manifest; the graphs still belong to the one sent.
        if last is None:
            return 0
        build_id = json.loads(last["save_point"]["text"])["build_id"]
        for variant, graph in self.graphs(build_id).items():
            sent = last["graphs"].get(variant)
            if sent and sent["text"] == graph["text"]:
                continue
            folder_of = f"tiles/{variant}/{build_id}"
            files = {}
            for name, facts in graph["data"]["outputs"].items():
                files[f"{folder_of}/{name}"] = self.entry(f"{folder_of}/{name}", facts)
            self.send_all(files)
            now = self.graphs(build_id).get(variant)
            if now is None or now["text"] != graph["text"]:
                raise Changed(f"the {variant} graph was built again while it was copied")
            graphs = {
                **last["graphs"],
                variant: {
                    "text": graph["text"],
                    "mtime_ns": graph["mtime_ns"],
                    "files": files,
                },
            }
            last = {**last, "graphs": graphs}
            self.publish(last, folder)
            copied = True
            say(f"copied the {variant} graph")
        return SENT if copied else 0

    def still_there(self, point: dict) -> None:
        now = self.save_point()
        if now is None or (now["name"], now["text"]) != (point["name"], point["text"]):
            raise Changed(f"{point['name']} was replaced while it was copied")

    def send_dump(self, staging: dict, folder: Path) -> dict:
        path = folder / "staging.dump"
        began_ns = time.time_ns()
        mark = self.dump(staging, path)
        entry = {"size": path.stat().st_size, "sha256": file_sha256(path)}
        self.send(entry, path)
        path.unlink()
        self.record.update(mark=mark, dumped_at=time.time())
        return {"dump": entry, "dumped_ns": began_ns}

    def send_save_point(self, point: dict, folder: Path) -> dict:
        data = point["data"]
        files = self.files_of(data)
        dump = {"dump": None, "dumped_ns": None}
        if data.get("staging"):
            dump = self.send_dump(data["staging"], folder)
        self.send_all(files)
        self.still_there(point)
        progress = {
            "format": FORMAT,
            "run": self.run,
            "save_point": {k: point[k] for k in ("name", "text", "mtime_ns")},
            "files": files,
            "graphs": {},
            **dump,
        }
        self.publish(progress, folder)
        say(f"copied the save point {point['name']} of build {data['build_id']}")
        return progress

    # --- peek ---------------------------------------------------------------------------
    def peek(self) -> int:
        remote = self.remote()
        if remote is None:
            print("none")
            return 0
        here = 0
        if self.args.holds:
            here = self.record.get("newest_ns") or 0
            point = self.save_point()
            if point is not None:
                graphs = self.graphs(point["data"]["build_id"]).values()
                here = max(here, point["mtime_ns"], *(graph["mtime_ns"] for graph in graphs), 0)
        print("take" if remote["newest_ns"] > here else "keep")
        return 0

    # --- restore ------------------------------------------------------------------------
    def restore(self) -> int:
        progress = self.remote()
        if progress is None:
            raise Problem("there is none in the bucket")
        # What was refused is not offered again to this box (peek), nor sent for being "there".
        self.record = {}
        self.write_record(newest_ns=progress["newest_ns"])
        staged = self.root / "rebuild" / ".progress-in"
        try:
            self._restore(progress, staged)
        finally:
            shutil.rmtree(staged, ignore_errors=True)
        return 0

    def fetch(self, entry: dict, staged: Path, where: Path | None = None) -> Path:
        """The file's bytes in `staged`, checked: the box's own copy where it is the same."""
        size, sha = entry.get("size"), entry.get("sha256")
        if not isinstance(size, int) or not SHA.match(str(sha)):
            raise Problem("PROGRESS.json names a file without its size and sha256")
        path = staged / sha
        if path.is_file():
            return path
        if where is not None and where.is_file() and where.stat().st_size == size:
            if file_sha256(where) == sha:
                os.link(where, path)  # left in place until everything has been checked
                return path
        self.get(f"files/{sha}", path)
        if path.stat().st_size != size or file_sha256(path) != sha:
            path.unlink()
            raise Problem(f"the bucket's copy of {where or sha} does not match its sha256")
        return path

    def place(self, source: Path, relative: str, entry: dict, *, last_use: bool) -> None:
        target = self.root / inside(relative)
        self.folder(target.parent, entry)
        part = target.with_name(target.name + ".progress")
        if last_use:
            os.replace(source, part)
        else:
            shutil.copyfile(source, part)
        self.own(part, entry, int(entry["mode"]))
        os.utime(part, ns=(entry["mtime_ns"], entry["mtime_ns"]))
        os.replace(part, target)
        part.unlink(missing_ok=True)  # a rename onto another link of the same file leaves it
        if target.stat().st_mtime_ns != entry["mtime_ns"]:
            raise Problem(f"this disk does not keep {relative}'s time to the nanosecond")

    def own(self, path: Path, entry: dict, mode: int) -> None:
        os.chmod(path, mode)
        if os.geteuid() == 0:
            os.chown(path, entry["uid"], entry["gid"])

    def folder(self, path: Path, entry: dict) -> None:
        if not path.is_dir():
            self.folder(path.parent, entry)
            path.mkdir()
            self.own(path, entry, 0o755)

    def place_all(self, files: dict[str, dict], staged: Path) -> None:
        uses: dict[str, int] = {}
        for entry in files.values():
            uses[entry["sha256"]] = uses.get(entry["sha256"], 0) + 1
        for relative, entry in files.items():
            uses[entry["sha256"]] -= 1
            last = uses[entry["sha256"]] == 0
            self.place(staged / entry["sha256"], relative, entry, last_use=last)

    def place_text(self, relative: str, manifest: dict, like: dict) -> None:
        staged = self.root / "rebuild" / ".progress-in" / "manifest"
        staged.write_text(manifest["text"], encoding="utf-8")
        entry = {**like, "mtime_ns": manifest["mtime_ns"], "mode": 0o644}
        self.place(staged, relative, entry, last_use=True)

    def _restore(self, progress: dict, staged: Path) -> None:
        point = progress["save_point"]
        data = json.loads(point["text"])
        name, build_id = point["name"], data["build_id"]
        if Path(name).name != name or not BUILD_ID.match(build_id):
            raise Problem("PROGRESS.json names no usable save point")
        base = {**progress["files"], **progress["others"]}
        need = sum({e["sha256"]: e["size"] for _, e in all_files(progress)}.values())
        free = shutil.disk_usage(self.root).free
        if free < need + self.args.min_free:
            raise Problem(f"it needs {need >> 30} GB and the disk has {free >> 30} GB free")
        shutil.rmtree(staged, ignore_errors=True)
        staged.mkdir(parents=True)
        # Everything is here and checked before anything of the rebuild's is touched. A graph
        # that is not is left out: the rebuild makes it again.
        for relative, entry in base.items():
            self.fetch(entry, staged, self.root / inside(relative))
        reports = self.fetch(progress["reports"], staged)
        dump = self.fetch(progress["dump"], staged) if progress.get("dump") else None
        graphs = {}
        for variant, graph in progress["graphs"].items():
            try:
                if not VARIANT.match(variant):
                    raise Problem("it names no variant")
                for relative, entry in graph["files"].items():
                    if not relative.startswith(f"tiles/{variant}/{build_id}/"):
                        raise Problem(f"{relative} is not one of its files")
                    self.fetch(entry, staged, self.root / inside(relative))
                graphs[variant] = graph
            except Problem as problem:
                say(f"WARNING: the {variant} graph is built again: {problem}")
        staging = data.get("staging")
        if staging:
            if dump is None:
                raise Problem("the save point needs a dump of the staging schema and has none")
            self.load_schema(staging, dump)
        files = dict(base)
        for graph in graphs.values():
            files.update(graph["files"])
        like = next(iter(progress["files"].values()))
        # An earlier stay's save points go: the rebuild takes the furthest one it finds.
        shutil.rmtree(self.root / "rebuild" / "checkpoint", ignore_errors=True)
        self.unpack_reports(reports)
        self.place_all(files, staged)
        for variant, graph in graphs.items():
            self.place_text(f"tiles/{variant}/{build_id}/{GRAPH_MANIFEST}", graph, like)
        # The save point's own manifest last, as the rebuild writes it.
        self.place_text(f"rebuild/checkpoint/{name}", point, like)
        there = {e["sha256"] for _, e in all_files({**progress, "graphs": graphs})}
        self.write_record(
            progress={**progress, "graphs": graphs},
            sent=sorted(there),
            mark=self.mark(staging["schema"]) if staging else None,
            dumped_at=time.time(),
        )
        say(
            f"picked up {name} of build {build_id}, saved by {progress.get('box')} at "
            f"{data.get('written_at')}; graphs: {', '.join(graphs) or 'none'}"
        )

    def unpack_reports(self, path: Path) -> None:
        with tarfile.open(path) as tar:
            for member in tar:
                if not member.isfile() or not inside(member.name).startswith(REPORTS + "/"):
                    continue
                entry = {"uid": member.uid, "gid": member.gid, "mode": member.mode & 0o777}
                entry["mtime_ns"] = int(member.mtime) * 10**9
                part = path.with_name("report")
                part.write_bytes(tar.extractfile(member).read())
                self.place(part, member.name, entry, last_use=True)

    def load_schema(self, staging: dict, dump: Path) -> None:
        schema = str(staging.get("schema"))
        if not SCHEMA.match(schema) or schema.startswith(("public", "live", "pg_")):
            raise Problem(f"{schema!r} is not a staging schema")
        # In the folder compose.override.yaml mounts at /cloud-in: a parallel restore reads a file.
        shared = Path(self.args.dump_dir) / "progress.dump"
        shutil.move(dump, shared)
        shared.chmod(0o644)
        connect = ["-U", self.args.pguser, "-d", self.args.pgdb]
        try:
            self.sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            rc, _, why = self.compose(
                *("pg_restore", "--no-owner", "--no-privileges", "--exit-on-error", *connect),
                *("-j", str(self.args.jobs), "/cloud-in/progress.dump"),
            )
            if rc != 0:
                raise Problem(f"pg_restore of the {schema} schema failed: {why or f'exit {rc}'}")
            self.check_schema(schema, staging)
            # A restore brings no statistics, and the later steps' plans want them; and the
            # box's commits are asynchronous, so this is made durable before it is relied on.
            self.sql(
                "DO $$ DECLARE t regclass; BEGIN FOR t IN SELECT oid FROM pg_class WHERE "
                f"relkind = 'r' AND relnamespace = '{schema}'::regnamespace "
                "LOOP EXECUTE 'ANALYZE ' || t; END LOOP; END $$"
            )
            self.sql("CHECKPOINT")
        except Problem:
            command_failed = self.compose(
                *("psql", *connect, "-qX", "-c", f"DROP SCHEMA IF EXISTS {schema} CASCADE")
            )[0]
            if command_failed:
                say(f"WARNING: could not drop the half-restored {schema} schema")
            raise
        finally:
            shared.unlink(missing_ok=True)

    def check_schema(self, schema: str, staging: dict) -> None:
        """What `pipeline.checkpoint.classification_problem` will ask: the token and the rows."""
        if not self.token_there(staging):
            raise Problem(f"the restored {schema} schema does not carry the save point's token")
        for table in ("segment", "border_crossing"):
            want = staging.get(f"{table}_rows")
            if want is None:
                continue
            got = self.sql(f"SELECT count(*) FROM {schema}.{table}")
            if got != str(want):
                raise Problem(f"{schema}.{table} has {got} rows and the save point says {want}")


def all_files(progress: dict):
    """Every (path, entry) a PROGRESS.json names; the dump and the tar have no path."""
    yield from progress["files"].items()
    yield from progress["others"].items()
    for graph in progress["graphs"].values():
        yield from graph["files"].items()
    yield "", progress["reports"]
    if progress.get("dump"):
        yield "", progress["dump"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("action", choices=("push", "peek", "restore"))
    for name in ("run-url", "data-root", "record", "box", "aws"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--holds", action="store_true", help="this box has fired this run")
    parser.add_argument("--build-dir", default="/")
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--pguser", default="routemaker")
    parser.add_argument("--pgdb", default="routemaker")
    parser.add_argument("--elevation-tar", default="")
    parser.add_argument("--dump-dir", default="")
    parser.add_argument("--scratch", default=None)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--dump-every-s", type=float, default=1800)
    parser.add_argument("--retry-s", type=float, default=30)
    parser.add_argument("--min-free", type=int, default=20 << 30)
    parser.add_argument("--pid-file", default="")
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, _stopped)
    pid_file = Path(args.pid_file) if args.pid_file else None
    if pid_file:
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
    try:
        box = Box(args)
        return {"push": box.push, "peek": box.peek, "restore": box.restore}[args.action]()
    except OtherBox as other:
        say(f"another box has this run now: {other}")
        return OTHER_BOX
    except Changed as changed:
        say(f"{changed}; the next try copies what is there then")
        return 0
    except Problem as problem:
        say(str(problem))
        return 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        say(f"{type(error).__name__}: {error}")
        return 1
    finally:
        if pid_file:
            pid_file.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
