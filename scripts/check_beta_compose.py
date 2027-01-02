#!/usr/bin/env python3
"""Assert the private-beta stack's resource and exposure rules.

The beta variant of scripts/check_compose_limits.py. That script is written
against the 32 GB production host (caddy publishes, the rebuild is resident, the
sum of limits must stay under 32 GB); the beta runs on the owner's shared 15 GiB host
with about 11.3 GiB available to this stack and no swap, with nginx instead of Caddy and no rebuild,
so it needs its own rules. It checks the RENDERED config - what `docker compose
-f compose.yaml -f compose.beta.yaml config` prints - because that is what the
daemon will be given: an overlay's merge can change a value the file never
mentions, and the rendered form is also where compose has already expanded the
`${...}` defaults.

    scripts/check_beta_compose.py --render              # render with dummy env, then check
                                                        # (the offroad profile always on;
                                                        # --offroad is accepted, and a no-op)
    scripts/check_beta_compose.py --env-file .env       # the SERVER's .env, through beta-compose.sh
    scripts/check_beta_compose.py rendered.yaml         # a file made by `docker compose config`

`--env-file` is the server-side gate: it renders through scripts/beta/beta-compose.sh with
that file, so a BETA_WEB_CONCURRENCY=12 or an odd BETA_API_PORT in the real .env is checked
too. The rendered config holds every secret in .env, so in that mode it is parsed in memory
and never printed, and neither is any value of the file; only the memory table (names and
numbers) and the problems are printed.

The rules, each of which exists because breaking it hurts a host that is not ours:

* exactly the beta's services - caddy and rebuild must not be in the rendered set;
* every service has a memory cap AND a CPU cap, and memswap_limit equals the
  memory cap, so a container can neither grow past its cap nor borrow swap;
* every service yields to the host's other sites: cpu_shares below Docker's default
  1024 and oom_score_adj at least 500 (compose.beta.yaml, "Sharing the host");
* the only published port is the api's, on 127.0.0.1;
* the resident total (everything but the one-shot migrate) fits the budget, and so
  does the startup peak: the resident total plus the largest one-shot that can run
  beside it (migrate, which `up -d api` runs, and `run --rm --no-deps migrate ...`,
  which docs/BETA-RUNBOOK.md uses for one-shot management commands; the others go
  through `exec api`, inside the api's own cap);
* gunicorn is at most 6 workers and keeps one worker free beside the routing,
  geocoding and tile pools; the weekly rebuild is paused; Photon's heap plus its
  capped direct buffers, and PostgreSQL's shared_buffers, fit inside their caps;
* the Valhalla worker count fits each router's cap, using the same function the
  production check uses with the beta's own per-worker figure (below);
* every bind from DATA_ROOT or the checkout has `create_host_path: false`, so a late /data
  mount stops the container instead of handing it an empty directory;
* the routers' two modes: each on its own cap (compose.beta.yaml), or all in the one slice that
  holds them to 5 GiB together (compose.beta.routers.yaml, which beta-compose.sh adds only where
  router-limit.sh finds that limit in force). In the second they count as 5 GiB, under the same
  ceiling. `--render` checks both; `--env-file` the one this host is in.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_compose_limits as production  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

# The services the beta runs. `valhalla-offroad`, `valhalla-mtb`, `valhalla-paved` and
# `valhalla-paved-weekend` sit behind
# the `offroad` profile and start once their tiles are on the host (scripts/beta/auto-release.sh),
# so they are allowed, not required; the budget always counts them (main renders with the
# profile on).
EXPECTED_SERVICES = {
    "postgis",
    "api",
    "worker",
    "migrate",
    "photon",
    "valhalla-standard",
    "valhalla-no-trail",
    "valhalla-ebike",
    "valhalla-weekend",
    # The api workers' shared answer cache (audit S14; the owner, 2026-10-27).
    "memcached",
}
OPTIONAL_SERVICES = {
    "valhalla-offroad",
    "valhalla-mtb",
    "valhalla-paved",
    "valhalla-paved-weekend",
    # The very long trips' planner (core.long_trips), behind its own profile: only with LONG_TRIPS=1
    # and the routers' shared limit, which is where the memory for it is.
    "longtrips",
}
FORBIDDEN_SERVICES = {"caddy", "rebuild", "renderer", "bot"}

# Exits before the api starts (api depends on it completing), so it is not
# resident beside the others; it is still capped. It is also the service the runbook's
# one-shot `run --rm --no-deps migrate ./manage.py ...` commands use, which DO run beside
# the resident set, so the startup peak counts the largest of these on top of it. A
# `run --rm api ...` would add a second container at the api's cap; the runbook never
# does that (tests/test_beta_overlay.py checks), and uses `exec api` instead.
ONE_SHOT = {"migrate"}

# The host: 15 GiB total, about 8.6 GiB available at the owner's measurement
# (OWNER-DECISIONS 361). The resident ceiling is the owner's "about 6 GB"
# widened to what the measured per-container needs add up to (compose.beta.yaml
# header), then to 7.1 GiB for the two trail routers (the owner, 2026-10-20: "Both,
# raise limit to 7.1 GB"), and then to 7.35 GiB for the worker's 512M (the owner,
# 2026-10-25: "Raise ceiling to 7.35 GB"; the map update's stress-tile pre-draw runs in
# the worker and was OOM-killed at 256M); it still leaves the host 1.25 GiB of the 8.6
# for its own growth. The memcached the api's workers share (24M; the owner, 2026-10-27, at
# "about 16 MB") fits under that ceiling, in the 40 MiB it left. The Road Bike router's 320M
# (2026-11-02, "Raise ceiling to 7.66 GB") takes the ceiling to 7.66 GiB and the startup
# peak's margin from 1.0 to 0.7 GiB. Road Bike's weekend router's 320M takes them to 7.96 GiB
# and 0.39 GiB: the owner, 2026-11-08, "Road bikes absolutely use those parkways on the
# weekends. It's probably their most common destination.", and on the card "How should Road
# Bike get the weekend parkways?", "New weekend graph", knowing the beta's resident budget rises
# to about 7.96 GiB and its start-up margin falls to about 0.4 GiB. The exact figures: 8150 MiB
# resident = 7.959 GiB; the startup peak 8406 MiB = 8.209 GiB leaves 0.391 GiB of the 8.6.
# Then, 2026-11-14, the standard router and the api were OOM-killed at 640M and 1450M under
# heavy plans, and the owner picked "Raise memory caps" (card "Fix beta's out-of-memory crashes
# how?"): the standard and weekend routers at 1024M and the api at 2048M. The host was measured
# the same day (free -m and docker stats): 7133 MiB available plus the 4478 MiB this stack held
# = 11611 MiB, about 11.3 GiB available to this stack, with the host's other sites and its
# mysql at about 1.8 GiB. So: 9516 MiB = 9.293 GiB resident, and the startup peak 9772 MiB =
# 9.543 GiB leaves about 1.76 GiB of the 11.3; the 0.39 GiB margin is the floor, unchanged.
# Then 9.9 GiB, the owner's choice 2026-12-13 (card "Raise to 9.9 GiB"), for the smaller worker
# set (worker counts and caps our default, unmeasured): the standard router at 3 workers, 3 cpus
# and 1280M, Road Bike's router at 2 workers, 2 cpus and 600M, and memcached at -m 48 in a 64M
# cap. So: 10092 MiB = 9.855 GiB resident, and the startup peak 10348 MiB = 10.105 GiB leaves
# about 1.19 GiB of the 11.3; the 0.39 GiB margin is the floor, unchanged.
# Then 10.15 GiB, the owner's choice 2026-12-23 (card "Raise ceiling to 10.15 GiB"), for the
# worker at 768M: at 512M it was OOM-killed during the nightly backup (2026-12-23). So: 10348 MiB
# = 10.105 GiB resident, and the startup peak 10604 MiB = 10.355 GiB leaves about 0.94 GiB of the
# 11.3; the 0.39 GiB margin is the floor, unchanged.
# Then 11.4 GiB, the owner's choice 2026-12-30 (card "Ship a 0.55.1 patch today with more router
# memory and two fixes?"), for the standard router at 2560M: its 1940 MiB map file no longer fitted
# beside its own memory, and it planned nothing for 12 minutes. So: 11628 MiB = 11.355 GiB resident.
# The added 1280M is for the map file's pages, clean ones the kernel takes back before it kills
# anything, so the startup peak leaves them out (`map_room_bytes`): still 10604 MiB. Nothing
# holds that room for the map: if the router's own memory (951 MiB on 2026-12-30) grew into it, the
# host could run out, and `oom_score_adj` then makes a RouteMaker process the likely one to go.
# Since v0.56.0 Photon's cap is 800M, not 1300M, and since v0.57.0 memcached's is 96M, not 64M:
# 11160 MiB = 10.898 GiB resident and a startup peak
# of 10136 MiB = 9.898 GiB; the ceiling stays. With the routers' shared limit, which leaves nothing
# out for map pages: 9856 MiB = 9.625 GiB, and 10112 MiB = 9.875 GiB. With `longtrips` beside that
# (1024M, LONG_TRIPS=1): 10880 MiB = 10.625 GiB, and 11136 MiB = 10.875 GiB, under the 10.91 GiB.
HOST_AVAILABLE_GB = 11.3
MAX_RESIDENT_GB = 11.4
# The standard router's cap without that room.
STANDARD_WITHOUT_MAP_ROOM_MB = 1280
MAX_MAP_ROOM_MB = 1280  # the most the check may leave out
# The eight routers' shared limit (compose.beta.routers.yaml; the coordinator's pick, 2027-01-01):
# scripts/beta/router-limit.sh's LIMIT and SLICE. Their caps inside it may add up to more.
SHARED_ROUTERS_MB = 5120
SHARED_SLICE = "system-rmrouters.slice"
# The startup peak (resident plus the largest one-shot) must leave the host at least this much.
PEAK_MARGIN_GB = 0.39

# OWNER-DECISIONS 367.2: two route plans at once. src/config/settings.py derives the
# pools from WEB_CONCURRENCY; these mirror its arithmetic (tests/test_beta_overlay.py
# reads GEOCODE_CONCURRENCY out of settings.py so the two cannot drift).
MAX_GUNICORN_WORKERS = 6
GEOCODE_CONCURRENCY = 2


def routing_concurrency(workers: int) -> int:
    return max(1, workers - 2 - GEOCODE_CONCURRENCY)


def tile_concurrency(workers: int) -> int:
    return max(1, workers - 1 - routing_concurrency(workers) - GEOCODE_CONCURRENCY)


# Below Docker's default of 1024, so the other sites win CPU contention; and an OOM
# score that makes a host-wide OOM prefer a RouteMaker process.
DEFAULT_CPU_SHARES = 1024
MIN_OOM_SCORE_ADJ = 500

# The production check charges 700 MB per Valhalla worker, a documented policy
# figure that was never measured. For the beta, the measurement exists: the
# standard router used 666 MiB at its 2-worker idle with the 500 MiB tiles.tar
# mapped (docker stats, 2026-10-04), so the workers themselves are well under
# 100 MiB each and the rest is file pages the kernel reclaims instead of killing
# the container for. 300 MB per worker is three times that, and two workers at
# 300 MB fit a 768 MB cap with the archive's working set beside them. Unchanged for the
# smaller worker set of 2026-12-13 (our default, unmeasured): the standard router's 3 workers
# need 900 MB of its 2560M less the map's 1280M, Road Bike's 2 need 600 MB of its 600M, and each
# has a cpu a worker.
BETA_VALHALLA_PER_WORKER_MEMORY_MB = 300

# Photon: JVM heap, plus direct buffers (which must be capped with
# -XX:MaxDirectMemorySize: HotSpot's default is the max heap), plus the rest of the
# native footprint (metaspace, code cache, thread stacks, GC structures) must fit the
# cap. 192 MB for the rest is an estimate for ~100 threads that the first smoke run
# should confirm (docs/BETA-RUNBOOK.md, step 8).
PHOTON_OTHER_NATIVE_MB = 192

# PostgreSQL: shared_buffers is a fixed carve-out of the cap; the backends'
# work_mem, maintenance_work_mem and the OS cache all share the rest.
POSTGRES_MAX_SHARED_BUFFERS_FRACTION = 0.30

_UNITS = {"B": 1, "K": 1024, "M": 1024**2, "G": 1024**3}


def parse_bytes(value) -> int:
    """`1258291200` (as `docker compose config` prints it), `"768M"` or `1.2G`."""
    text = str(value).strip().upper()
    if text.endswith("IB"):  # 768MiB
        text = text[:-2]
    elif text.endswith("B") and len(text) > 1 and text[-2] in "KMG":  # 768MB
        text = text[:-1]
    if text and text[-1] in "KMG":
        return int(float(text[:-1]) * _UNITS[text[-1]])
    return int(float(text))


def mib(n: int) -> float:
    return n / 1024**2


def limits(service: dict) -> dict:
    return service.get("deploy", {}).get("resources", {}).get("limits", {})


def _env(service: dict) -> dict:
    env = service.get("environment") or {}
    if isinstance(env, list):  # "K=V" form
        return dict(item.split("=", 1) for item in env if "=" in item)
    return {k: ("" if v is None else str(v)) for k, v in env.items()}


def _published(service: dict) -> list[dict]:
    """Published ports as dicts, whether compose rendered them long or short form."""
    out = []
    for port in service.get("ports") or []:
        if isinstance(port, dict):
            out.append(port)
            continue
        parts = str(port).split(":")
        host_ip = parts[0] if len(parts) == 3 else ""
        out.append(
            {
                "host_ip": host_ip,
                "published": parts[-2] if len(parts) >= 2 else "",
                "target": parts[-1],
            }
        )
    return out


def _flags(command) -> list[str]:
    return [str(c) for c in command] if isinstance(command, list) else str(command or "").split()


def check_services(services: dict) -> list[str]:
    problems: list[str] = []
    names = set(services)
    for name in sorted(FORBIDDEN_SERVICES & names):
        problems.append(f"{name}: must not be part of the beta stack (park it behind a profile)")
    for name in sorted(EXPECTED_SERVICES - names):
        problems.append(f"{name}: missing from the beta stack")
    for name in sorted(names - EXPECTED_SERVICES - OPTIONAL_SERVICES - FORBIDDEN_SERVICES):
        problems.append(
            f"{name}: not a service the beta expects (add it to EXPECTED_SERVICES deliberately)"
        )
    return problems


def check_yield(services: dict) -> list[str]:
    """cpu_shares below the default and a raised oom_score_adj on every service."""
    problems: list[str] = []
    for name, service in services.items():
        shares = service.get("cpu_shares")
        if shares is None or not 2 <= int(shares) < DEFAULT_CPU_SHARES:
            problems.append(
                f"{name}: cpu_shares {shares!r} is not below Docker's default "
                f"{DEFAULT_CPU_SHARES} (the host's other sites must win CPU contention)"
            )
        oom = service.get("oom_score_adj")
        if oom is None or int(oom) < MIN_OOM_SCORE_ADJ:
            problems.append(
                f"{name}: oom_score_adj {oom!r} is under {MIN_OOM_SCORE_ADJ} (a host-wide OOM "
                "must prefer a RouteMaker process over another site's)"
            )
    return problems


def check_limits(services: dict) -> list[str]:
    problems: list[str] = []
    for name, service in services.items():
        lim = limits(service)
        if "memory" not in lim:
            problems.append(f"{name}: no memory limit")
            continue
        if "cpus" not in lim:
            problems.append(f"{name}: no CPU limit")
        swap = service.get("memswap_limit")
        if swap is None:
            problems.append(
                f"{name}: no memswap_limit (a container could borrow swap past its cap)"
            )
        elif parse_bytes(swap) != parse_bytes(lim["memory"]):
            problems.append(
                f"{name}: memswap_limit {mib(parse_bytes(swap)):.0f} MiB differs from its "
                f"{mib(parse_bytes(lim['memory'])):.0f} MiB memory limit"
            )
    return problems


def check_ports(services: dict) -> list[str]:
    problems: list[str] = []
    for name, service in services.items():
        ports = _published(service)
        if not ports:
            continue
        if name != "api":
            problems.append(f"{name}: publishes a port, and only the api may")
            continue
        for port in ports:
            if str(port.get("host_ip", "")) != "127.0.0.1":
                problems.append(
                    f"api: port {port.get('published')} is not bound to 127.0.0.1 "
                    f"(host_ip={port.get('host_ip')!r})"
                )
    if "api" in services and not _published(services["api"]):
        problems.append("api: publishes no port, so nginx has nothing to proxy to")
    return problems


def shared_routers(services: dict) -> set[str]:
    """The routers held together by the slice's one limit."""
    return {
        n
        for n, s in services.items()
        if n.startswith("valhalla-") and s.get("cgroup_parent") == SHARED_SLICE
    }


def check_shared_limit(services: dict) -> list[str]:
    """All the routers in the slice or none, nothing else in it, and no other cgroup parent: one
    router left out would be counted, and could grow, beside the other seven's 5 GiB."""
    shared = shared_routers(services)
    problems = [
        f"{n}: cgroup_parent {s['cgroup_parent']!r}; only the routers have one, and only "
        f"{SHARED_SLICE} (compose.beta.routers.yaml)"
        for n, s in sorted(services.items())
        if s.get("cgroup_parent") and n not in shared
    ]
    if shared:
        problems += [
            f"{n}: outside {SHARED_SLICE} while other routers share its limit"
            for n in sorted(services)
            if n.startswith("valhalla-") and n not in shared
        ]
        problems += [
            f"{n}: its cap is over the {SHARED_ROUTERS_MB} MiB the routers share"
            for n in sorted(shared)
            if "memory" in limits(services[n])
            and parse_bytes(limits(services[n])["memory"]) > SHARED_ROUTERS_MB * 1024**2
        ]
    elif "longtrips" in services:
        problems.append("longtrips: only with the routers' shared limit (router-limit.sh install)")
    return problems


def resident_bytes(services: dict) -> int:
    shared = shared_routers(services)
    return sum(
        parse_bytes(limits(s)["memory"])
        for n, s in services.items()
        if n not in ONE_SHOT and n not in shared and "memory" in limits(s)
    ) + (SHARED_ROUTERS_MB * 1024**2 if shared else 0)


def peak_bytes(services: dict) -> int:
    """The resident total plus the largest one-shot: `up -d api` runs migrate before the
    api starts, but a `run --rm --no-deps migrate ./manage.py ...` runs beside everything."""
    one_shots = [
        parse_bytes(limits(s)["memory"])
        for n, s in services.items()
        if n in ONE_SHOT and "memory" in limits(s)
    ]
    return resident_bytes(services) + max(one_shots, default=0)


def map_room_bytes(services: dict) -> int:
    """What the standard router's cap holds beyond its old one: pages of its map file. Nothing
    with the shared limit, which counts whole."""
    if shared_routers(services):
        return 0
    cap = limits(services.get("valhalla-standard", {})).get("memory")
    if cap is None:
        return 0
    over = parse_bytes(cap) - STANDARD_WITHOUT_MAP_ROOM_MB * 1024**2
    return min(max(0, over), MAX_MAP_ROOM_MB * 1024**2)


def check_budget(services: dict) -> list[str]:
    problems: list[str] = []
    resident_gb = resident_bytes(services) / 1024**3
    if resident_gb > MAX_RESIDENT_GB:
        problems.append(
            f"resident total {resident_gb:.2f} GiB exceeds the beta's "
            f"{MAX_RESIDENT_GB:g} GiB ceiling (the host has about {HOST_AVAILABLE_GB} GiB "
            "available); lower another cap before adding a service"
        )
    peak_gb = (peak_bytes(services) - map_room_bytes(services)) / 1024**3
    if peak_gb > HOST_AVAILABLE_GB - PEAK_MARGIN_GB:
        problems.append(
            "startup peak (resident less map pages, plus the largest one-shot) "
            f"{peak_gb:.2f} GiB leaves under {PEAK_MARGIN_GB:g} GiB of the host's "
            f"{HOST_AVAILABLE_GB} GiB available"
        )
    return problems


def check_runtime_settings(services: dict) -> list[str]:
    problems: list[str] = []
    api_env = _env(services.get("api", {}))
    try:
        workers = int(api_env.get("WEB_CONCURRENCY", ""))
    except ValueError:
        problems.append(f"api: WEB_CONCURRENCY is not a number: {api_env.get('WEB_CONCURRENCY')!r}")
    else:
        if workers > MAX_GUNICORN_WORKERS:
            problems.append(
                f"api: WEB_CONCURRENCY {workers} exceeds the beta's {MAX_GUNICORN_WORKERS}"
            )
        pools = routing_concurrency(workers) + GEOCODE_CONCURRENCY + tile_concurrency(workers)
        if workers < pools + 1:
            problems.append(
                f"api: WEB_CONCURRENCY {workers} leaves no worker free: routing "
                f"{routing_concurrency(workers)} + geocoding {GEOCODE_CONCURRENCY} + tiles "
                f"{tile_concurrency(workers)} = {pools}, so /healthz can go unanswered under load"
            )
    # rebuild is parked (not-in-beta), so it is checked only where it is rendered: with that
    # profile, or by a caller that renders it.
    for name in ("api", "worker", "longtrips", "migrate", "rebuild"):
        if name in services and _env(services[name]).get("WEEKLY_REBUILD_PAUSED") != "1":
            problems.append(
                f"{name}: WEEKLY_REBUILD_PAUSED must be 1 (a rebuild started here by mistake "
                "must only record a pause; nothing builds on the beta's shared host)"
            )

    photon = services.get("photon")
    if photon is not None and "memory" in limits(photon):
        text = " ".join(_flags(photon.get("command")))
        match = re.search(r"-Xmx(\d+)([mMgG])", text)
        if not match:
            problems.append(
                "photon: the command sets no -Xmx, so the JVM sizes its heap from the host's RAM"
            )
        else:
            heap_mb = int(match.group(1)) * (1024 if match.group(2).lower() == "g" else 1)
            cap_mb = mib(parse_bytes(limits(photon)["memory"]))
            direct = re.search(r"-XX:MaxDirectMemorySize=([0-9]+)([mMgG])", text)
            if not direct:
                problems.append(
                    "photon: no -XX:MaxDirectMemorySize, so direct buffers may grow to the "
                    "size of the heap on top of it"
                )
            else:
                direct_mb = int(direct.group(1)) * (1024 if direct.group(2).lower() == "g" else 1)
                if heap_mb + direct_mb + PHOTON_OTHER_NATIVE_MB > cap_mb:
                    problems.append(
                        f"photon: -Xmx{heap_mb}m plus {direct_mb} MB direct buffers plus "
                        f"{PHOTON_OTHER_NATIVE_MB} MB other native memory exceeds its "
                        f"{cap_mb:.0f} MB cap"
                    )
        if "-XX:+ExitOnOutOfMemoryError" not in text:
            problems.append(
                "photon: no -XX:+ExitOnOutOfMemoryError (a Java OOM should exit and restart)"
            )

    postgis = services.get("postgis")
    if postgis is not None and "memory" in limits(postgis):
        flags = _flags(postgis.get("command"))
        buffers = next((f.split("=", 1)[1] for f in flags if f.startswith("shared_buffers=")), None)
        if buffers is None:
            problems.append(
                "postgis: shared_buffers is not set (the 128 MB default is not sized to this cap)"
            )
        else:
            cap = parse_bytes(limits(postgis)["memory"])
            if parse_bytes(buffers) > cap * POSTGRES_MAX_SHARED_BUFFERS_FRACTION:
                problems.append(
                    f"postgis: shared_buffers={buffers} is over "
                    f"{POSTGRES_MAX_SHARED_BUFFERS_FRACTION:.0%} of its cap"
                )
    return problems


def check_valhalla(services: dict) -> list[str]:
    """The production check's own function, fed the beta's limits as `NNNM` strings
    and with the per-worker figure swapped for the measured one. The standard router's map
    room is not the workers' to use."""

    def own(name: str, service: dict) -> int:
        room = map_room_bytes(services) if name == "valhalla-standard" else 0
        return parse_bytes(limits(service)["memory"]) - room

    translated = {
        name: {
            "command": service.get("command"),
            "deploy": {
                "resources": {
                    "limits": {
                        "memory": f"{mib(own(name, service)):.0f}M",
                        "cpus": str(limits(service).get("cpus", "1")),
                    }
                }
            },
        }
        for name, service in services.items()
        if name.startswith("valhalla-") and "memory" in limits(service)
    }
    original = production.VALHALLA_PER_WORKER_MEMORY_MB
    production.VALHALLA_PER_WORKER_MEMORY_MB = BETA_VALHALLA_PER_WORKER_MEMORY_MB
    try:
        return production.check_valhalla_worker_counts(translated)
    finally:
        production.VALHALLA_PER_WORKER_MEMORY_MB = original


# How `docker compose config` writes bind.create_host_path depends on the Compose version, and the
# two known schemes are mirror images, so a missing key means opposite things:
#   "explicit"   (Compose v5.3.1 here): the short `src:dst` form renders `bind: {}` and a long
#                form with `create_host_path: false` renders the false; a missing key means TRUE.
#   "omit-false" (older Compose, as CI's renders: the key is a plain omitempty bool): the short
#                form renders `create_host_path: true` and false is dropped; missing means FALSE.
#                In this scheme the render check alone is NOT sufficient (a long bind with no
#                `bind:` mapping also renders without the key, and Compose sends it as a legacy
#                Bind, which creates): check_source_binds, which reads the files, is what holds.
# bind_semantics() finds out which one the installed Compose uses, by rendering a probe file
# with both forms, and refuses a Compose whose render cannot tell them apart. What the engine
# then does is proved on the server itself (docs/BETA-RUNBOOK.md, step 8, "Binds that refuse a
# missing source"), which is the authority: the render only says what Compose will ask for.
BIND_SEMANTICS = ("explicit", "omit-false")
_MISSING = object()


def semantics_from_render(services: dict) -> str:
    """From the probe's render: service `p`, the short bind on /s, the long false one on /l."""
    volumes = {v.get("target"): v for v in services["p"].get("volumes") or []}

    def value(target):
        return (volumes[target].get("bind") or {}).get("create_host_path", _MISSING)

    short, long_false = value("/s"), value("/l")
    if long_false is False:
        return "explicit"
    if long_false is _MISSING and short is True:
        return "omit-false"
    raise RenderFailed(
        "this Compose renders bind.create_host_path so that a bind which creates its source cannot "
        f"be told from one that refuses (short form {short!r}, long false form {long_false!r}); "
        "the beta's /data safeguard cannot be checked with it: report `docker compose version`"
    )


def bind_semantics(env: dict | None = None) -> str:
    """Render a two-bind probe with the installed Compose (no daemon, no container)."""
    probe = (
        "services:\n"
        "  p:\n"
        "    image: probe\n"
        "    volumes:\n"
        "      - /rmbeta-probe/short:/s\n"
        "      - type: bind\n"
        "        source: /rmbeta-probe/long\n"
        "        target: /l\n"
        "        bind: { create_host_path: false }\n"
    )
    if env is None:
        env = {
            k: v
            for k, v in os.environ.items()
            if k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG")
        }
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "compose.yaml").write_text(probe)
        done = subprocess.run(
            ["docker", "compose", "-f", "compose.yaml", "--env-file", "/dev/null", "config"],
            cwd=tmp,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    if done.returncode != 0:
        raise RenderFailed(f"rendering the create_host_path probe failed:\n{done.stderr}")
    return semantics_from_render(yaml.safe_load(done.stdout)["services"])


def _creates_host_path(volume, semantics: str = "explicit") -> bool:
    """Whether Compose will ask the engine to create a missing bind source, read from a rendered
    volume under the given render scheme (above). An unrendered short string creates it."""
    if not isinstance(volume, dict):
        return True
    value = (volume.get("bind") or {}).get("create_host_path", _MISSING)
    if value is _MISSING:
        return semantics == "explicit"
    return value is not False


class _SourceLoader(yaml.SafeLoader):
    """safe_load plus compose's `!reset` and `!override` tags, read as the value they carry."""


def _compose_tag(loader, node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


for _tag in ("!reset", "!override"):
    _SourceLoader.add_constructor(_tag, _compose_tag)

# Parked behind not-in-beta: never started, so their base-file short binds stay as they are.
PARKED = {"caddy", "rebuild"}


def check_source_binds(repo: Path = REPO) -> list[str]:
    """The rule read from the files themselves, whatever the installed Compose renders: every
    bind the base file gives a service the beta runs is restated in compose.beta.yaml, at the same
    target, in the long form with `bind: { create_host_path: false }`."""
    base = yaml.safe_load((repo / "compose.yaml").read_text())["services"]
    overlay = yaml.load((repo / "compose.beta.yaml").read_text(), Loader=_SourceLoader)["services"]  # noqa: S506
    problems: list[str] = []
    # Every service the beta runs, not only those the overlay names: under the "omit-false" render
    # scheme a long bind with no `bind:` mapping reads as "does not create", yet Compose sends it as
    # a legacy Bind, which does; so the render check is not enough there, and a beta service with
    # base binds that the overlay forgot must be caught here. The parked ones never start.
    for name in sorted((EXPECTED_SERVICES | OPTIONAL_SERVICES) - PARKED):
        service = overlay.get(name) or {}
        mine = {}
        for volume in service.get("volumes") or []:
            if not isinstance(volume, dict):
                problems.append(f"compose.beta.yaml {name}: {volume!r} is in the short form")
                continue
            mine[volume.get("target")] = volume
            if (
                volume.get("type") == "bind"
                and (volume.get("bind") or {}).get("create_host_path") is not False
            ):
                problems.append(
                    f"compose.beta.yaml {name}: the bind on {volume.get('target')} lacks "
                    "`bind: { create_host_path: false }`"
                )
        for volume in (base.get(name) or {}).get("volumes") or []:
            target = volume.get("target") if isinstance(volume, dict) else str(volume).split(":")[1]
            if target not in mine:
                problems.append(
                    f"compose.beta.yaml {name}: the base file's bind on {target} is not restated "
                    "(it would keep the short form, which creates a missing source)"
                )
    return problems


def check_source_limit(repo: Path = REPO) -> list[str]:
    """The larger caps and the slice come together, and only from compose.beta.routers.yaml, which
    beta-compose.sh leaves out where the limit is not in force."""
    overlay = yaml.load((repo / "compose.beta.yaml").read_text(), Loader=_SourceLoader)["services"]  # noqa: S506
    return [
        f"compose.beta.yaml {name}: cgroup_parent belongs in compose.beta.routers.yaml only"
        for name, service in overlay.items()
        if service.get("cgroup_parent")
    ]


# Host folders a service may bind from outside DATA_ROOT, read-only, each for one service: the
# closure agent's identity token, kept fresh by the host (compose.beta.yaml, `worker`).
HOST_READ_ONLY = {"/run/anthropic-wif": "worker"}


def check_mounts(services: dict, data_root: str | None, semantics: str = "explicit") -> list[str]:
    """Binds come from DATA_ROOT or the repository, never the Docker socket, and never create
    their source: /data is mounted `nofail` on the server and Docker can start first, and a
    created source is an empty directory on the root disk (compose.beta.yaml, "Bind mounts
    never create their source")."""
    problems: list[str] = []
    roots = [r for r in (data_root, str(REPO)) if r]
    for name, service in services.items():
        for volume in service.get("volumes") or []:
            source = (
                volume.get("source", "") if isinstance(volume, dict) else str(volume).split(":")[0]
            )
            kind = volume.get("type", "bind") if isinstance(volume, dict) else "bind"
            if "docker.sock" in source:
                problems.append(f"{name}: mounts the Docker socket")
            allowed = (
                HOST_READ_ONLY.get(source) == name
                and isinstance(volume, dict)
                and volume.get("read_only") is True
                and not _creates_host_path(volume, semantics)
            )
            if (
                data_root
                and source.startswith("/")
                and not (source.startswith(data_root) or source.startswith(str(REPO)))
                and not allowed
            ):
                problems.append(
                    f"{name}: bind source {source} is outside DATA_ROOT and the checkout"
                )
            if (
                kind == "bind"
                and any(source.startswith(root) for root in roots)
                and _creates_host_path(volume, semantics)
            ):
                problems.append(
                    f"{name}: bind {source} would be created empty if missing (as this Compose "
                    f"renders it, scheme {semantics!r}); compose.beta.yaml must restate it in the "
                    "long form with `bind: { create_host_path: false }`, and if it already does, "
                    "this Compose does not honour the setting: report `docker compose version`"
                )
    return problems


def check_restart_and_debug(services: dict) -> list[str]:
    """The beta is a normal Linux host: every long-running service restarts unless-stopped
    (compose.yaml's RESTART_POLICY=no is for the Docker Desktop home machine and must never
    reach the server), and Django debug is off in every container that carries the setting."""
    problems: list[str] = []
    for name, service in sorted(services.items()):
        if name not in ONE_SHOT and service.get("restart") != "unless-stopped":
            problems.append(
                f"{name}: restart is {service.get('restart')!r}, not 'unless-stopped' "
                "(RESTART_POLICY must be unset or unless-stopped on the beta)"
            )
        debug = _env(service).get("DJANGO_DEBUG", "").strip().lower()
        if debug not in ("", "0", "false", "no", "off"):
            problems.append(f"{name}: DJANGO_DEBUG is {debug!r}; it must stay off on the beta")
    return problems


def check(
    compose: dict, data_root: str | None = None, bind_semantics: str = "explicit"
) -> list[str]:
    services = compose.get("services", {})
    return [
        *check_services(services),
        *check_limits(services),
        *check_yield(services),
        *check_ports(services),
        *check_budget(services),
        *check_shared_limit(services),
        *check_runtime_settings(services),
        *check_restart_and_debug(services),
        *check_valhalla(services),
        *check_mounts(services, data_root, bind_semantics),
    ]


def table(compose: dict) -> str:
    services = compose.get("services", {})
    # The first column fits the longest name (valhalla-paved-weekend is 22), so every row lines up.
    w = max([len("resident total"), *map(len, services)]) + 2
    rows = [f"{'service':<{w}}{'memory MiB':>12}{'cpus':>7}"]
    for name in sorted(services):
        lim = limits(services[name])
        if "memory" not in lim:
            continue
        note = "  (one-shot, not resident)" if name in ONE_SHOT else ""
        if name in shared_routers(services):
            note = f"  (inside the routers' shared {SHARED_ROUTERS_MB})"
        rows.append(
            f"{name:<{w}}{mib(parse_bytes(lim['memory'])):>12.0f}"
            f"{str(lim.get('cpus', '?')):>7}{note}"
        )
    total = resident_bytes(services)
    rows.append(
        f"{'resident total':<{w}}{mib(total):>12.0f}   = {total / 1024**3:.2f} GiB "
        f"of about {HOST_AVAILABLE_GB} GiB available"
    )
    peak = peak_bytes(services) - map_room_bytes(services)
    rows.append(
        f"{'startup peak':<{w}}{mib(peak):>12.0f}   = {peak / 1024**3:.2f} GiB "
        "(resident less map pages, plus the largest one-shot)"
    )
    return "\n".join(rows)


DUMMY_ENV = {
    "TAG": "check",
    "DATA_ROOT": "/data/routemaker",
    "DJANGO_SECRET_KEY": "dummy",
    "KEY_ENCRYPTION_KEY": "dummy",
    "PGPASSWORD": "dummy",
    "DJANGO_ALLOWED_HOSTS": "beta.example.org",
    "DJANGO_CSRF_TRUSTED_ORIGINS": "https://beta.example.org",
    "DISCORD_CLIENT_ID": "dummy",
    "DISCORD_REDIRECT_URI": "https://beta.example.org/auth/callback",
    "DISCORD_CLIENT_SECRET": "dummy",
}


def render(offroad: bool = False, shared: bool = False, long_trips: bool = False) -> dict:
    """`docker compose config` over the base and the overlay, with dummy values and
    an empty env file, so neither a local .env nor the caller's environment leaks in.
    `shared` adds the routers' shared limit, as beta-compose.sh does where it is in force."""
    with tempfile.NamedTemporaryFile("w", suffix=".env") as empty:
        command = [
            "docker",
            "compose",
            "-f",
            "compose.yaml",
            "-f",
            "compose.beta.yaml",
            *(["-f", "compose.beta.routers.yaml"] if shared else []),
            "--env-file",
            empty.name,
        ]
        if offroad:
            command += ["--profile", "offroad"]
        if long_trips:
            command += ["--profile", "longtrips"]
        command += ["config"]
        env = {
            k: v
            for k, v in os.environ.items()
            if k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG")
        }
        env.update(DUMMY_ENV)
        done = subprocess.run(
            command, cwd=REPO, env=env, capture_output=True, text=True, check=False
        )
    if done.returncode != 0:
        raise SystemExit(f"docker compose config failed:\n{done.stderr}")
    return yaml.safe_load(done.stdout)


def env_file_keys(path: Path) -> dict[str, str]:
    """KEY -> value for each assignment line, the last one winning, as compose reads it.
    The values are only ever looked at here, never printed."""
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'" + '"':
            value = value[1:-1]
        values[key] = value
    return values


# Set in .env, each of these would change what the wrapper renders behind its back:
# COMPOSE_PROFILES could switch on the not-in-beta profile, COMPOSE_FILE could add a file.
FORBIDDEN_ENV_KEYS = ("COMPOSE_PROFILES", "COMPOSE_FILE", "COMPOSE_PATH_SEPARATOR")


def check_env_file(values: dict[str, str]) -> list[str]:
    problems = [
        f".env: {key} is set; remove it (it changes which services or files compose uses)"
        for key in FORBIDDEN_ENV_KEYS
        if key in values
    ]
    if values.get("COMPOSE_PROJECT_NAME", "") != "routemaker-beta":
        problems.append(".env: COMPOSE_PROJECT_NAME must be routemaker-beta")
    # Empty counts as unset, as compose's ${RESTART_POLICY:-unless-stopped} and beta-compose.sh
    # treat it.
    if (values.get("RESTART_POLICY") or "unless-stopped") != "unless-stopped":
        problems.append(
            ".env: RESTART_POLICY must be unset, empty or unless-stopped on the beta "
            "(`no` is for the Docker Desktop home machine)"
        )
    if values.get("DJANGO_DEBUG"):
        problems.append(".env: DJANGO_DEBUG is set; remove it (debug stays off on the beta)")
    if "WEB_CONCURRENCY" in values:
        problems.append(
            ".env: WEB_CONCURRENCY has no effect on the beta (compose.beta.yaml sets it from "
            "BETA_WEB_CONCURRENCY); remove it so nobody is misled"
        )
    return problems


class RenderFailed(RuntimeError):
    """beta-compose.sh refused or compose failed; the message carries no .env value."""


def render_env_file(env_file: Path, offroad: bool = False, long_trips: bool = False) -> dict:
    """`beta-compose.sh config` with the server's own .env. Its output holds every secret
    in the file, so it is parsed here and never printed; on failure only the wrapper's own
    messages (which carry no values) are passed on."""
    command = ["sh", str(REPO / "scripts" / "beta" / "beta-compose.sh")]
    if offroad:
        command += ["--profile", "offroad"]
    if long_trips:
        command += ["--profile", "longtrips"]
    command += ["config"]
    env = {
        k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG")
    }
    env["BETA_ENV_FILE"] = str(env_file.resolve())
    done = subprocess.run(command, cwd=REPO, env=env, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        own = [line for line in done.stderr.splitlines() if line.startswith("beta-compose:")]
        detail = ("\n" + "\n".join(own)) if own else ""
        raise RenderFailed(
            f"rendering with {env_file} failed (exit {done.returncode}); compose's message is "
            "not shown because it can quote .env values: run "
            f"`scripts/beta/beta-compose.sh config --quiet` to read it yourself{detail}"
        )
    return yaml.safe_load(done.stdout)


# The wrapper runs compose under env -i with only PATH, HOME, DOCKER_HOST and DOCKER_CONFIG, and so
# does this checker's render; these would be dropped silently, so both refuse them instead.
REFUSED_DOCKER_ENV = ("DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")


def main(argv: list[str]) -> int:
    # The trail routers run on the beta once their tiles are there (2026-10-20), so the gate
    # counts them always; `--offroad` is still accepted, and changes nothing.
    offroad = True
    if "--env-file" in argv or any(a.startswith("--env-file=") for a in argv) or "--render" in argv:
        refused = [k for k in REFUSED_DOCKER_ENV if k in os.environ]
        if refused:
            print(
                f"beta compose: {', '.join(refused)} is set in the environment; unset it (the beta "
                "talks to the local engine, and the render passes only PATH, HOME, DOCKER_HOST and "
                "DOCKER_CONFIG)",
                file=sys.stderr,
            )
            return 2
    env_file: Path | None = None
    positional: list[str] = []
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg == "--env-file":
            if not rest:
                print("--env-file needs a path", file=sys.stderr)
                return 2
            env_file = Path(rest.pop(0))
        elif arg.startswith("--env-file="):
            env_file = Path(arg.split("=", 1)[1])
        elif not arg.startswith("--"):
            positional.append(arg)
    problems: list[str] = []
    data_root: str | None = None
    semantics = "explicit"
    rendering = env_file is not None or "--render" in argv
    if rendering:
        try:
            semantics = bind_semantics()
        except RenderFailed as failed:
            print(f"beta compose: {failed}", file=sys.stderr)
            return 1
        problems += check_source_binds() + check_source_limit()
    if env_file is not None:
        if not env_file.is_file():
            print(f"beta compose: cannot read {env_file}", file=sys.stderr)
            return 2
        values = env_file_keys(env_file)
        problems += check_env_file(values)
        data_root = values.get("DATA_ROOT") or None
        try:
            compose = render_env_file(
                env_file, offroad=offroad, long_trips=values.get("LONG_TRIPS") == "1"
            )
        except RenderFailed as failed:
            # The wrapper refuses some .env lines itself (RESTART_POLICY, DJANGO_DEBUG,
            # COMPOSE_FILE...); say which line first, then why the render stopped.
            for problem in problems:
                print(f"beta compose: {problem}", file=sys.stderr)
            print(f"beta compose: {failed}", file=sys.stderr)
            return 1
        services = compose.get("services", {})
        if "longtrips" in services and not shared_routers(services):
            # beta-compose.sh refuses to start it here, so a release need not wait for the limit.
            del services["longtrips"]
            print("LONG_TRIPS=1, but longtrips does not start without the routers' shared limit")
        # What compose will actually use, whatever form the .env line took (KEY: value, a
        # byte-order mark, a later duplicate): the line parser above can be fooled, this cannot.
        if compose.get("name") != "routemaker-beta":
            problems.append(
                f"the rendered project name is {compose.get('name')!r}, not 'routemaker-beta' "
                "(COMPOSE_PROJECT_NAME in .env); another project's containers could be touched"
            )
    elif "--render" in argv:
        compose = render(offroad=offroad)
        data_root = DUMMY_ENV["DATA_ROOT"]
    elif positional:
        compose = yaml.safe_load(Path(positional[0]).read_text())
    else:
        print(__doc__, file=sys.stderr)
        return 2
    problems += check(compose, data_root, semantics)
    print(table(compose))
    if env_file is None and "--render" in argv:
        compose = render(offroad=offroad, shared=True, long_trips=True)
        print(
            "\nwith LONG_TRIPS=1 and the routers' shared limit (scripts/beta/router-limit.sh):\n"
            + table(compose)
        )
        problems += [f"shared limit: {p}" for p in check(compose, data_root, semantics)]
    for problem in problems:
        print(f"beta compose: {problem}", file=sys.stderr)
    if not problems:
        print("beta compose: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
