"""Valhalla configuration.

The one that matters most is the Lua key. An unrecognised or misplaced
configuration key makes Valhalla fall back silently to its compiled-in graph.lua,
dropping every derived tag while routing merely looks slightly off. The key was
verified against the Valhalla source: valhalla_build_tiles passes
config.get_child("mjolnir") into every parse stage and PBFGraphParser's get_lua
reads graph_lua_name from that subtree.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

CONFIGS = sorted((Path(__file__).resolve().parents[1] / "valhalla").glob("*.json"))


@pytest.fixture(params=CONFIGS, ids=lambda p: p.stem)
def config(request) -> dict:
    return json.loads(request.param.read_text())


def test_there_is_a_config_per_tile_variant() -> None:
    assert {p.stem for p in CONFIGS} == {
        "valhalla-standard",
        "valhalla-no-trail",
        "valhalla-ebike",
        "valhalla-weekend",
        "valhalla-offroad",
        "valhalla-mtb",
        "valhalla-paved",
        "valhalla-paved-weekend",
    }


def test_lua_key_is_a_direct_child_of_mjolnir(config: dict) -> None:
    """Not nested under mjolnir.logging. A misplaced key fails silently."""
    assert "graph_lua_name" in config["mjolnir"]
    assert "graph_lua_name" not in config["mjolnir"].get("logging", {})


def test_elevation_directory_is_configured(config: dict) -> None:
    """Caching HGT tiles is not the same as using them. Without the elevation
    directory at tile build, weighted_grade is never baked onto edges, use_hills
    is inert on every preset that sets it, and the Mass Ride grade cap has no
    max_grade to read.

    The key Valhalla reads is the top-level `additional_data.elevation`: the
    elevation builder is constructed from config.get_child("additional_data"),
    and nothing in 3.5.1 reads a `mjolnir.additional_data`. The earlier version
    of this test asserted the one under mjolnir - a key read by nothing - and
    the generator wrote both and claimed both were needed.
    """
    assert config["additional_data"]["elevation"] == "/data/elevation"
    assert "additional_data" not in config["mjolnir"], (
        "a key read by nothing invites the assumption"
    )


def test_each_variant_names_its_own_tile_directory() -> None:
    """valhalla_build_tiles has no tile-directory option: the directory comes
    from mjolnir.tile_dir and nowhere else. Three configs naming one directory
    were three builds overwriting each other, so only the last variant's graph
    survived - the no-trail and e-bike variants existed on disk for the
    duration of a build and never afterwards. The earlier test compared each
    file to the generator's output for that variant, which the generator
    ignored, so it could not fail.
    """
    configs = {p.stem.removeprefix("valhalla-"): json.loads(p.read_text()) for p in CONFIGS}
    texts = {p.stem: p.read_text() for p in CONFIGS}
    for a in texts:
        for b in texts:
            if a < b:
                assert texts[a] != texts[b], f"{a} and {b} are byte-identical"

    for key in ("tile_dir", "tile_extract", "admin", "timezone"):
        values = {variant: c["mjolnir"][key] for variant, c in configs.items()}
        assert len(set(values.values())) == len(values) == 8, f"{key} is shared: {values}"
        for variant, value in values.items():
            assert value.startswith(f"/data/tiles/{variant}/current/"), (
                f"{variant}: {key} = {value} is not under its own variant's directory"
            )


def test_exclude_polygon_limit_is_raised_above_the_default(config: dict) -> None:
    """The default caps total perimeter at 10 km and rejects the whole request
    past it rather than degrading, so a busy week of closures would start
    failing requests silently."""
    assert config["service_limits"]["max_exclude_polygons_length"] > 10_000


def test_the_planner_fits_closures_to_the_routers_own_polygon_limits(config: dict) -> None:
    """The planner fits closures, the rider's closed roads and the dirt-trail strips to these
    limits and warns of the rest. Below them the router refuses the request; above them
    closures it could route round are only warned of."""
    from routemaker import workzones

    limits = config["service_limits"]
    assert limits["max_exclude_polygons_vertices"] == workzones.MAX_VERTICES
    assert limits["max_exclude_polygons_length"] == workzones.MAX_PERIMETER_M


def test_a_dozen_curved_closures_fit_the_routers_polygon_budget(config: dict) -> None:
    """A closure on a curved road keeps its curve, a ring of up to 25 vertices: upstream's
    default of 100 vertices took about four, and the rest were only warned of."""
    from routemaker import workzones

    longest_ring = 2 * workzones.MAX_LINE_POINTS + 1
    assert config["service_limits"]["max_exclude_polygons_vertices"] >= 12 * longest_ring


def test_alternates_are_available(config: dict) -> None:
    """Layer 4 candidate generation uses per-leg alternates."""
    assert config["service_limits"]["max_alternates"] >= 2


def test_the_router_waits_longer_than_the_api_does(config: dict) -> None:
    # Review speed-3: at 30 s the router dropped a long ride's leg the api waited 45 s for.
    from core import routing

    assert config["httpd"]["service"]["timeout_seconds"] > routing.LONG_ROUTER_TIMEOUT_S


def test_only_the_standard_router_searches_a_whole_long_trip() -> None:
    """`routing.whole_way`: one search holds one to two gigabytes, which only that router has."""
    from core import api, routing

    for path in CONFIGS:
        config = json.loads(path.read_text())
        longest = config["service_limits"]["bicycle"]["max_distance"]
        seconds = config["httpd"]["service"]["timeout_seconds"]
        if path.stem == "valhalla-standard":
            assert longest >= 1_600_000
            assert seconds > routing.WHOLE_WAY_TIMEOUT_S
        else:
            assert (longest, seconds) == (500_000, 47), path.stem
    assert api.MAX_SPAN_M == 200_000, "the route API's own limit is unchanged"


def test_trace_actions_are_enabled(config: dict) -> None:
    """The stats block comes from trace_attributes; without it every route
    reports nothing."""
    actions = config["loki"]["actions"]
    assert "trace_attributes" in actions
    assert "trace_route" in actions


def test_every_router_endpoint_the_api_calls_is_enabled(config: dict) -> None:
    """Each action `core.routing` calls: `height` gives a leg drawn in Plan's manual mode
    its elevations (`_drawn`)."""
    actions = config["loki"]["actions"]
    for action in ("route", "trace_route", "trace_attributes", "height"):
        assert action in actions


def test_reach_rings_endpoint_is_enabled(config: dict) -> None:
    """Reach asks every router for `isochrone` (core.reach, Stephen 2026-11-04). Without the
    action loki refuses it and every Reach request fails."""
    assert "isochrone" in config["loki"]["actions"]


def test_worker_counts_come_from_the_command_line_not_the_config(config: dict) -> None:
    """These configs used to carry loki_workers, thor_workers and odin_workers,
    and this test used to assert them.

    valhalla_service reads no such keys. Its worker count is argv[2], falling
    back to std::thread::hardware_concurrency() - which inside a two-core limit
    would start one worker per core of the whole host. The setting that actually
    decides this is the compose command, so that is what is asserted.

    The floor below (`>= 2`) only ever catches a worker count going too low.
    PLAN is explicit that the CI compose check has to assert the count against
    the limit, not merely that a limit exists - the direction that actually
    matters, since raising it multiplies the resident tile working set against
    the container's memory limit - so this also delegates to
    `check_compose_limits.check_valhalla_worker_counts`, the single place that
    rule is implemented, rather than re-deriving a second copy of it here.
    """
    import re

    for key in ("loki_workers", "thor_workers", "odin_workers"):
        assert key not in config, f"{key} is read by nothing and invites the old assumption"

    repo = Path(__file__).resolve().parents[1]
    compose_text = (repo / "compose.yaml").read_text()
    commands = re.findall(r'command: \["valhalla_service", "([^"]+)", "(\d+)"\]', compose_text)
    assert len(commands) == 8, "each variant needs a command; the image has no CMD of its own"
    # The two routers behind the compose profile `offroad` (off-road and Mountain Bike) share
    # the 1536M the off-road router had alone, one worker each, to keep the swap-time peak at
    # the 32G check (docs/MTB-TOPO-PLAN.md, slice 6); every router a plain `up -d` runs keeps two.
    profiled = {
        "/conf/valhalla-offroad.json",
        "/conf/valhalla-mtb.json",
        "/conf/valhalla-paved.json",
        "/conf/valhalla-paved-weekend.json",
    }
    for config_path, workers in commands:
        assert config_path.startswith("/conf/valhalla-")
        least = 1 if config_path in profiled else 2
        assert int(workers) >= least, "a single worker serialises the candidate set"

    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "check_compose_limits", repo / "scripts" / "check_compose_limits.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    services = yaml.safe_load(compose_text)["services"]
    problems = script.check_valhalla_worker_counts(services)
    assert not problems, problems


def test_every_variant_service_is_given_a_command() -> None:
    """The upstream image declares neither ENTRYPOINT nor CMD. Without a command
    the container runs the base image's shell, exits, and - with restart:
    unless-stopped - restarts forever while answering nothing."""
    compose = (Path(__file__).resolve().parents[1] / "compose.yaml").read_text()
    # Comments are dropped first: the file explains this by naming the variable.
    settings = "\n".join(line for line in compose.splitlines() if not line.lstrip().startswith("#"))
    assert "VALHALLA_CONFIG" not in settings, "the image reads no such variable"
    assert settings.count('"valhalla_service"') == 8


def test_graph_lua_name_points_at_a_file_this_repository_ships(config: dict) -> None:
    """The configs previously named /conf/graph.lua, which existed nowhere: not in
    the repository, not in any mount. Valhalla would have fallen back to its
    compiled-in transform and dropped every derived tag without reporting an
    error. The earlier test checked only the key's position in the config tree,
    so it passed against a path pointing at empty space.
    """
    import re

    repo = Path(__file__).resolve().parents[1]
    configured = config["mjolnir"]["graph_lua_name"]

    mounts = {}
    for line in (repo / "compose.yaml").read_text().splitlines():
        match = re.search(r"- \./([\w/.-]+):(/[\w/.-]+):ro", line.strip())
        if match:
            mounts[match.group(2)] = match.group(1)

    for container_dir, host_dir in sorted(mounts.items(), key=lambda kv: -len(kv[0])):
        if configured.startswith(container_dir + "/"):
            on_disk = repo / host_dir / configured[len(container_dir) + 1 :]
            assert on_disk.is_file(), f"{configured} resolves to {on_disk}, which is absent"
            return
    raise AssertionError(f"{configured} is not covered by any compose mount")


def test_the_entry_point_delegates_to_a_vendored_upstream() -> None:
    """The behavioural half of this lives in tests/test_lua_remap.py, which runs
    lua/graph.lua under LuaJIT against the real vendored Valhalla transform.

    This half pins the arrangement that makes that possible. The earlier test
    here stubbed a module-shaped upstream into package.loaded and asserted the
    three globals existed afterwards, which passed while the shipped wrapper held
    `require`'s return value and called `upstream.ways_proc` on it. Upstream
    defines globals and returns nothing, so that value is the boolean `true` and
    every way of every tile build would have raised. A test that fabricates the
    interface it is meant to pin cannot fail - the same shape as the round-1 test
    that pinned OSRM's way_function.
    """
    repo = Path(__file__).resolve().parents[1]
    # Comment lines are dropped first: the file documents the bug below by name,
    # and a check that read the prose would fail on the explanation of the fix.
    source = "\n".join(
        line
        for line in (repo / "lua" / "graph.lua").read_text().splitlines()
        if not line.lstrip().startswith("--")
    )

    assert "package.loaded" not in source, "the entry point must not fabricate an upstream"
    # Captured from the globals the vendored chunk installs, not indexed off the
    # require() return value, which is a boolean.
    assert "local up_ways, up_nodes, up_rels = ways_proc, nodes_proc, rels_proc" in source
    # The bug shape: binding require()'s return value and indexing it.
    for proc in ("ways_proc", "nodes_proc", "rels_proc"):
        assert f"upstream.{proc}" not in source
    assert "local ok, upstream" not in source
    for name in ("ways_proc", "nodes_proc", "rels_proc"):
        assert f"function {name}(kv, nokeys)" in source


def test_the_entry_point_fails_loudly_without_the_vendored_upstream() -> None:
    """Silent fallback is the failure mode this guard exists for."""
    source = (Path(__file__).resolve().parents[1] / "lua" / "graph.lua").read_text()
    assert "error(" in source
    assert "vendor_valhalla_lua" in source


def test_the_entry_point_refuses_an_upstream_without_the_expected_globals() -> None:
    """A re-vendor that changed upstream's entry-point contract would otherwise
    capture three nils and fall over one way into the build, by which point the
    useful part of the message is long gone."""
    source = (Path(__file__).resolve().parents[1] / "lua" / "graph.lua").read_text()
    assert 'type(up_ways) ~= "function"' in source
    assert "did not define the *_proc globals" in source


def test_the_configs_are_what_the_generator_produces() -> None:
    """Generated from upstream's pinned defaults, not hand-written.

    The hand-written versions carried 35 keys against upstream's 180, and
    valhalla_service reads several of the missing ones with no default -
    httpd.service.loopback, httpd.service.timeout_seconds, and the three worker
    proxies among them - so every service would have thrown on startup. The
    earlier tests here asserted the handful of keys someone had thought of,
    which is why a config that could not start a service passed them all.

    Regenerating and comparing means an upgrade is a re-vendor and a diff, and a
    hand edit fails here rather than diverging quietly.
    """
    import importlib.util

    repo = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "build_valhalla_configs", repo / "scripts" / "build_valhalla_configs.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)

    for path in CONFIGS:
        variant = path.stem.removeprefix("valhalla-")
        assert path.read_text() == builder.render(builder.build(variant)), (
            f"{path.name} is not what scripts/build_valhalla_configs.py produces; "
            "edit the overrides in the script and re-run it"
        )


def test_the_config_covers_every_key_upstream_defines() -> None:
    """Upstream's own default set is the definition of complete.

    Valhalla reads many keys with no default and throws one at a time, so a
    missing key is a restart loop with a property_tree exception rather than a
    message about configuration.
    """
    import importlib.util

    repo = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "build_valhalla_configs", repo / "scripts" / "build_valhalla_configs.py"
    )
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)

    def leaves(node: dict, path: str = "") -> set[str]:
        found = set()
        for key, value in node.items():
            here = f"{path}.{key}" if path else key
            found |= leaves(value, here) if isinstance(value, dict) else {here}
        return found

    upstream = leaves(builder.load_upstream_defaults())
    assert len(upstream) > 150, "the vendored generator produced almost nothing"
    for path in CONFIGS:
        missing = upstream - leaves(json.loads(path.read_text()))
        assert not missing, f"{path.name} is missing {sorted(missing)}"


def test_the_vendored_generator_is_pinned_to_the_image_tag() -> None:
    """A config generated from one version and served by another is how a key
    silently stops being read."""
    repo = Path(__file__).resolve().parents[1]
    pinned = (repo / "valhalla" / "vendor" / "VERSION").read_text().strip()
    compose = (repo / "compose.yaml").read_text()
    assert f"ghcr.io/valhalla/valhalla:{pinned}" in compose
    assert (repo / "lua" / "vendor" / "VERSION").read_text().strip() == pinned


def mounts_of(service: dict) -> dict[str, str]:
    """{container path: host path} for a service's bind mounts."""
    out = {}
    for volume in service.get("volumes") or []:
        host, container = volume.split(":")[:2]
        out[container] = host
    return out


def host_path_for(container_path: str, mounts: dict[str, str]) -> str | None:
    """Where a container path lands on the host, or None if no mount covers it."""
    for container_dir, host_dir in sorted(mounts.items(), key=lambda kv: -len(kv[0])):
        if container_path == container_dir or container_path.startswith(container_dir + "/"):
            return host_dir + container_path[len(container_dir) :]
    return None


# The absolute paths this deployment genuinely reads or writes, which therefore
# have to resolve to a mount in the rebuild container and in the serving one.
USED_PATH_KEYS = (
    "mjolnir.tile_dir",
    "mjolnir.tile_extract",
    "mjolnir.admin",
    "mjolnir.timezone",
    "mjolnir.graph_lua_name",
    "additional_data.elevation",
)

# And the absolute paths the generated configs carry and nothing here uses, each
# with the reason it is still there. Named rather than left out, because an
# earlier version of the mount test simply listed the six above and read as a
# claim about every path in the file.
UNUSED_PATH_KEYS = {
    "mjolnir.landmarks": (
        "valhalla_build_landmarks is not run; the file is absent and nothing reads it"
    ),
    "mjolnir.traffic_extract": (
        "no traffic data; present because upstream's generator gives it a plain string "
        "default rather than an Optional, so it cannot be dropped without diverging from "
        "the default set. The file this names must never actually exist: "
        "src/baldr/graphreader.cc:141-146 resets the routing archive when a traffic "
        "extract loads with no usable tiles in it, so an empty or mismatched traffic tar "
        "costs this deployment its whole graph rather than only its speeds - which is "
        "also why valhalla_build_extract must never be passed -t here"
    ),
    "mjolnir.transit_dir": "no transit tiles are built",
    "mjolnir.transit_feeds_dir": "no GTFS feeds are imported",
}


def absolute_paths(node, prefix: str = "") -> dict[str, str]:
    """Every absolute path in a config, by dotted key.

    Anything else upstream carries is a socket (`ipc:///tmp/...`), a listen
    address or a bare log file name, none of which a mount has to cover.
    """
    found: dict[str, str] = {}
    for key, value in node.items():
        here = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            found |= absolute_paths(value, here)
        elif isinstance(value, str) and value.startswith("/"):
            found[here] = value
    return found


def configured_paths(config: dict) -> dict[str, str]:
    """The paths a mount has to cover: USED_PATH_KEYS, and not every path.

    Narrowed deliberately. The four in UNUSED_PATH_KEYS are upstream defaults
    this deployment reads nothing from, and requiring a mount for them would be
    requiring directories to exist for features that are not switched on.
    `test_every_absolute_path_in_the_config_is_accounted_for` is what keeps this
    from quietly becoming a list of the paths someone happened to think of.
    """
    paths = absolute_paths(config)
    return {key: paths[key] for key in USED_PATH_KEYS}


def test_every_absolute_path_in_the_config_is_accounted_for(config: dict) -> None:
    """Either mounted, or named as unused with a reason.

    A new path key arriving in a re-vendor is otherwise silently exempt from the
    mount check, which is the shape of the bug that check was written for: three
    paths covered by no mount at all, so the tiles landed on ephemeral container
    storage and vanished with it.
    """
    assert set(absolute_paths(config)) == set(USED_PATH_KEYS) | set(UNUSED_PATH_KEYS)


def test_the_traffic_extract_key_is_upstreams_and_its_warnings_are_expected() -> None:
    """Recorded because it is the source of log lines a reviewer will meet.

    `mjolnir.traffic_extract` names /data/valhalla/traffic.tar, which no
    deployment here has. src/baldr/graphreader.cc:121 (3.5.1; :124 at 3.6.3)
    acts on any value that is
    present - `if (pt.get_optional<std::string>("traffic_extract"))` - hands it
    to midgard::tar, which throws for a file that is not there, and the handler
    emits two warnings at :158-159. So every read of a build writes at least
    three lines to stderr, which is precisely why the validation parse reads
    stdout alone and never the concatenation.

    Dropping the key would silence them, and it cannot be done from the
    overrides: the vendored generator gives it a plain string default
    (valhalla/vendor/valhalla_build_config.py:129 at 3.6.3; :36 at 3.5.1, which
    quoted it with single quotes) rather than an `Optional`, so
    `load_upstream_defaults` keeps it and
    `test_the_config_covers_every_key_upstream_defines` requires it. Upstream's
    own default set is the definition of complete here, and three predictable
    warnings are the cheaper half of that bargain.
    """
    generator = (
        Path(__file__).resolve().parents[1] / "valhalla" / "vendor" / "valhalla_build_config.py"
    ).read_text()
    assert re.search(r"""["']traffic_extract["']: ["']/data/valhalla/traffic\.tar["']""", generator)
    assert not re.search(r"""["']traffic_extract["']: Optional""", generator)


def test_every_configured_path_is_mounted_for_the_service_that_uses_it() -> None:
    """A reviewer walked every path in the generated configs against the compose
    mounts and found three covered by nothing: the rebuild service mounted
    /tiles and /extracts, which no config named, so tiles landed on ephemeral
    container storage and vanished with it, and the Lua script and elevation
    directory it needed at build time existed in no mount at all.

    Two services use each variant's config: the rebuild, which builds from it,
    and that variant's valhalla_service, which serves from it. Every path has
    to resolve to a mount in both.
    """
    import yaml

    compose = yaml.safe_load((Path(__file__).resolve().parents[1] / "compose.yaml").read_text())
    services = compose["services"]
    for path in CONFIGS:
        variant = path.stem.removeprefix("valhalla-")
        config = json.loads(path.read_text())
        for service_name in ("rebuild", f"valhalla-{variant}"):
            mounts = mounts_of(services[service_name])
            uncovered = {
                key: value
                for key, value in configured_paths(config).items()
                if host_path_for(value, mounts) is None
            }
            assert not uncovered, f"{service_name} has no mount for {uncovered}"


def test_the_build_writes_where_the_serving_container_reads() -> None:
    """The same container path in the rebuild and in a serving container has to
    be the same host file, or the build writes a graph nothing serves. The
    rebuild binds the tile directory whole; each server binds its variant's
    `current` directory at the identical container path."""
    import yaml

    compose = yaml.safe_load((Path(__file__).resolve().parents[1] / "compose.yaml").read_text())
    services = compose["services"]
    assert services["rebuild"]["environment"]["DATA_ROOT"] == "/data"
    rebuild = mounts_of(services["rebuild"])
    assert rebuild.get("/data/tiles") == "${DATA_ROOT}/tiles", (
        "the rebuild binds the directories it writes rather than the whole volume; the "
        f"tile directory has to be one of them: {rebuild}"
    )

    for path in CONFIGS:
        variant = path.stem.removeprefix("valhalla-")
        config = json.loads(path.read_text())
        serving = mounts_of(services[f"valhalla-{variant}"])
        for key, value in configured_paths(config).items():
            if key == "mjolnir.graph_lua_name":
                continue  # the same checked-in file in both; test_graph_lua_name... covers it
            assert host_path_for(value, rebuild) == host_path_for(value, serving), (
                f"{variant}: {key} = {value} is a different host file for the build and the server"
            )
        tile_extract = config["mjolnir"]["tile_extract"]
        assert (
            host_path_for(tile_extract, serving)
            == f"${{DATA_ROOT}}/tiles/{variant}/current/tiles.tar"
        )


def test_the_router_takes_as_many_exclusions_as_the_calm_search_sends(config: dict) -> None:
    """`core.refine` steers the router with `exclude_locations` (OWNER-DECISIONS
    163 and 165: the calm detour and crossing avoidance); a request with more than
    the limit is refused whole, which ends the search with `no_route` and no
    calmer route."""
    from core import refine

    assert config["service_limits"]["max_exclude_locations"] >= refine.MAX_EXCLUDES


def test_every_program_logs_plainly_to_stdout(config: dict) -> None:
    """From 3.7.0 every Valhalla program reads only the top-level `logging`
    (valhalla/valhalla#5976). Colour off, so no ANSI escapes reach the build log
    the pipeline reads; no module-level section left to suggest otherwise. No
    Valhalla source reads a `long_request`, so no slow request is ever logged
    with its locations (OWNER-DECISIONS 395)."""
    assert config["logging"]["type"] == "std_out"
    assert config["logging"]["color"] is False
    for module in ("mjolnir", "loki", "thor", "odin", "meili"):
        assert "logging" not in config.get(module, {}), module


def test_no_request_can_lift_an_access_restriction() -> None:
    """From 3.8.0 a request's `linear_cost_factors` can carry
    `ignore_access_restrictions`, which skips timed and mode restrictions on the
    edges it names (valhalla/valhalla#5942). RouteMaker builds every request
    itself and never sends that key; `linear_cost_factors` is sent by the ice pass
    (`core.ice_router`, 2026-12-06) and the sidewalk pass (`routing._sidewalks_router`,
    2026-12-13, tests/test_sidewalk_router.py), whose lines carry a shape and a factor
    and nothing else. This holds both, so a closure stays a closure."""
    from core import ice_router
    from core.dedodge import encode_polyline6
    from routemaker import ice_spots

    src = Path(__file__).resolve().parents[1] / "src"
    texts = {str(path.relative_to(src)): path.read_text() for path in src.rglob("*.py")}
    # Named only where it is said never to be sent.
    assert [n for n, t in texts.items() if "ignore_access_restrictions" in t] == [
        "core/ice_router.py"
    ]
    assert sorted(n for n, t in texts.items() if "linear_cost_factors" in t) == [
        "core/ice_router.py",
        "core/refine.py",
        "core/routing.py",
    ]
    coords = [(-77.0, 38.9), (-77.0, 38.91)]
    spot = ice_spots.Spot(ice_spots.DESCENT, 100.0, 400.0)
    sent = ice_router.lines(coords, [spot], 3.0, encode_polyline6)
    assert sent and all(set(line) == {"shape", "factor"} for line in sent)


def test_the_routers_trace_every_leg_the_route_api_answers(config: dict) -> None:
    """Review 2026-12-02, R1: a leg is rated from its trace, so the trace takes the longest
    leg the route API plans (`api.MAX_SPAN_M` of straight line, routed at up to
    `routing.TRACE_MAX_ROUTED_M`), with as many points a kilometre as before."""
    from core import api, routing

    trace = config["service_limits"]["trace"]
    assert routing.TRACE_MAX_ROUTED_M >= 2.5 * api.MAX_SPAN_M
    assert trace["max_distance"] >= routing.TRACE_MAX_ROUTED_M
    assert trace["max_shape"] / trace["max_distance"] >= 32000 / 200000


def test_the_routers_give_back_search_memory_between_requests(config: dict) -> None:
    """Router memory cut (router-memory-2026-12-17 in the project files, the owner's A, B and
    E). Each is capacity, not a search limit, in Valhalla 3.9.1: label arrays grow on demand
    past their reserve, and both tile caches hand back the same mmapped tiles. So routes do not
    change."""
    thor = config["thor"]
    assert thor["clear_reserved_memory"] is True
    # Large: untouched reserve is address space, not memory, given compose.yaml's mmap threshold
    # (the test below), and a long search is not copied as it grows.
    for kind in ("astar", "bidir_astar", "dijkstras"):
        assert 2_000_000 <= thor[f"max_reserved_labels_count_{kind}"] <= 8_000_000, kind
    # Reserved once per location and direction in a matrix.
    assert 50_000 <= thor["max_reserved_labels_count_bidir_dijkstras"] <= 250_000
    assert config["mjolnir"]["use_simple_mem_cache"] is True
    # A tile read from tiles.tar counts as 1 KB, so this still holds 65,536 tiles.
    assert config["mjolnir"]["max_cache_size"] == 64 * 1024 * 1024


def test_every_router_runs_with_the_memory_allocator_settings() -> None:
    """glibc's default is up to eight arenas per core, each keeping what its threads freed, and a
    threshold that rises after each freed large block, so search arrays stay in the heap. A fixed
    4 MiB threshold hands them back (router-memory-2026-12-17's HILL-CLIMB.md, in the project
    files)."""
    compose = yaml.safe_load((Path(__file__).resolve().parents[1] / "compose.yaml").read_text())
    routers = {name: s for name, s in compose["services"].items() if name.startswith("valhalla-")}
    assert len(routers) == 8
    for name, service in routers.items():
        env = service.get("environment", {})
        assert env.get("MALLOC_ARENA_MAX") == "2", name
        assert env.get("MALLOC_MMAP_THRESHOLD_") == str(4 * 1024 * 1024), name
        assert env.get("MALLOC_TRIM_THRESHOLD_") == str(8 * 1024 * 1024), name
