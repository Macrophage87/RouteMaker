-- The tag-transform script Valhalla loads, named by `mjolnir.graph_lua_name`.
--
-- Valhalla's LuaTagTransform checks for three globals by name at construction -
-- `ways_proc`, `nodes_proc`, `rels_proc` - and throws if any is missing. An
-- earlier version of this file defined `way_function` and `node_function`, which
-- are OSRM's profile entry points, so Valhalla would have refused to load it.
-- The calling convention differs too: Valhalla pushes (table, key count) and
-- pops four return values for ways and two for nodes and relations.
--
-- This file is the entry point and stays thin. It defers to Valhalla's own
-- transform for everything standard and applies this project's remap on top, so
-- an upgrade is a re-vendor of their file rather than a merge of ours into it.
--
-- Failing loudly here matters more than usual: if Valhalla cannot load a script
-- named by this key it falls back to its compiled-in transform and says nothing,
-- so every derived tag is dropped and routing looks slightly off rather than
-- broken.

-- Valhalla loads this with luaL_dostring rather than luaL_dofile, so the chunk
-- has no path and debug.getinfo cannot locate it. The directory is injected by
-- the build instead, and defaulting to the mount point keeps a hand-run working.
local ROOT = os.getenv("ROUTEMAKER_LUA_DIR") or "/conf/lua"
package.path = ROOT .. "/?.lua;" .. ROOT .. "/vendor/?.lua;" .. package.path

-- Loading twice in one interpreter would capture this file's own entry points as
-- "upstream" below and recurse until the stack gave out, because `require`
-- returns its cached result without re-running the vendored chunk.
if _ROUTEMAKER_GRAPH_LOADED then
  error("RouteMaker: graph.lua was loaded twice into one Lua state")
end
_ROUTEMAKER_GRAPH_LOADED = true

-- This project's remap loads first, before upstream installs a single global.
-- Valhalla runs this file with luaL_dostring and ignores its result
-- (src/mjolnir/luatagtransform.cc:50 at 3.9.1), then checks only that the
-- three `*_proc` globals exist. So an error raised *after* upstream's file
-- had run left upstream's own entry points in place, and a remap that failed
-- to load (a syntax error, a missing file) built every graph with the stock
-- transform and one line in the log (FOLLOWUP-VALHALLA-36-LEFTOVERS, item 2;
-- checked with valhalla_build_tiles 3.9.1, tests/test_tile_build_access.py).
-- Loaded first, a failure here leaves no entry point at all, and Valhalla
-- refuses the script ("Lua script does not contain a function" and the name).
local remap_ok, remap = pcall(require, "routemaker_remap")
if not remap_ok or type(remap) ~= "table" then
  error(
    "RouteMaker: lua/routemaker_remap.lua did not load from " .. ROOT .. ": " .. tostring(remap)
  )
end

local ok, err = pcall(require, "graph_upstream")
if not ok then
  error(
    "RouteMaker: vendored Valhalla graph.lua not found at " .. ROOT .. "/vendor/graph_upstream.lua. "
      .. "Run scripts/vendor_valhalla_lua.sh for the pinned version before building tiles. "
      .. "Cause: " .. tostring(err)
  )
end

-- Valhalla's graph.lua installs its entry points as *globals* and ends without
-- returning a module, so `require` hands back the boolean `true`, not a table.
-- An earlier version of this file held that return value as `upstream` and
-- called `upstream.ways_proc`, which raises "attempt to index a boolean value"
-- on the first way of every tile build. Capture the globals the chunk installed
-- instead, before this file overwrites them below.
local up_ways, up_nodes, up_rels = ways_proc, nodes_proc, rels_proc
if type(up_ways) ~= "function" or type(up_nodes) ~= "function" or type(up_rels) ~= "function" then
  error(
    "RouteMaker: the vendored Valhalla graph.lua did not define the *_proc globals. "
      .. "Re-vendor it with scripts/vendor_valhalla_lua.sh; upstream's entry-point "
      .. "contract has changed and this wrapper needs updating with it."
  )
end
-- And taken down again until this file defines its own below, so that nothing
-- failing between here and there can leave upstream's serving as this file's.
ways_proc, nodes_proc, rels_proc = nil, nil, nil

-- `rel_members_proc` is upstream's fourth entry point and nothing here modifies
-- relation membership, so it is deliberately left as upstream installed it
-- rather than wrapped. Overwriting the other three does not disturb it.

-- Derived values arrive as `rm:*` tags, namespaced so they cannot collide with
-- real OSM keys, and are stripped before the transform returns.
local function derived_from(kv)
  local derived = {}
  if kv["rm:stress_tier"] then derived.stress_tier = tonumber(kv["rm:stress_tier"]) end
  if kv["rm:stress_half"] then derived.stress_half = kv["rm:stress_half"] == "yes" end
  if kv["rm:reviewer_surface"] then derived.reviewer_surface_penalty = kv["rm:reviewer_surface"] end
  if kv["rm:pci"] then derived.pci = kv["rm:pci"] end
  if kv["rm:bridge_bicycle"] then derived.bridge_bicycle_legal = kv["rm:bridge_bicycle"] == "yes" end
  if kv["rm:lit"] then derived.lit = kv["rm:lit"] == "yes" end
  if kv["rm:trail_class"] then derived.is_trail_class = kv["rm:trail_class"] == "yes" end
  if kv["rm:facility"] then derived.facility = kv["rm:facility"] end
  if kv["rm:facility_neutral"] then derived.facility_neutral = kv["rm:facility_neutral"] == "yes" end
  if kv["rm:no_bicycle"] then derived.no_bicycle = kv["rm:no_bicycle"] end
  if kv["rm:cemetery"] then derived.cemetery = kv["rm:cemetery"] == "yes" end
  if kv["rm:campus_grounds"] then derived.campus_grounds = kv["rm:campus_grounds"] == "yes" end
  if kv["rm:destination_only"] then derived.destination_only = true end
  if kv["rm:walk_link"] then derived.walk_link = kv["rm:walk_link"] == "yes" end
  if kv["rm:platform_walk"] then derived.platform_walk = kv["rm:platform_walk"] == "yes" end
  if kv["rm:aisle_link"] then derived.aisle_link = kv["rm:aisle_link"] == "yes" end
  if kv["rm:link_walk"] then derived.link_walk = kv["rm:link_walk"] == "yes" end
  if kv["rm:sidewalk"] and kv["rm:sidewalk"] ~= "no" then derived.sidewalk = kv["rm:sidewalk"] end
  if kv["rm:no_public_traffic_sidewalk"] then derived.no_public_traffic_sidewalk = kv["rm:no_public_traffic_sidewalk"] == "yes" end
  if kv["rm:calm_road_sidewalk"] then derived.calm_road_sidewalk = kv["rm:calm_road_sidewalk"] == "yes" end
  if kv["rm:hazard"] then derived.hazard = kv["rm:hazard"] == "yes" end
  if kv["rm:rough_unpaved"] then derived.rough_unpaved = kv["rm:rough_unpaved"] == "yes" end
  if kv["rm:winding"] then derived.winding = kv["rm:winding"] == "yes" end
  return derived
end

local function strip_namespace(kv)
  for key in pairs(kv) do
    if key:sub(1, 3) == "rm:" then kv[key] = nil end
  end
end

-- Neither guard below calls error(), and that is the whole of their design.
--
-- `LuaTagTransform::Transform` runs each entry point under lua_pcall and, on
-- failure, returns an *empty* tag map. A raised error therefore does not refuse
-- an element or stop a build: it strips the element of every tag and drops it
-- out of the graph, silently, while the build reports success. Both guards here
-- were written as error() and both therefore did the opposite of what they say.
-- The border guard is the clearest case - it exists so that a state crossing
-- stays passable, and what it actually did was delete the crossing node.
--
-- So a violation refuses the *change*, keeps the element, says so on stderr
-- under a prefix the build-log check greps for, and marks the element with a
-- sentinel tag that Valhalla does not read and so cannot act on. The pipeline's
-- validation stage asserts that no line under that prefix appears in the parse
-- log; the Lua suites assert the same thing through remap.violations.

-- A change whose value is the remap's REMOVE sentinel deletes the tag. Applied
-- here rather than in the remap because a Lua table cannot hold a nil value, so
-- "remove this key" cannot be expressed in the table the remap returns.
local function apply(kv, changes, allowed)
  for key, value in pairs(changes) do
    if remap.FORBIDDEN_KEYS[key] and not (allowed and allowed[key] == value) then
      -- `highway` and `maxspeed` set hierarchy level, shortcut building, the
      -- road-class factor, A* pruning and whether Odin emits a maneuver at all.
      -- (The rebuild, not the remap, makes a bare `maxspeed` an explicit mph in the
      -- extract, `pipeline.variants.with_speed_units`, review RL-5: such ways' edge
      -- speeds rise about 1.6 times on every graph, Mass Ride's included.)
      -- The write is dropped and the way keeps the class it arrived with.
      remap.record_violation(
        kv,
        "the remap attempted to write '" .. key .. "', which is never permitted"
      )
    elseif value == remap.REMOVE then
      kv[key] = nil
    else
      kv[key] = value
    end
  end
end

-- The highway classes read as lit where the way has no `lit` tag: the streets people live
-- on. Street lights are the norm on them and few are tagged, while main roads usually are; left
-- unlit (the parser's reading of no tag), a run after dark (`use_lit`, the one costing that
-- reads this flag) took "lit ways" to mean "main roads" (route-fitness review 2026-12-10, 06
-- finding 6: Kensington to Chevy Chase Circle down Connecticut Ave at night, Kensington Parkway
-- by day). A trail, park path, track or service way with no tag stays unlit. Graph only: the
-- segment table's `lit` column, which "Prefer lit streets" reads, is unchanged. Which classes
-- is our default (unmeasured).
local LIT_UNLESS_TAGGED = { residential = true, living_street = true }

-- An ATV trail behind the rider's "ATV trails" switch (`rm:atv`, the Mountain Bike graph's alone;
-- the owner, 2026-12-24: "Have a switch, by default off to add atv trails too") is the graph's
-- one toll edge, and every other way is written toll-free. The router's `exclude_tolls`, sent
-- with the switch off (core.routing.atv_trails), then never enters it, not even as a last
-- resort. Bicycle costing reads the flag for nothing else (it disables toll booth costs), and
-- nothing of ours reads an OSM toll, so a real toll bridge or ferry loses nothing.
local function atv_toll(out, atv)
  out.toll = atv and "true" or "false"
end

function ways_proc(kv, nokeys)
  -- Before the remap, so that it and upstream both read the narrowed value
  -- (remap.narrow_access_lists: an access list is its most restrictive part).
  remap.narrow_access_lists(kv)
  local atv = kv["rm:atv"] == "yes"
  apply(kv, remap.remap_way(kv, derived_from(kv)))
  strip_namespace(kv)
  -- A residential street with no `lit` tag at all is read as lit (LIT_UNLESS_TAGGED). After
  -- the remap, so a street tagged either way, or read unlit by the pipeline (`rm:lit`),
  -- keeps that.
  if kv.lit == nil and LIT_UNLESS_TAGGED[kv.highway] then kv.lit = "yes" end
  local filter, out, polygon, extra = up_ways(kv, nokeys)
  -- After upstream, not in the remap: Valhalla's C++ parser reopens a way to
  -- bicycles from any `mtb:*` rating it finds in this table, so the ratings
  -- come off whatever upstream's own transform has just left closed, judged
  -- by its own `bike_forward` / `bike_backward` (remap.strip_ratings_if_closed).
  if filter == 0 and type(out) == "table" then
    remap.strip_ratings_if_closed(out)
    atv_toll(out, atv)
  end
  return filter, out, polygon, extra
end

function nodes_proc(kv, nokeys)
  remap.narrow_access_lists(kv)
  local changes = remap.remap_node(kv)
  -- The guard reads the *merged* tags - what the node would carry once the
  -- change set is applied - and not the change set alone, because a write that
  -- clears the tag holding a denial off denies access just as surely as one
  -- that spells `bicycle=no`.
  --
  -- What keeps a genuinely closed upstream crossing from failing a whole tile
  -- build is the second half of the condition, not the first: OSM tags those
  -- `access=no`, and a node this remap wrote nothing to is passed through
  -- untouched however it is tagged. So the guard only ever fires on a change
  -- set of this remap's own making, which is a bug; upstream's own closures
  -- are not.
  --
  -- The node keeps every tag it arrived with and none of the remap's changes:
  -- upstream's own reading of a border-control node is the one this project
  -- would rather have than a half-applied change set.
  if remap.denies_bicycle_at_border(kv, changes) and next(changes) ~= nil then
    remap.record_violation(kv, "the remap would deny bicycle access at a border-control node")
  else
    -- A node may write `highway=traffic_signals` (remap.derives_signal), the one
    -- class write the parser reads as a signal flag and nothing else.
    apply(kv, changes, remap.NODE_WRITES_ALLOWED)
  end
  strip_namespace(kv)
  local filter, out = up_nodes(kv, nokeys)
  remap.keep_barrier_type(out)
  return filter, out
end

function rels_proc(kv, nokeys)
  -- Nothing derived applies to relations; pass straight through so the global
  -- exists, which LuaTagTransform requires.
  return up_rels(kv, nokeys)
end
