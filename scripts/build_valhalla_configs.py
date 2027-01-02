#!/usr/bin/env python3
"""Generate the Valhalla service configs, one a variant, from upstream's own defaults.

Valhalla reads many keys with no default and throws at startup when one is
absent: valhalla_service alone reads httpd.service.listen, httpd.service.loopback,
httpd.service.interrupt, httpd.service.timeout_seconds and the three worker
proxies that way. The hand-written configs this replaces carried 35 keys against
upstream's 180, so every service would have died on its first read - one key per
restart, in a loop, behind `restart: unless-stopped`.

Rather than chase the list, the defaults come from the pinned upstream generator
in valhalla/vendor and RouteMaker's overrides are merged on top. Upstream's own
default set is the definition of complete, and it stays complete across an
upgrade: re-vendor, re-run, read the diff.

Run: python scripts/build_valhalla_configs.py
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VENDOR = REPO / "valhalla" / "vendor" / "valhalla_build_config.py"

# The variants differ in their extract, not in their behaviour: variant
# behaviour belongs in the tags, and nothing in these configs encodes any. But
# they cannot share a tile directory. valhalla_build_tiles has no tile-directory
# option on its command line - it reads mjolnir.tile_dir - so configs naming
# one directory are builds overwriting each other, and only the last variant's
# graph survives. Each variant therefore names its own directory, and the test
# asserts the files differ in exactly that.
VARIANTS = ("standard", "no-trail", "ebike", "weekend", "offroad", "mtb", "paved", "paved-weekend")

# Where a variant's served tiles live, as both the rebuild container and the
# serving container see them: DATA_ROOT is mounted at /data in the first and
# `${DATA_ROOT}/tiles/<variant>/current` at this same path in the second, so
# one path names one file in both. `current` is a symlink the rebuild replaces
# at promotion; the build itself writes to a dated sibling through a derived
# config (pipeline/tiles.py) and never to this path.
TILE_ROOT = "/data/tiles/{variant}/current"

# The elevation directory. Skadi reads it from the top-level additional_data
# key and nowhere else: valhalla_build_tiles' elevation builder is constructed
# from config.get_child("additional_data"), and there is no read of a
# mjolnir.additional_data in 3.5.1 or 3.6.3. An earlier version of this file set both and
# claimed both were needed, and its test asserted the one that is read by
# nothing. Baking weighted_grade at build time is what this key is for:
# without it, use_hills is inert on every preset that sets it and the Mass Ride
# grade cap has no max_grade to read.
ELEVATION_DIR = "/data/elevation"

OVERRIDES: dict = {
    # From 3.7.0 every program configures its logger from this one top-level
    # section (valhalla/valhalla#5976; src/midgard/logging.cc, ConfigureFromPtree
    # at 3.9.1) and reads no module's own `logging`. Upstream's default turns
    # colour on, which would put ANSI escapes into the build log the pipeline
    # reads ("Using LUA script:") and into the containers' logs. The module-level
    # `logging` sections this file used to set are read by nothing now, and
    # neither 3.6.3 nor 3.9.1 reads `long_request` at all: no Valhalla source
    # file names it, so there is no slow-request log that could carry a rider's
    # locations (OWNER-DECISIONS 395).
    "logging": {"type": "std_out", "color": False},
    "mjolnir": {
        # The key that matters most. An unrecognised or misplaced Lua key makes
        # Valhalla fall back silently to its compiled-in transform, dropping
        # every derived tag while routing merely looks slightly off. Verified
        # against the pinned source: valhalla_build_tiles passes
        # config.get_child("mjolnir") into every parse stage, and
        # PBFGraphParser's get_lua reads graph_lua_name from that subtree.
        "graph_lua_name": "/conf/lua/graph.lua",
        "hierarchy": True,
        "shortcuts": True,
        "concurrency": 4,
        # Router memory (router-memory-2026-12-17 in the project files). The routers read tiles.tar
        # through an mmap, so each cached tile costs one pointer and counts as 1 KB: 64 MB still
        # holds 65,536 tiles, far more than a graph has, and only shrinks the cache's reserve. The
        # simple cache is a hash map; the default flat cache allocates an 8.5 MB index per reader,
        # two readers per worker. Both caches hand back the same tiles.
        "max_cache_size": 64 * 1024 * 1024,
        "use_simple_mem_cache": True,
    },
    "thor": {
        # A search's label arrays are freed after each request instead of being kept at their
        # high-water mark per thread. The reserves are capacity only: the arrays grow on demand,
        # so no search is cut short and routes do not change. They are large so that a long search
        # is not copied from array to array as it grows. That costs address space, not memory,
        # only while compose.yaml's MALLOC_MMAP_THRESHOLD_ (x-router-env) gives each array its own
        # mapping: change the two together. The three sizes are our defaults.
        "clear_reserved_memory": True,
        "max_reserved_labels_count_astar": 2000000,
        "max_reserved_labels_count_bidir_astar": 4000000,
        "max_reserved_labels_count_dijkstras": 8000000,
        # Reserved once per location and direction in a matrix, so smaller.
        "max_reserved_labels_count_bidir_dijkstras": 100000,
    },
    "additional_data": {"elevation": ELEVATION_DIR},
    "loki": {
        # trace_attributes is what the stats block comes from; without it every
        # route reports nothing. sources_to_targets is the riding-time matrix
        # "Best order" orders a ride's stops by past ten stops, or when the legs'
        # costs fail (OWNER-DECISIONS 449, core.stoporder). height gives a leg drawn in
        # Plan's manual mode its elevations (v0.9.1, core.routing._drawn). isochrone draws
        # Reach's rings (core.reach, Stephen 2026-11-04).
        "actions": [
            "route",
            "trace_route",
            "trace_attributes",
            "locate",
            "status",
            "sources_to_targets",
            "height",
            "isochrone",
        ],
        "service_defaults": {"radius": 0, "minimum_reachability": 50},
    },
    "service_limits": {
        # max_locations: the route API's MAX_POINTS (200, Stephen 2026-11-18: "remove this
        # limit") and room for a loop's way back; upstream's default is 50. Run plans on foot
        # and a bikeshare trip's rides on bikeshare, so those two take the same.
        "bicycle": {
            "max_distance": 500000.0,
            "max_locations": 210,
            "max_matrix_distance": 200000.0,
        },
        "pedestrian": {"max_locations": 210},
        "bikeshare": {"max_locations": 210},
        "max_exclude_locations": 200,
        # The "ATV trails" switch (the owner, 2026-12-24: "Have a switch, by default off to add
        # atv trails too"): with it off, a Mountain Bike ride asks `exclude_tolls` where the map
        # marks such trails (`core.routing._atv_marked`), and lua/graph.lua makes an ATV trail
        # the graph's only toll edge. Valhalla 3.9.1 honors that hard exclusion only where this
        # allows it (loki warns 208 and is meant to drop it otherwise).
        "allow_hard_exclusions": True,
        # The default caps total perimeter at 10 km and rejects the whole request
        # past it rather than degrading, so a busy week of closures would start
        # failing requests silently.
        "max_exclude_polygons_length": 50000,
        # The vertices, counted over all the polygons of a request (upstream's default 100).
        # A closure's ring is up to 25 vertices since curved roads keep their curve (audit
        # 2026-10-29), so 100 took about four, and the rest were only warned of. 1,000 leaves
        # the perimeter above as the limit that binds: about 20 curved closures of 1.25 km fill
        # it at about 460 vertices, with room left for the roads the rider marked closed and
        # the dirt-trail strips. Must equal `routemaker.workzones.MAX_VERTICES`, which the
        # planner fits its rings to (tests/test_valhalla_config.py).
        "max_exclude_polygons_vertices": 1000,
        # Layer 4 candidate generation uses per-leg alternates.
        "max_alternates": 3,
        # A plan reads every routed leg's stress from its trace (`core.routing.trace_leg`), so
        # the trace takes the longest leg the route API answers: up to its 200 km of straight
        # line (`core.api.MAX_SPAN_M`) routed at up to 2.5 times that
        # (`core.routing.TRACE_MAX_ROUTED_M`). At 200 km a leg of about 155 km of straight
        # line came back unrated (review 2026-12-02, R1). The points scale with it, from
        # 32,000 at 200 km. Past 200 km (`CLOSE_SNAP_ONLY_M`) a leg is asked in
        # windows of about 50 miles, so none needs the 500 km now. GPX files keep their own 200 km
        # (`core.follow`).
        "trace": {"max_shape": 80000, "max_distance": 500000.0},
    },
    "httpd": {
        "service": {
            "listen": "tcp://*:8002",
            "loopback": "ipc:///tmp/loopback",
            "interrupt": "ipc:///tmp/interrupt",
            # Upstream's default is -1, read into a uint32_t, which is no timeout
            # at all. Layer 4 issues a candidate set per request; one wedged
            # candidate holding a worker forever would take the latency bound
            # down with it, so a request that has not finished in time is abandoned
            # instead. Past the api's longest wait for one call
            # (`core.routing.LONG_ROUTER_TIMEOUT_S`, 45 s): at 30 the router dropped a long
            # ride's leg the api was still waiting for (review speed-3).
            "timeout_seconds": 47,
        }
    },
}


# The standard graph alone searches a trip of any length whole (`core.routing.whole_way`;
# Virginia to Maine is about 1,600 km in straight lines). One such search holds one to two
# gigabytes, and only that router has the memory. The api still refuses over 200 km
# (`core.api.MAX_SPAN_M`). The time is past `core.routing.WHOLE_WAY_TIMEOUT_S`.
STANDARD_LIMITS: dict = {
    "service_limits": {"bicycle": {"max_distance": 2000000.0}},
    "httpd": {"service": {"timeout_seconds": 120}},
}


def load_upstream_defaults() -> dict:
    """Upstream's default config, with its Optional-typed keys dropped.

    The generator represents a key with no default as an `Optional` instance and
    omits it from the output, which is what running it with no arguments
    produces. Importing rather than shelling out keeps the failure legible if a
    re-vendor changes its shape.
    """
    spec = importlib.util.spec_from_file_location("valhalla_build_config", VENDOR)
    if spec is None or spec.loader is None:  # pragma: no cover - vendored file is present
        raise RuntimeError(f"cannot load the vendored generator at {VENDOR}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def strip(node):
        if isinstance(node, dict):
            return {
                key: strip(value)
                for key, value in node.items()
                if not isinstance(value, module.Optional)
            }
        return node

    return strip(copy.deepcopy(module.config))


def merge(base: dict, overrides: dict) -> dict:
    """Recursive merge. An override replaces a leaf and extends a subtree."""
    out = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def variant_overrides(variant: str) -> dict:
    """The part of the config that is genuinely per variant: its tile paths, and the standard
    graph's limits."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    root = TILE_ROOT.format(variant=variant)
    return {
        **(STANDARD_LIMITS if variant == "standard" else {}),
        "mjolnir": {
            "tile_dir": f"{root}/tiles",
            "tile_extract": f"{root}/tiles.tar",
            "admin": f"{root}/admin.sqlite",
            "timezone": f"{root}/tz_world.sqlite",
        },
    }


def build(variant: str) -> dict:
    return merge(merge(load_upstream_defaults(), OVERRIDES), variant_overrides(variant))


def render(config: dict) -> str:
    return json.dumps(config, indent=2, sort_keys=True) + "\n"


def main() -> int:
    for variant in VARIANTS:
        path = REPO / "valhalla" / f"valhalla-{variant}.json"
        path.write_text(render(build(variant)))
        print(f"wrote {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
