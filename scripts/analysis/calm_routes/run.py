"""The whole simulation, once area.py has run and the map's files are there, for one map or two.

    run.py WORK CENSUS_DIR OUT_DIR NEW_MAP_DIR [OLD_MAP_DIR] [--extract FILE.osm.pbf]
           [--trips 100000] [--cpus N] [--mem-mib M] [--run NAME]

Each MAP_DIR holds roads.csv and junctions.csv (sql.py, or from_export.py), and names.json when
no --extract is given. Results go to OUT_DIR (the old map's to OUT_DIR/old-map), each step's
output to OUT_DIR/logs. Two maps run side by side where the memory allows. Exits 1, with a
SUMMARY.md that says which step stopped, when the new map could not be run; also 1 when only the
old map could not.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# What one map needs beside its scoring workers, what a worker needs beside the distances it
# keeps, and those distances (network.Scorer), in GB. Our own, with room to spare: Montgomery
# County (a million people) took 4.6 GB in all with two workers that kept 1 GB each.
MAP_GB, WORKER_GB = 4.0, 0.8
CACHE_MOST_GB, CACHE_LEAST_GB = 1.2, 0.3


def plan(cpus: int, mem_mib: int, maps: int) -> tuple[bool, int, float]:
    """Whether the maps run side by side, the workers each has, and the GB each worker keeps."""
    mem = mem_mib / 1024 * 0.9
    beside = maps > 1 and cpus >= 4 and mem >= maps * (MAP_GB + 2 * (WORKER_GB + CACHE_LEAST_GB))
    if beside:
        cpus, mem = cpus // maps, mem / maps
    room = max(mem - MAP_GB, 0)
    workers = max(1, min(cpus, int(room / (WORKER_GB + CACHE_LEAST_GB))))
    cache = min(CACHE_MOST_GB, max(CACHE_LEAST_GB, room / workers - WORKER_GB))
    return beside, workers, round(cache, 2)


class Stopped(Exception):
    pass


def environment(workers: int, cache_gb: float) -> dict[str, str]:
    one = dict.fromkeys(("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"), "1")
    return {**os.environ, **one, "NPROC": str(workers), "CACHE_GB": str(cache_gb)}


def step(label: str, script: str, *args, logs: Path, env) -> None:
    log, started = logs / f"{label}{Path(script).stem}.log", time.time()
    with log.open("wb") as f:
        rc = subprocess.run(
            [sys.executable, "-I", str(HERE / script), *map(str, args)],
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
            check=False,
        ).returncode
    took = f"{time.time() - started:.0f} s"
    if rc:
        why = " (out of memory?)" if rc == -9 else ""
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
        print(
            "\n".join([f"{label}{script}: stopped with {rc}{why} after {took}", *tail]), flush=True
        )
        raise Stopped(f"{label}{script}")
    print(f"{label}{script}: {took}", flush=True)


def one_map(label, work, census, out, data, trips, logs, env) -> None:
    def go(script, *args, workers=env):
        step(label, script, work, data, *args, logs=logs, env=workers)

    go("load.py", census)
    # Both readings are built at once: neither uses a second core.
    failed = []

    def build(reading):
        try:
            step(f"{label}{reading}-", "build.py", work, data, reading, logs=logs, env=env)
        except Stopped as e:
            failed.append(e)

    threads = [threading.Thread(target=build, args=(t,)) for t in "ab"]
    if int(env["NPROC"]) > 1:
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    else:
        for t in threads:
            t.run()
    if failed:
        raise failed[0]
    go("trips.py", trips)
    go("score.py")
    go("places.py")
    go("detours.py", out)
    go("report.py", out)


def main() -> int:
    ap = argparse.ArgumentParser(description="The Calm routes simulation, for one map or two.")
    ap.add_argument("work", type=Path)
    ap.add_argument("census", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("maps", type=Path, nargs="+")
    ap.add_argument("--extract", type=Path)
    ap.add_argument("--trips", type=int, default=100_000)
    ap.add_argument("--cpus", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--mem-mib", type=int, default=16_384)
    ap.add_argument("--run", default="")
    args = ap.parse_args()
    if len(args.maps) > 2:
        ap.error("one map or two")
    logs = args.out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    beside, workers, cache = plan(args.cpus, args.mem_mib, len(args.maps))
    env = environment(workers, cache)
    print(
        f"{len(args.maps)} map(s){', side by side' if beside else ''}; {workers} scoring workers "
        f"a map, each keeping {cache} GB of distances",
        flush=True,
    )
    stopped: dict[int, str] = {}

    def simulate(k: int) -> None:
        out = args.out if k == 0 else args.out / "old-map"
        label = "" if k == 0 else "old-"
        try:
            one_map(label, args.work, args.census, out, args.maps[k], args.trips, logs, env)
        except Stopped as e:
            stopped[k] = str(e)

    try:
        if args.extract:
            names = args.maps[0] / "names.json"
            roads = [m / "roads.csv" for m in args.maps]
            step("", "names.py", args.extract, names, *roads, logs=logs, env=env)
            for m in args.maps[1:]:
                (m / "names.json").write_bytes(names.read_bytes())
        if beside:
            threads = [threading.Thread(target=simulate, args=(k,)) for k in range(len(args.maps))]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        else:
            for k in range(len(args.maps)):
                if 0 not in stopped:
                    simulate(k)
        if 0 not in stopped:
            two = args.maps if 1 not in stopped else args.maps[:1]
            more = ["--run", args.run, "--wanted", args.trips]
            more += ["--old-failed"] if 1 in stopped else []
            step("", "summary.py", args.work, args.out, *two, *more, logs=logs, env=env)
    except Stopped as e:
        stopped[0] = str(e)
    if 0 in stopped:
        (args.out / "SUMMARY.md").write_text(
            f"# Calm routes: it did not finish\n\nIt stopped at {stopped[0]}. The reason is in "
            "logs/, at the end of that step's file. Nothing here is a result.\n",
            encoding="utf-8",
        )
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
