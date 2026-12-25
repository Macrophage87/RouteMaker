-- Run with: ROUTEMAKER_LUA_DIR=lua luajit tests/lua/test_graph_entry.lua
--
-- This exercises lua/graph.lua against the *genuinely vendored* Valhalla
-- transform in lua/vendor. The previous version of this check installed a
-- module-shaped stub into package.loaded - `{ways_proc = function() end, ...}` -
-- and so asserted a contract upstream does not have. Upstream defines its entry
-- points as globals and returns nothing, which meant the shipped wrapper raised
-- "attempt to index a boolean value" on the first way of every tile build while
-- the test stayed green. A test that builds the interface it is meant to pin
-- cannot fail; the fixture here is the real file.

local failures, checks = 0, 0
local function check(name, ok, detail)
  checks = checks + 1
  if not ok then
    failures = failures + 1
    io.write("FAIL: ", name, detail and (" - " .. tostring(detail)) or "", "\n")
  end
end

assert(os.getenv("ROUTEMAKER_LUA_DIR"), "ROUTEMAKER_LUA_DIR must point at the lua/ directory")

-- Capture upstream's own globals first, so the delegation checks below can tell
-- the wrapper's entry points apart from the ones it wraps.
package.path = "lua/vendor/?.lua;" .. package.path
require("graph_upstream")
local raw_ways, raw_nodes, raw_rels = ways_proc, nodes_proc, rels_proc
check("the vendored upstream installs globals rather than returning a module",
  type(raw_ways) == "function" and package.loaded["graph_upstream"] == true)

dofile("lua/graph.lua")

check("ways_proc is defined", type(ways_proc) == "function")
check("nodes_proc is defined", type(nodes_proc) == "function")
check("rels_proc is defined", type(rels_proc) == "function")
check("the wrapper replaced upstream's entry points rather than aliasing them",
  ways_proc ~= raw_ways and nodes_proc ~= raw_nodes and rels_proc ~= raw_rels)
check("upstream's rel_members_proc is left in place",
  type(rel_members_proc) == "function")

-- A low-stress residential way. Two things must be true at once: this project's
-- remap must have run, and upstream's transform must have run after it on the
-- remapped tags. bike_forward is upstream's own derived attribute and exists in
-- no RouteMaker code, so its presence is what proves the delegation happened.
local way = { highway = "residential", ["rm:stress_tier"] = "4" }
local filter, out = ways_proc(way, 2)
check("a way is kept by upstream", filter == 0, filter)
check("the remap ran: tier 4 carries the stress penalty", out.bicycle == "use_sidepath",
  out.bicycle)
check("upstream ran on the remapped tags: bike_forward is derived",
  out.bike_forward ~= nil, out.bike_forward)
check("the rm: namespace never reaches the tile build", out["rm:stress_tier"] == nil)

-- A half step (`rm:stress_half`, 461a) reaches the remap and is stripped like every rm: tag.
local half = { highway = "secondary", ["rm:stress_tier"] = "3", ["rm:stress_half"] = "yes" }
local _, half_out = ways_proc(half, 3)
check("3.5 arrives: LTS 3's penalty and the half step's lanes", half_out.bicycle == "use_sidepath"
  and half_out["lanes:forward"] ~= nil, half_out["lanes:forward"])
check("rm:stress_half never reaches the tile build", half_out["rm:stress_half"] == nil)

-- The same derived tier on a trail-class way must not turn bicycle access on for
-- every sidewalk in the District.
local trail = { highway = "footway", ["rm:stress_tier"] = "4", ["rm:trail_class"] = "yes",
  ["rm:facility"] = "path" }
local _, trail_out = ways_proc(trail, 4)
check("a trail-class way gets no cycleway write", trail_out.cycleway == nil, trail_out.cycleway)
check("nor the stress penalty", trail_out.bicycle == nil, trail_out.bicycle)
check("and a footway stays closed to bicycles", trail_out.bike_forward == "false",
  trail_out.bike_forward)

-- A cycle barrier carrying permissive access. Valhalla applies gate_cost only
-- where the node is a gate and carries no access tags, so the permissive tag has
-- to be *removed*, not merely left unwritten.
local barrier = { barrier = "cycle_barrier", bicycle = "yes" }
local _, barrier_out = nodes_proc(barrier, 2)
check("a cycle barrier becomes a gate", barrier_out.barrier == "gate", barrier_out.barrier)
check("the permissive access tag is removed so gate_cost applies",
  barrier_out.bicycle == nil, barrier_out.bicycle)
check("no marker key leaks into the tag table", barrier_out["_clear_bicycle"] == nil)

-- A restrictive tag is a real refusal and is left alone.
local closed = { barrier = "cycle_barrier", bicycle = "no" }
local _, closed_out = nodes_proc(closed, 2)
check("a restrictive access tag survives the conversion", closed_out.bicycle == "no")

-- A border-control node must stay passable rather than halt the build.
local border_ok = pcall(nodes_proc, { barrier = "border_control", access = "no" }, 2)
check("upstream's own closed border crossing does not halt the build", border_ok)

check("rels_proc delegates", ({ rels_proc({ type = "route", route = "bicycle" }, 2) })[1] ~= nil)

-- ---------------------------------------------------------------------------
-- The stress remap may not grant bicycle access on a way Valhalla drops.
--
-- Asserted here, through the real transform, and not at the remap's own output
-- table, because that is exactly how this shipped: both Lua suites checked what
-- remap_way returned and neither ever pushed a restricted way through
-- filter_tags_generic. `classify()` rates all three of these LTS1 - it grades
-- stress, not access - and the cycleway write then took them from filter=1, no
-- edge at all, to filter=0 with bike access true in both directions.
-- ---------------------------------------------------------------------------

local function transform_way(tags)
  local kv, n = {}, 0
  for k, v in pairs(tags) do kv[k] = v ; n = n + 1 end
  local filter, out = ways_proc(kv, n)
  return filter, out
end

local restricted = {
  { name = "private farm track", tags = { highway = "track", access = "no", surface = "gravel" } },
  { name = "closed service road", tags = { highway = "service", access = "no" } },
  { name = "gated living street", tags = { highway = "living_street", access = "no" } },
  { name = "agricultural track", tags = { highway = "track", access = "agricultural" } },
  { name = "forestry track", tags = { highway = "track", access = "forestry" } },
  { name = "discouraged lane", tags = { highway = "unclassified", access = "discouraged" } },
}

for _, case in ipairs(restricted) do
  local tags = { ["rm:stress_tier"] = "4", ["rm:facility"] = "path" }
  for k, v in pairs(case.tags) do tags[k] = v end

  local bare_filter = transform_way(case.tags)
  local filter, out = transform_way(tags)

  check("upstream drops a " .. case.name .. " on its own", bare_filter == 1, bare_filter)
  check("a " .. case.name .. " at tier 4 called a path is still dropped", filter == 1, filter)
  check("no cycleway is written onto a " .. case.name, out.cycleway == nil, out.cycleway)
  check("nor the penalty", out.bicycle == nil, out.bicycle)
end

-- access=emergency and access=psv are not dropped, but arrive with bicycle
-- access already false, so the write would flip that instead of the filter.
for _, value in ipairs({ "emergency", "psv" }) do
  local _, out = transform_way({ highway = "service", access = value, ["rm:stress_tier"] = "4",
    ["rm:facility"] = "path" })
  check("access=" .. value .. " keeps bicycle access off", out.bike_forward == "false",
    out.bike_forward)
  check("no cycleway is written onto access=" .. value, out.cycleway == nil, out.cycleway)
end

-- `vehicle` is the one that reads as a motor-vehicle key and is not: OSM's
-- vehicle covers bicycles, and upstream bars them on vehicle=no.
local _, vehicle_out = transform_way({ highway = "track", vehicle = "no", ["rm:stress_tier"] = "4",
  ["rm:facility"] = "path" })
check("a way tagged vehicle=no keeps bicycle access off",
  vehicle_out.bike_forward == "false", vehicle_out.bike_forward)
check("no cycleway is written onto vehicle=no", vehicle_out.cycleway == nil, vehicle_out.cycleway)

-- A destination-only way keeps bicycle access under upstream's tables, so this
-- one is about the claim rather than the access: the way arrives marked private
-- and a separated-track write would assert provision the tagging denies.
local _, private_out =
  transform_way({ highway = "service", access = "private", ["rm:stress_tier"] = "4",
    ["rm:facility"] = "path" })
check("a private way is still routable", private_out.bike_forward == "true")
check("but carries no cycleway write", private_out.cycleway == nil, private_out.cycleway)
check("and is marked private by upstream", private_out.private == "true", private_out.private)

-- OWNER-DECISIONS 130, the Capitol drives. As mapped (access=private,
-- bicycle=yes, motor_vehicle=no) upstream marks the way private -
-- destination-only - whatever the bicycle key says, since it reads the flag
-- from access and motor_vehicle alone. The approved override's
-- access=permissive clears it; motor_vehicle=no keeps cars off. Since the
-- owner's rule of 2026-11-08 (destination-only is for a stop) the remap clears
-- it on any service road a bicycle is granted and passes along
-- (M.private_access_passed_through), so the drive as mapped is no longer
-- destination-only either; until then this check pinned that it was.
local capitol = { highway = "service", access = "private", bicycle = "yes",
  motor_vehicle = "no", ["rm:stress_tier"] = "1", ["rm:facility"] = "path" }
local _, capitol_out = transform_way(capitol)
check("a Capitol drive as mapped is no longer destination-only, with bicycle=yes",
  capitol_out.private == "false" and capitol_out.bike_forward == "true", capitol_out.private)
check("and is still closed to cars", capitol_out.auto_forward == "false", capitol_out.auto_forward)
local opened = {}
for k, v in pairs(capitol) do opened[k] = v end
opened.access = "permissive"
local _, opened_out = transform_way(opened)
check("the override opens it to bicycles, through",
  opened_out.private == "false" and opened_out.bike_forward == "true", opened_out.private)
check("and not to cars", opened_out.auto_forward == "false", opened_out.auto_forward)
local _, plaza_out = transform_way({ highway = "pedestrian", ["rm:stress_tier"] = "1" })
local _, drive_out = transform_way({ highway = "pedestrian", bicycle = "yes",
  ["rm:stress_tier"] = "1" })
check("a pedestrian drive is closed to bicycles by default, and opened by bicycle=yes",
  plaza_out.bike_forward == "false" and drive_out.bike_forward == "true",
  tostring(plaza_out.bike_forward) .. " " .. tostring(drive_out.bike_forward))

-- The way the guard must not catch: an ordinary low-stress street still gets
-- its write, and a permissively tagged one does too.
local open_filter, open_out = transform_way({ highway = "residential", access = "yes",
  motor_vehicle = "no", ["rm:facility"] = "path" })
check("an access=yes car-free street still gets the write", open_out.cycleway == "track",
  open_out.cycleway)
check("and is kept", open_filter == 0, open_filter)
local _, busy_out =
  transform_way({ highway = "primary", access = "yes", ["rm:stress_tier"] = "3" })
check("an access=yes tier-3 street still gets the penalty", busy_out.bicycle == "use_sidepath",
  busy_out.bicycle)
check("which leaves it open both ways", busy_out.bike_forward == "true"
  and busy_out.bike_backward == "true")

-- ---------------------------------------------------------------------------
-- The facility class reaches upstream's cycle-lane state, and moves nothing
-- about access. Read through the real transform: upstream's `cycle_lane_right`
-- is 0 none, 1 shared, 2 dedicated, 3 separated.
-- ---------------------------------------------------------------------------

local function lane_and_access(tags)
  local _, out = transform_way(tags)
  return tonumber(out.cycle_lane_right), out.bike_forward, out.bike_backward
end

local function same_access(a, b)
  local _, fa, ba = lane_and_access(a)
  local _, fb, bb = lane_and_access(b)
  return fa == fb and ba == bb
end

local cases = {
  { "an off-road footpath", { highway = "path" }, "path", 1, 2 },
  { "a designated footway trail", { highway = "footway", bicycle = "designated" }, "path", 1, 2 },
  { "a cycleway, off-road or protected", { highway = "cycleway" }, "protected", 3, 3 },
  { "a cycleway open to walkers", { highway = "cycleway", foot = "yes" }, "path", 2, 2 },
  -- A signed sidepath reaches upstream as a footway, not a sidewalk (M.priced_as_sidepath,
  -- hunt T5, 2026-11-08): priced as a shared path (1), where it had no cycle lane at all (0)
  -- and a sidewalk's road pricing. The write reads the way's own tags, so both columns move.
  { "a signed sidepath", { highway = "footway", footway = "sidewalk", bicycle = "designated" },
    "protected", 1, 1 },
  { "a painted lane", { highway = "tertiary", cycleway = "lane" }, "lane", 2, 1 },
  { "a sharrow", { highway = "residential", cycleway = "shared_lane" }, "none", 1, 0 },
  { "a protected lane on the roadway", { highway = "primary", cycleway = "track" }, "protected", 3, 3 },
  { "a car-free road", { highway = "service", motor_vehicle = "no", bicycle = "yes" }, "path", 0, 3 },
}
for _, case in ipairs(cases) do
  local name, tags, facility, native, ours = case[1], case[2], case[3], case[4], case[5]
  local derived = { ["rm:facility"] = facility }
  for k, v in pairs(tags) do derived[k] = v end
  check(name .. " arrives at upstream's own state without the class",
    lane_and_access(tags) == native, lane_and_access(tags))
  check(name .. " arrives at the owner's state with it",
    lane_and_access(derived) == ours, lane_and_access(derived))
  check(name .. " keeps its access", same_access(tags, derived))
end

-- Upstream reads its cycle-lane state from `cycleway`, `cycleway:right` and
-- `cycleway:left` (not `cycleway:both`, which it reads only for access), so the
-- neutral cases use the keys that reach the costing.
for _, lane in ipairs({ { cycleway = "track" }, { ["cycleway:right"] = "lane" }, { cycleway = "shared_lane" } }) do
  local key, value = next(lane)
  local plain = { highway = "tertiary", [key] = value }
  local neutral = { highway = "tertiary", [key] = value, ["rm:facility_neutral"] = "yes" }
  check("upstream prices " .. key .. "=" .. value .. " as a cycle lane", lane_and_access(plain) > 0)
  check("the no-trail variant takes " .. key .. "=" .. value .. " off the roadway",
    lane_and_access(neutral) == 0, lane_and_access(neutral))
  check("and leaves it open", same_access(neutral, plain))
end

-- ---------------------------------------------------------------------------
-- `rm:bridge_bicycle` reaches the graph as the bicycle tag it names.
--
-- The two halves of the join were each pinned and the join itself was not: the
-- pipeline's side asserts that the tag is injected, and test_remap.lua asserts
-- what `remap_way` does with `derived.bridge_bicycle_legal`, but nothing ran a
-- way carrying the tag through `derived_from`. Inverting that one comparison -
-- `== "yes"` to `~= "yes"` - left both suites and the whole Python suite green
-- while every fixture-legal bridge in the region (Memorial, Sousa, the 11th
-- Street local span, Douglass, Whitney Young, Benning) arrived in the graph
-- barred to bicycles, on all three variants.
--
-- Read at upstream's own derived attributes rather than at the tag alone:
-- `bike_tag` is upstream's record that a bicycle key was read at all, so it
-- tells a way this remap wrote nothing to apart from one it wrote `no` onto.
-- ---------------------------------------------------------------------------

local bridge = { highway = "secondary", bridge = "yes", name = "Memorial Bridge", bicycle = "no" }

local _, legal_out = transform_way({
  highway = "secondary", bridge = "yes", name = "Memorial Bridge",
  bicycle = "no", ["rm:bridge_bicycle"] = "yes",
})
check("a fixture-legal roadway bridge is granted bicycle access",
  legal_out.bicycle == "yes", legal_out.bicycle)
check("and upstream reads the grant in both directions",
  legal_out.bike_forward == "true" and legal_out.bike_backward == "true",
  tostring(legal_out.bike_forward) .. "/" .. tostring(legal_out.bike_backward))
check("the derived tag itself never reaches the tile build",
  legal_out["rm:bridge_bicycle"] == nil)

-- OWNER-DECISIONS 104: `rm:no_bicycle` (a CBD sidewalk) bars the way both ways,
-- through upstream's own reading, and is stripped.
local _, cbd_out = transform_way({
  highway = "footway", footway = "sidewalk", bicycle = "yes", ["rm:no_bicycle"] = "cbd_sidewalk",
  ["rm:trail_class"] = "yes",
})
check("a CBD sidewalk reaches the graph barred to bicycles",
  cbd_out.bicycle == "no" and cbd_out.bike_forward == "false" and cbd_out.bike_backward == "false",
  tostring(cbd_out.bicycle) .. " " .. tostring(cbd_out.bike_forward) .. "/" .. tostring(cbd_out.bike_backward))
check("and the mark itself never reaches the tile build", cbd_out["rm:no_bicycle"] == nil)
local _, open_out = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "yes" })
check("an unmarked sidewalk open to bicycles stays open",
  open_out.bike_forward == "true", tostring(open_out.bike_forward))

-- OWNER-DECISIONS 291(4): the Zoo spur's footway is open to bicycles, destination-only.
local _, spur_out = transform_way({
  highway = "footway", footway = "sidewalk", bicycle = "no", ["rm:destination_only"] = "zoo",
  ["rm:trail_class"] = "yes",
})
check("the Zoo spur reaches the graph open to bicycles",
  spur_out.bike_forward == "true" and spur_out.bike_backward == "true",
  tostring(spur_out.bike_forward) .. "/" .. tostring(spur_out.bike_backward))
check("and destination-only (upstream's private flag)", spur_out.private == "true",
  tostring(spur_out.private))
check("and the mark never reaches the tile build", spur_out["rm:destination_only"] == nil)

-- A sidewalk ridden as a last resort (routemaker.sidewalks) reaches the graph open both ways.
local _, link_out = transform_way({
  highway = "footway", footway = "sidewalk", ["rm:sidewalk"] = "yes", ["rm:trail_class"] = "yes",
  ["rm:stress_tier"] = "3",
})
check("a ridden sidewalk reaches the graph open to bicycles",
  link_out.bike_forward == "true" and link_out.bike_backward == "true",
  tostring(link_out.bicycle) .. " " .. tostring(link_out.bike_forward) .. "/" .. tostring(link_out.bike_backward))
check("and the mark never reaches the tile build", link_out["rm:sidewalk"] == nil)
local _, last_out = transform_way({
  highway = "footway", footway = "sidewalk", ["rm:sidewalk"] = "last_resort",
  ["rm:trail_class"] = "yes", ["rm:stress_tier"] = "4",
})
check("a last-resort sidewalk reaches the graph with LTS 4's lanes",
  last_out.bike_forward == "true" and last_out["lanes:forward"] == "15",
  tostring(last_out.bike_forward) .. " " .. tostring(last_out["lanes:forward"]))

-- One a rater rates a side path (rm:sidewalk=sidepath, 2026-11-26) reaches the graph open
-- both ways, typed as the footway it is (upstream's use 25) rather than a sidewalk (24).
local _, side_out = transform_way({
  highway = "footway", footway = "sidewalk", ["rm:sidewalk"] = "sidepath",
  ["rm:trail_class"] = "yes", ["rm:stress_tier"] = "2",
})
local _, plain_side = transform_way({
  highway = "footway", footway = "sidewalk", ["rm:sidewalk"] = "yes", ["rm:trail_class"] = "yes",
  ["rm:stress_tier"] = "3",
})
check("a rated side path sidewalk reaches the graph open to bicycles",
  side_out.bike_forward == "true" and side_out.bike_backward == "true",
  tostring(side_out.bike_forward) .. "/" .. tostring(side_out.bike_backward))
check("typed as a footway, not a sidewalk", tostring(side_out.use) == "25" and tostring(plain_side.use) == "24",
  tostring(side_out.use) .. " vs " .. tostring(plain_side.use))
check("and the mark never reaches the tile build", side_out["rm:sidewalk"] == nil)

-- A walk-your-bike station link (routemaker.station_links) reaches the graph open both ways.
local _, walk_out = transform_way({
  highway = "footway", footway = "sidewalk", ["rm:walk_link"] = "yes", ["rm:trail_class"] = "yes",
})
check("a station link reaches the graph open to bicycles, dismounted",
  walk_out.bicycle == "dismount" and walk_out.bike_forward == "true" and walk_out.bike_backward == "true",
  tostring(walk_out.bicycle) .. " " .. tostring(walk_out.bike_forward) .. "/" .. tostring(walk_out.bike_backward))
check("and that mark never reaches the tile build", walk_out["rm:walk_link"] == nil)

-- A bicycle=yes walkway at a rail platform (routemaker.station_links.platform_walks).
local _, platform_out = transform_way({
  highway = "footway", bicycle = "yes", ["rm:platform_walk"] = "yes", ["rm:trail_class"] = "yes",
})
check("a platform walkway reaches the graph open to bicycles, dismounted",
  platform_out.bicycle == "dismount" and platform_out.bike_forward == "true",
  tostring(platform_out.bicycle) .. " " .. tostring(platform_out.bike_forward))
check("and that mark never reaches the tile build", platform_out["rm:platform_walk"] == nil)

-- A short dirt link reopened walked (routemaker.short_links).
local _, link_walk_out = transform_way({
  highway = "path", surface = "dirt", ["rm:link_walk"] = "yes", ["rm:trail_class"] = "yes",
})
check("a short dirt link reaches the graph open to bicycles, dismounted",
  link_walk_out.bicycle == "dismount" and link_walk_out.bike_forward == "true",
  tostring(link_walk_out.bicycle) .. " " .. tostring(link_walk_out.bike_forward))
check("and that mark never reaches the tile build", link_walk_out["rm:link_walk"] == nil)

-- OWNER-DECISIONS 111: singletrack reaches the graph with upstream's alley use.
local _, single_out = transform_way({
  highway = "path", surface = "dirt", ["mtb:scale"] = "2", ["rm:no_bicycle"] = "singletrack",
  ["rm:trail_class"] = "yes",
})
check("singletrack reaches the graph closed to bicycles",
  single_out.bike_forward == "false" and single_out.bike_backward == "false",
  tostring(single_out.bike_forward))
-- bike_forward=false is not enough on its own: Valhalla's C++ parser reads the
-- mtb:* keys off the returned table after this and opens the way again. This
-- check passed throughout the 2026-10-03 build while 753 singletrack ways were
-- routable, so the rating keys must be gone too (tests/test_tile_build_access.py).
check("and carries no mtb:* rating for the parser to reopen it from",
  single_out["mtb:scale"] == nil, tostring(single_out["mtb:scale"]))
-- The rating comes off wherever upstream's own transform closes a direction,
-- read from its bike_forward / bike_backward, so every closure upstream knows
-- holds, whichever tag made it. The review's cases (SINGLETRACK-review-r0,
-- finding 3) are the ones a re-implementation of upstream's reading missed.
local rating = { ["mtb:scale"] = "1", ["mtb:scale:imba"] = "1", ["mtb:scale:uphill"] = "1",
  ["mtb:description"] = "roots" }
local function rated(tags)
  local out = {}
  for k, v in pairs(tags) do out[k] = v end
  for k, v in pairs(rating) do out[k] = v end
  return out
end
local function no_rating(out)
  for key in pairs(rating) do if out[key] ~= nil then return false end end
  return true
end
local closed_cases = {
  { "OSM bicycle=no", { highway = "path", bicycle = "no", foot = "yes" } },
  { "bicycle=none", { highway = "path", bicycle = "none", foot = "yes" } },
  { "access=no", { highway = "path", access = "no", foot = "yes" } },
  { "vehicle=no", { highway = "path", vehicle = "no", foot = "yes" } },
  { "vehicle:forward=no + vehicle:backward=no",
    { highway = "path", ["vehicle:forward"] = "no", ["vehicle:backward"] = "no", foot = "yes" } },
  { "access=no + cycleway=no", { highway = "service", access = "no", cycleway = "no", foot = "yes" } },
  { "access=no + cycleway:both=no", { highway = "service", access = "no", ["cycleway:both"] = "no", foot = "yes" } },
  { "access=no + an unknown bicycle value", { highway = "path", access = "no", bicycle = "unknown", foot = "yes" } },
  { "an untagged footway", { highway = "footway" } },
  { "bicycle:forward=no alone", { highway = "path", ["bicycle:forward"] = "no", foot = "yes" } },
  { "oneway=yes + bicycle:forward=no", { highway = "path", oneway = "yes", ["bicycle:forward"] = "no", foot = "yes" } },
  { "oneway=-1 + bicycle:forward=no", { highway = "path", oneway = "-1", ["bicycle:forward"] = "no", foot = "yes" } },
}
for _, case in ipairs(closed_cases) do
  local _, unrated_out = transform_way(case[2])
  local _, rated_out = transform_way(rated(case[2]))
  check(case[1] .. ": upstream closes a direction unrated",
    unrated_out.bike_forward ~= "true" or unrated_out.bike_backward ~= "true",
    tostring(unrated_out.bike_forward) .. "/" .. tostring(unrated_out.bike_backward))
  check(case[1] .. ": and the rated way reaches the parser without its rating", no_rating(rated_out))
  check(case[1] .. ": with the same access as unrated",
    rated_out.bike_forward == unrated_out.bike_forward and rated_out.bike_backward == unrated_out.bike_backward)
end
-- A one-way open its own way keeps its ratings: the parser keeps its reverse
-- closed anyway, and the rating is its surface class (SINGLETRACK-review-r1).
-- On a natural surface: a paved way loses `mtb:scale` before upstream runs
-- (`remap.strip_paved_ratings`, below).
for _, case in ipairs({
  { "a one-way trail", { highway = "path", oneway = "yes", bicycle = "yes", foot = "yes", surface = "dirt" } },
  { "a oneway=-1 trail", { highway = "path", oneway = "-1", bicycle = "yes", foot = "yes", surface = "dirt" } },
}) do
  local _, unrated_out = transform_way(case[2])
  local _, rated_out = transform_way(rated(case[2]))
  check(case[1] .. ": one-way to bicycles unrated",
    (unrated_out.bike_forward == "true") ~= (unrated_out.bike_backward == "true"),
    tostring(unrated_out.bike_forward) .. "/" .. tostring(unrated_out.bike_backward))
  check(case[1] .. ": keeps its rating", rated_out["mtb:scale"] == "1" and rated_out["mtb:description"] == "roots")
  check(case[1] .. ": with the same access as unrated",
    rated_out.bike_forward == unrated_out.bike_forward and rated_out.bike_backward == unrated_out.bike_backward)
end

-- A paved one-way (the Green Loop Trail, oneway=yes, mtb:scale=3, asphalt):
-- its `mtb:scale` comes off in the remap, so the parser prices it paved, and
-- its access is upstream's, as unrated. `mtb:description` stays.
do
  local paved = { highway = "path", oneway = "yes", bicycle = "yes", foot = "yes", surface = "asphalt" }
  local _, unrated_out = transform_way(paved)
  local _, rated_out = transform_way(rated(paved))
  check("a paved one-way trail: loses mtb:scale", rated_out["mtb:scale"] == nil)
  -- Or the parser sets its surface from the uphill rating, as gravel (terrain hunt 3, T3-6).
  check("a paved one-way trail: loses mtb:scale:uphill", rated_out["mtb:scale:uphill"] == nil)
  check("a paved one-way trail: keeps mtb:description", rated_out["mtb:description"] == "roots")
  check("a paved one-way trail: with the same access as unrated",
    rated_out.bike_forward == unrated_out.bike_forward and rated_out.bike_backward == unrated_out.bike_backward)
end
-- The paved Rock Creek Trail (way 851669430's tags): reaches the parser with no
-- rating and open both ways, as unrated.
do
  local rock_creek = { highway = "cycleway", surface = "paved", bicycle = "designated",
    foot = "designated", motor_vehicle = "no", ["mtb:scale"] = "0", sac_scale = "hiking" }
  local unrated = {}
  for k, v in pairs(rock_creek) do unrated[k] = v end
  unrated["mtb:scale"] = nil
  local _, out = transform_way(rock_creek)
  local _, plain = transform_way(unrated)
  check("the paved Rock Creek Trail reaches the parser without mtb:scale", out["mtb:scale"] == nil)
  check("and open both ways", out.bike_forward == "true" and out.bike_backward == "true")
  check("with the access it has unrated",
    out.bike_forward == plain.bike_forward and out.bike_backward == plain.bike_backward)
  check("and sac_scale passes through", out.sac_scale == "hiking")
end

local open_cases = {
  { "bicycle=yes", { highway = "path", bicycle = "yes", foot = "yes" } },
  { "access=no + bicycle=designated", { highway = "path", access = "no", bicycle = "designated", foot = "yes" } },
  { "access=private", { highway = "track", access = "private" } },
  { "bicycle=dismount", { highway = "path", bicycle = "dismount", foot = "yes" } },
  { "bicycle=no + oneway=yes + oneway:bicycle=no, which upstream opens",
    { highway = "path", bicycle = "no", oneway = "yes", ["oneway:bicycle"] = "no", foot = "yes" } },
}
for _, case in ipairs(open_cases) do
  local _, rated_out = transform_way(rated(case[2]))
  check(case[1] .. ": open both ways and keeps its rating",
    rated_out.bike_forward == "true" and rated_out.bike_backward == "true" and rated_out["mtb:scale"] == "1",
    tostring(rated_out.bike_forward) .. "/" .. tostring(rated_out.bike_backward) .. " " .. tostring(rated_out["mtb:scale"]))
end

-- rm:no_bicycle holds against every grant upstream reads ahead of `bicycle`
-- (SINGLETRACK-review-r0, finding 8).
local grants = {
  { "bicycle:forward=yes", { ["bicycle:forward"] = "yes" } },
  { "bicycle:backward=designated", { ["bicycle:backward"] = "designated" } },
  { "vehicle:forward=yes", { ["vehicle:forward"] = "yes" } },
  { "oneway=yes + oneway:bicycle=no", { oneway = "yes", ["oneway:bicycle"] = "no" } },
  { "oneway=yes + cycleway=opposite", { oneway = "yes", cycleway = "opposite" } },
  { "oneway=yes + cycleway=opposite_lane", { oneway = "yes", cycleway = "opposite_lane" } },
  { "cycleway:both=lane", { ["cycleway:both"] = "lane" } },
  { "oneway=-1 + bicycle:backward=yes", { oneway = "-1", ["bicycle:backward"] = "yes" } },
  -- The remap itself resolves this onto bicycle:forward / :backward, so the
  -- closure has to be written after it (M.remap_conditional_access).
  { "OSM bicycle=no + bicycle:conditional=yes @ (Sa-Su)",
    { bicycle = "no", ["bicycle:conditional"] = "yes @ (Sa-Su 00:00-24:00)" } },
}
for _, grant in ipairs(grants) do
  local tags = { highway = "path", foot = "yes", ["mtb:scale"] = "2", ["rm:no_bicycle"] = "singletrack",
    ["rm:trail_class"] = "yes" }
  for k, v in pairs(grant[2]) do tags[k] = v end
  local _, granted_out = transform_way(tags)
  check("singletrack with " .. grant[1] .. " stays closed both ways",
    granted_out.bike_forward == "false" and granted_out.bike_backward == "false" and granted_out["mtb:scale"] == nil,
    tostring(granted_out.bike_forward) .. "/" .. tostring(granted_out.bike_backward))
end
local _, towpath_out = transform_way({
  highway = "path", bicycle = "designated", surface = "dirt", ["mtb:scale:imba"] = "0",
  ["rm:trail_class"] = "yes",
})
check("the C&O towpath above lock 21 stays an open path (use 27)",
  tostring(towpath_out.use) == "27" and towpath_out.bike_forward == "true",
  tostring(towpath_out.use) .. " " .. tostring(towpath_out.bike_forward))

local _, illegal_out = transform_way({
  highway = "secondary", bridge = "yes", name = "Memorial Bridge",
  ["rm:bridge_bicycle"] = "no",
})
check("a fixture-illegal roadway bridge is barred",
  illegal_out.bicycle == "no", illegal_out.bicycle)
check("and upstream reads the bar in both directions",
  illegal_out.bike_forward == "false" and illegal_out.bike_backward == "false",
  tostring(illegal_out.bike_forward) .. "/" .. tostring(illegal_out.bike_backward))

-- The third case is what tells an inverted comparison from a merely wrong one:
-- a way the fixture has no opinion about must arrive exactly as OSM tagged it,
-- with no bicycle key read at all.
local _, silent_out = transform_way({
  highway = "secondary", bridge = "yes", name = "Memorial Bridge",
})
check("a bridge with no fixture row keeps upstream's own reading",
  silent_out.bicycle == nil and silent_out.bike_tag == nil,
  tostring(silent_out.bicycle) .. "/" .. tostring(silent_out.bike_tag))
check("and stays routable on upstream's defaults", silent_out.bike_forward == "true",
  silent_out.bike_forward)

-- The untouched case is the base tagging the two writes above are measured
-- against: without the fixture row this bridge is barred by its own `bicycle=no`.
local _, base_out = transform_way(bridge)
check("the bridge's own bicycle=no bars it without a fixture row",
  base_out.bike_forward == "false", base_out.bike_forward)

-- ---------------------------------------------------------------------------
-- `rm:lit` and `rm:reviewer_surface` reach the graph as the attributes they name.
--
-- `derived_from` is five one-line joins and three of them were pinned. The
-- `rm:lit` line could be deleted outright, and its comparison inverted from
-- `== "yes"` to `~= "yes"`, with both Lua suites and the whole Python suite
-- green: the pipeline's side asserts that the tag is injected and
-- test_remap.lua asserts what `remap_way` does with `derived.lit`, and nothing
-- ran a way carrying the tag through the entry point. Under the inversion every
-- lit street in the region arrives in the graph as unlit and every unlit one as
-- lit, which is the input the night-ride preference reads.
--
-- Read at upstream's own output rather than at the remap's change set, for the
-- same reason the bridge cases above are: upstream maps `lit` through a value
-- table of its own (`yes`/`24/7`/`automatic`/... to "true"), so this is the
-- whole join from the injected tag to the attribute costing sees.
-- ---------------------------------------------------------------------------

local _, lit_out = transform_way({ highway = "residential", ["rm:lit"] = "yes" })
check("rm:lit=yes reaches the graph as lit", lit_out.lit == "true", lit_out.lit)
local _, unlit_out = transform_way({ highway = "residential", ["rm:lit"] = "no" })
check("rm:lit=no reaches the graph as unlit", unlit_out.lit == "false", unlit_out.lit)
check("the derived tag itself never reaches the tile build", lit_out["rm:lit"] == nil)

-- The third case is what tells a deleted join from an inverted one: a way the
-- pipeline said nothing about keeps upstream's own reading of the OSM tag.
local _, lit_silent = transform_way({ highway = "tertiary" })
check("a way with no rm:lit carries no lit attribute", lit_silent.lit == nil,
  tostring(lit_silent.lit))
-- But a residential street with no `lit` tag at all reaches the graph as lit (graph.lua's
-- LIT_UNLESS_TAGGED, 2026-12-10: street lights are the norm there and few are tagged, so a
-- run after dark took "lit" to mean "main road"); tagged or read unlit, it stays unlit; and
-- a path, a track or a service way with no tag says nothing.
do
  for _, class in ipairs({ "residential", "living_street" }) do
    local _, untagged = transform_way({ highway = class })
    check("an untagged " .. class .. " reaches the graph as lit", untagged.lit == "true",
      tostring(untagged.lit))
  end
  for _, class in ipairs({ "secondary", "unclassified", "service", "cycleway", "path",
                           "footway", "track" }) do
    local _, untagged = transform_way({ highway = class })
    check("an untagged " .. class .. " carries no lit attribute", untagged.lit == nil,
      tostring(untagged.lit))
  end
  local _, osm_unlit = transform_way({ highway = "residential", lit = "no" })
  check("a residential street tagged lit=no stays unlit", osm_unlit.lit == "false",
    tostring(osm_unlit.lit))
  local _, derived_unlit = transform_way({ highway = "residential", ["rm:lit"] = "no" })
  check("and so does one the pipeline read as unlit", derived_unlit.lit == "false",
    tostring(derived_unlit.lit))
end
local _, osm_lit = transform_way({ highway = "residential", lit = "24/7" })
check("and upstream's own reading of lit=24/7 is untouched", osm_lit.lit == "true", osm_lit.lit)
-- And the derived value is the one that wins where both are present, which is
-- the point of deriving it: `lit=disused` is a value upstream reads as unlit.
local _, overridden = transform_way({ highway = "residential", lit = "disused", ["rm:lit"] = "yes" })
check("the derived value overrides the way's own", overridden.lit == "true", overridden.lit)

-- `rm:reviewer_surface` is the same shape of join and was equally unpinned: the
-- value has to arrive in `derived` before `bounded_surface` can cap it, and a
-- deleted line leaves every reviewer penalty inert with nothing failing.
local _, penalised = transform_way({
  highway = "residential", surface = "paved", ["rm:reviewer_surface"] = "gravel",
})
check("a reviewer surface penalty reaches the graph, capped",
  penalised.surface == "compacted", penalised.surface)
check("and the derived tag is stripped", penalised["rm:reviewer_surface"] == nil)
local _, unpenalised = transform_way({ highway = "residential", surface = "paved" })
check("a way with no penalty keeps its surveyed surface",
  unpenalised.surface == "paved", unpenalised.surface)

-- The stress penalty (tier 3 and up) reaches the graph as upstream's own
-- `bicycle=use_sidepath`, which upstream reads as bicycle access both ways: a
-- cost, not a bar. Read at upstream's output, with the 11th Street landing's
-- own shapes, curated LTS 4 since the ordinary-ride penalty that used to mark
-- them was retired (owner, 2026-09-27): opened by an access override
-- (`bicycle=yes`), and the span, opened over OSM's `bicycle=no` by the
-- fixture's legality row.
local landing = { highway = "secondary", bicycle = "yes", foot = "no" }
local span = { highway = "secondary", bicycle = "no", foot = "no", bridge = "yes",
  ["rm:bridge_bicycle"] = "yes" }
for label, tags in pairs({ landing = landing, span = span }) do
  local marked = {}
  for k, v in pairs(tags) do marked[k] = v end
  marked["rm:stress_tier"] = "4"
  local _, out = transform_way(marked)
  check("the penalty reaches the graph on the " .. label,
    out.bicycle == "use_sidepath", tostring(out.bicycle))
  check("and the " .. label .. " stays open both ways",
    out.bike_forward == "true" and out.bike_backward == "true",
    tostring(out.bike_forward) .. "/" .. tostring(out.bike_backward))
  check("and the derived tag is stripped from the " .. label, out["rm:stress_tier"] == nil)
  local plain_tags = {}
  for k, v in pairs(tags) do plain_tags[k] = v end
  local _, plain = transform_way(plain_tags)
  check("without it the " .. label .. " is plain bicycle=yes",
    plain.bicycle == "yes", tostring(plain.bicycle))
  local old_tags = {}
  for k, v in pairs(tags) do old_tags[k] = v end
  old_tags["rm:ordinary_ride_penalty"] = "yes"
  local _, old = transform_way(old_tags)
  check("the retired rm:ordinary_ride_penalty is read by nothing on the " .. label,
    old.bicycle == "yes", tostring(old.bicycle))
end
-- And it opens nothing: the landing as OSM tags it, before the override.
local _, barred = transform_way({ highway = "secondary", bicycle = "no", foot = "no",
  ["rm:stress_tier"] = "4" })
check("the penalty leaves a barred way barred",
  barred.bike_forward == "false" and barred.bike_backward == "false",
  tostring(barred.bike_forward))
-- Nor a way barred by its road class alone. An untagged motorway, footway,
-- pedestrian street, bridleway, busway or platform is closed to a bicycle by
-- upstream's highway table, and `use_sidepath` would open it (upstream reads
-- it as "true" over the class default). Every class in that table, read at
-- upstream's output: the penalty changes no class's bicycle access.
local penalty_remap = require("routemaker_remap")
check("the vendored upstream exposes its highway table", type(highway) == "table")
local classes = {}
for class in pairs(highway) do classes[#classes + 1] = class end
table.sort(classes)
local function class_access(tags)
  local _, out = transform_way(tags)
  return tostring(out and out.bike_forward) .. "/" .. tostring(out and out.bike_backward)
end
local function with_penalty(tags)
  local marked = { ["rm:stress_tier"] = "4" }
  for k, v in pairs(tags) do marked[k] = v end
  return marked
end
for _, class in ipairs(classes) do
  -- impassable=yes (NOTRAIL re-check should-fix 1): upstream closes every
  -- mode on it, and an untagged `use_sidepath` would have opened it again.
  for label, extra in pairs({ bare = {}, ["access=yes"] = { access = "yes" },
                              ["foot=designated"] = { foot = "designated" },
                              ["impassable=yes"] = { impassable = "yes" },
                              -- From 3.6.0 upstream closes it too (valhalla#5023).
                              ["smoothness=impassable"] = { smoothness = "impassable" } }) do
    local plain = { highway = class }
    for k, v in pairs(extra) do plain[k] = v end
    check("the penalty leaves highway=" .. class .. " (" .. label .. ") as its class leaves it",
      class_access(with_penalty(plain)) == class_access(plain),
      class_access(plain) .. " plain, " .. class_access(with_penalty(plain)) .. " penalised")
  end
  check("the remap's by-default table agrees with upstream on highway=" .. class,
    (penalty_remap.BICYCLE_BY_DEFAULT_HIGHWAY[class] == true)
      == (highway[class].bike_forward == "true"))
end
for class in pairs(penalty_remap.BICYCLE_BY_DEFAULT_HIGHWAY) do
  check("highway=" .. class .. " is a class upstream's table knows", highway[class] ~= nil)
end
for _, tags in ipairs({
  { highway = "footway", footway = "sidewalk" },
  { highway = "construction", construction = "motorway" },
}) do
  check("the penalty leaves highway=" .. tags.highway .. " as it was",
    class_access(with_penalty(tags)) == class_access(tags), class_access(with_penalty(tags)))
end

-- ---------------------------------------------------------------------------
-- gate_cost applies only where tagged_access is 0.
-- ---------------------------------------------------------------------------

local function transform_node(tags)
  local kv, n = {}, 0
  for k, v in pairs(tags) do kv[k] = v ; n = n + 1 end
  local _, out = nodes_proc(kv, n)
  return out
end

-- The bicycle bit of upstream's access mask, which must not move when a
-- motor-vehicle key is cleared.
local function bike_allowed(out)
  return math.floor(tonumber(out.access_mask) / 4) % 2 == 1
end

local motor_barrier = transform_node({ barrier = "cycle_barrier", motor_vehicle = "no" })
check("a cycle barrier tagged motor_vehicle=no becomes a gate",
  motor_barrier.gate == "true", motor_barrier.gate)
check("and reaches tagged_access 0, so gate_cost applies",
  motor_barrier.tagged_access == 0, motor_barrier.tagged_access)
check("with bicycle access unchanged", bike_allowed(motor_barrier))

local bollard = transform_node({ barrier = "bollard", maxwidth = "1.2", motorcar = "no" })
check("a narrow bollard tagged motorcar=no also reaches tagged_access 0",
  bollard.tagged_access == 0, bollard.tagged_access)

-- A restrictive bicycle tag is a real refusal and survives, tagged_access and
-- all: arming a cost dial is not a reason to widen access.
local closed_barrier = transform_node({ barrier = "cycle_barrier", bicycle = "no" })
check("a cycle barrier tagged bicycle=no keeps the refusal",
  closed_barrier.tagged_access == 1 and not bike_allowed(closed_barrier),
  closed_barrier.tagged_access)

-- vehicle=no is not cleared, and never needed to be: it is absent from
-- upstream's tagged_access test, so the dial was armed already.
local vehicle_barrier = transform_node({ barrier = "cycle_barrier", vehicle = "no" })
check("a cycle barrier tagged vehicle=no was never what held the dial off",
  vehicle_barrier.tagged_access == 0, vehicle_barrier.tagged_access)
check("and its refusal survives", not bike_allowed(vehicle_barrier))

;(function()
-- Barriers a bicycle is lifted over or squeezed through are gates (hunt T7, 2026-11-08):
-- before, a kissing gate was upstream's bollard and a stile or turnstile a plain node, and a
-- cargo bike passed all three at no cost. Each now pays the ride type's gate dial.
for _, kind in ipairs({ "kissing_gate", "stile", "turnstile" }) do
  local before_bike = bike_allowed(transform_node({ barrier = "bollard" }))
  local hard = transform_node({ barrier = kind })
  check("a " .. kind .. " is a gate", hard.gate == "true", hard.gate)
  check("a " .. kind .. " arms the gate dial (tagged_access 0)", hard.tagged_access == 0,
    hard.tagged_access)
  check("a " .. kind .. " stays open to a bicycle", bike_allowed(hard) and before_bike)
end

-- Hunt 4 R4-2 (the owner, 2026-11-09: "Yes. Tandems regularly use that trail."): the bare
-- Riverwalk gates reach the graph as plain nodes, open to everyone as before, so no ride
-- type's gate charge applies (the owner's card, 2026-11-09: "Free for everyone"); a narrow
-- gate, a locked gate and a cycle barrier are still gates.
local riverwalk = transform_node({ barrier = "gate" })
check("a bare trail gate is not a gate in the graph", riverwalk.gate == "false", riverwalk.gate)
check("and stays open to a bicycle and on foot", bike_allowed(riverwalk)
  and math.floor(tonumber(riverwalk.access_mask) / 2) % 2 == 1, riverwalk.access_mask)
local narrow_gate = transform_node({ barrier = "gate", maxwidth = "1.0" })
check("a gate narrower than 1.5 m is still a gate", narrow_gate.gate == "true", narrow_gate.gate)
check("and arms the gate dial", narrow_gate.tagged_access == 0, narrow_gate.tagged_access)
local locked_gate = transform_node({ barrier = "gate", locked = "yes" })
check("a locked gate is still a gate in the graph", locked_gate.gate == "true", locked_gate.gate)

-- A gate or bollard a bicycle passes is not flagged private for being private to cars
-- (hunt H2, T3, C3, 2026-11-08): the two gates on car-free Beach Drive NW (nodes 971094676
-- and 13314069319) cost every ride 480 s. Before: private=true.
local beach = transform_node({ barrier = "gate", bicycle = "yes", foot = "yes", motor_vehicle = "private" })
check("the Beach Drive NW gate is not private for a bicycle", beach.private == "false", beach.private)
check("and is still open to a bicycle", bike_allowed(beach))
check("and closed to cars", math.floor(tonumber(beach.access_mask)) % 2 == 0, beach.access_mask)
for _, tags in ipairs({
  { barrier = "gate", motor_vehicle = "private" },
  { barrier = "swing_gate", bicycle = "permissive", foot = "permissive", motor_vehicle = "private" },
  { barrier = "gate", motor_vehicle = "destination" },
  { barrier = "bollard", motor_vehicle = "private" },
  { barrier = "lift_gate", access = "private", bicycle = "yes", foot = "yes" },
  { barrier = "bollard", access = "private", bicycle = "yes" },
}) do
  local out = transform_node(tags)
  local label = tags.barrier .. (tags.access and (" access=" .. tags.access) or "")
    .. (tags.motor_vehicle and (" motor_vehicle=" .. tags.motor_vehicle) or "")
  check("a bike-open " .. label .. " is not private", out.private == "false", out.private)
  check("and a bicycle still passes the " .. label, bike_allowed(out))
end
local private_lift = transform_node({ barrier = "lift_gate", access = "private", bicycle = "yes" })
check("a private lift gate with bicycle=yes stays open on foot", math.floor(tonumber(private_lift.access_mask) / 2) % 2 == 1,
  private_lift.access_mask)
local private_gate = transform_node({ barrier = "gate", access = "private" })
check("a gate private to everyone stays private", private_gate.private == "true", private_gate.private)
local refused = transform_node({ barrier = "gate", bicycle = "no", motor_vehicle = "private" })
check("a gate that refuses a bicycle is left as it is", refused.private == "true"
  and not bike_allowed(refused), refused.private)
end)()

-- ---------------------------------------------------------------------------
-- A violation is loud and leaves the element where it was.
--
-- error() inside an entry point does not halt a build: Transform catches it and
-- returns an empty tag map, so the element is silently stripped and dropped -
-- the opposite of what both guards claimed to do.
-- ---------------------------------------------------------------------------

local remap = require("routemaker_remap")

local logged = {}
local real_stderr = io.stderr
io.stderr = { write = function(_, line) logged[#logged + 1] = line end }

local real_remap_way = remap.remap_way
remap.remap_way = function() return { highway = "motorway", cycleway = "track" } end
local before = #remap.violations
local forbidden_ok, forbidden_filter, forbidden_out =
  pcall(ways_proc, { highway = "residential", name = "Ordinary Street" }, 2)
remap.remap_way = real_remap_way

check("a forbidden write does not raise", forbidden_ok, forbidden_filter)
check("the way is kept rather than blanked", forbidden_filter == 0, forbidden_filter)
check("the way keeps the class it arrived with",
  forbidden_out and forbidden_out.highway == "residential", forbidden_out and forbidden_out.highway)
check("the rest of the tags survive", forbidden_out and forbidden_out.name == "Ordinary Street")
check("the permitted part of the change still applies", forbidden_out.cycleway == "track")
check("the violation is recorded", #remap.violations == before + 1)
check("the element carries the sentinel", forbidden_out[remap.VIOLATION_TAG] ~= nil,
  forbidden_out[remap.VIOLATION_TAG])
check("and a line goes to the build log under the searched prefix",
  #logged == 1 and logged[1]:find(remap.VIOLATION_LOG_PREFIX, 1, true) == 1, logged[1])

-- The border guard, which is the one whose error() deleted the node it exists
-- to protect.
logged = {}
local real_remap_node = remap.remap_node
remap.remap_node = function() return { bicycle = "no" } end
before = #remap.violations
local border_ok, _, border_out =
  pcall(nodes_proc, { barrier = "border_control", name = "State Line" }, 2)
remap.remap_node = real_remap_node

check("a denying border change does not raise", border_ok)
check("the border node is not blanked", border_out and border_out.name == "State Line")
check("upstream still sees a border control", border_out.border_control == "true")
check("the denying change is refused rather than applied", border_out.bicycle == nil,
  border_out.bicycle)
check("bicycle access at the border survives", bike_allowed(border_out))
check("the violation is recorded and logged", #remap.violations == before + 1 and #logged == 1)

-- And the node the guard must not catch, which is what the second half of its
-- condition is for: a border control this remap wrote nothing to. OSM tags a
-- genuinely closed crossing `access=no`, so the merged tags deny bicycle access
-- on their own - and denying it is upstream's reading, not a change of this
-- project's making. Testing `denies_bicycle_at_border` alone cannot see the
-- difference: it answers true here either way. Drop `next(changes) ~= nil` and
-- every closed border crossing in the extract raises a violation, tags the node
-- with the sentinel and puts a line under the searched prefix into the build
-- log, which the validation stage fails the rebuild on.
logged = {}
before = #remap.violations
local closed_border_ok, _, closed_border_out =
  pcall(nodes_proc, { barrier = "border_control", access = "no", name = "Closed Crossing" }, 3)

check("a closed border crossing does not raise", closed_border_ok)
check("upstream's own closure is not this remap's violation",
  #remap.violations == before, #remap.violations - before)
check("and nothing reaches the build log for it", #logged == 0, logged[1])
check("the node carries no violation sentinel",
  closed_border_out and closed_border_out[remap.VIOLATION_TAG] == nil,
  closed_border_out and closed_border_out[remap.VIOLATION_TAG])
check("and passes through to upstream as the border control it is",
  closed_border_out and closed_border_out.border_control == "true",
  closed_border_out and closed_border_out.border_control)

io.stderr = real_stderr

-- ---------------------------------------------------------------------------
-- Every value this remap can emit onto a bicycle key is one upstream reads.
-- Read out of the vendored table rather than remembered: a value outside it
-- maps to nil, which drops the override instead of granting it.
-- ---------------------------------------------------------------------------
check("the vendored upstream exposes its bicycle table", type(bicycle) == "table")
for value in pairs(remap.EMITTABLE_BICYCLE) do
  check("upstream's bicycle table carries '" .. value .. "'", bicycle[value] ~= nil)
end
check("customers is ranked but never emitted",
  remap.ACCESS_RANK.customers ~= nil and remap.EMITTABLE_BICYCLE.customers == nil
    and bicycle["customers"] == nil)

local customers_only = remap.remap_conditional_access(
  { bicycle = "no", ["bicycle:conditional"] = "customers @ (Mo-Su 08:00-20:00)" })
check("a conditional that only upstream cannot express writes nothing",
  next(customers_only) == nil)

-- Loading twice would capture this file's own entry points as "upstream".
local twice_ok, twice_err = pcall(dofile, "lua/graph.lua")
check("a second load is refused rather than left to recurse",
  not twice_ok and tostring(twice_err):find("loaded twice", 1, true) ~= nil, twice_err)

-- cycleway:both reaches the costing once spelled out as the two sides.
local both_plain = { highway = "primary", ["cycleway:both"] = "track" }
local both_derived = { highway = "primary", ["cycleway:both"] = "track", ["rm:facility"] = "protected" }
local remap_module = require("routemaker_remap")
local real_split = remap_module.split_both
remap_module.split_both = function() end
check("without the split upstream prices cycleway:both=track as no lane",
  lane_and_access(both_derived) == 0, lane_and_access(both_derived))
remap_module.split_both = real_split
check("with the remap it is a separated lane", lane_and_access(both_derived) == 3,
  lane_and_access(both_derived))
check("and access is what it was", same_access(both_plain, both_derived))
local _, left_out = transform_way(both_derived)
check("on the left side too", tonumber(left_out.cycle_lane_left) == 3, left_out.cycle_lane_left)

-- Tier 5 reaches upstream as an alley (use 5) and nothing else: not
-- destination-only, access unchanged. OSM's own alleys become service roads
-- (use 11), so only tier-5 ways pay the alley charge.
local plain5 = { highway = "trunk", expressway = "yes", maxspeed = "55 mph" }
local avoid5 = { highway = "trunk", expressway = "yes", maxspeed = "55 mph", ["rm:stress_tier"] = "5" }
local _, plain5_out = transform_way(plain5)
local _, avoid5_out = transform_way(avoid5)
check("upstream alone: an ordinary trunk", tonumber(plain5_out.use) == 0, plain5_out.use)
check("tier 5: an alley", tonumber(avoid5_out.use) == 5, avoid5_out.use)
check("not destination-only", avoid5_out.private == plain5_out.private, avoid5_out.private)
check("and a bicycle may still ride it both ways", avoid5_out.bike_forward == "true"
  and avoid5_out.bike_backward == plain5_out.bike_backward)
local _, real_alley = transform_way({ highway = "service", service = "alley" })
check("OSM's own alley is a service road in the graph", tonumber(real_alley.use) == 11, real_alley.use)
check("and stays open", real_alley.bike_forward == "true")
local local_access = { highway = "residential", motor_vehicle = "destination", ["rm:stress_tier"] = "1" }
local _, local_out = transform_way(local_access)
check("a local-access street stays destination-only, as before", local_out.private == "true",
  local_out.private)
check("and is no alley", tonumber(local_out.use) == 0, local_out.use)

-- A parking aisle a bicycle is invited onto is a service road in the graph, not
-- upstream's parking aisle (use 6), which Valhalla's parser makes destination-only
-- (the Trolley Trail's link at Queensbury Rd, way 967106155, owner report
-- 2026-10-18). Without the grant, or behind a closed gate, it stays an aisle.
local _, link_aisle = transform_way({ highway = "service", service = "parking_aisle", bicycle = "yes" })
check("a bike-open parking aisle is a service road in the graph", tonumber(link_aisle.use) == 11,
  link_aisle.use)
check("and is open both ways", link_aisle.bike_forward == "true" and link_aisle.bike_backward == "true")
check("and is not destination-only", link_aisle.private == "false", link_aisle.private)
local _, motor_private = transform_way({ highway = "service", service = "parking_aisle", bicycle = "yes",
  motor_vehicle = "private" })
-- Private to cars alone, a bicycle's way is not destination-only for the bicycle
-- (M.private_to_motors_only; the owner, 2026-11-08). It was until then.
check("a bike-open aisle private to cars alone is not destination-only",
  motor_private.private == "false" and motor_private.bike_forward == "true", motor_private.private)
check("and is still closed to cars", motor_private.auto_forward == "false", motor_private.auto_forward)
do
-- The Mount Vernon Trail at Belle Haven Marina (way 984055921): a service road
-- `motor_vehicle=private` + `bicycle=yes`. Destination-only, it cost bicycles 600 s to
-- enter, and routes left the trail to cross the GW Parkway at grade (owner report
-- 2026-11-08).
local _, marina = transform_way({ highway = "service", name = "Mount Vernon Trail", access = "yes",
  bicycle = "yes", foot = "yes", motor_vehicle = "private", surface = "paved" })
check("the Mount Vernon Trail's marina road is not destination-only", marina.private == "false",
  marina.private)
check("and is open to bicycles both ways", marina.bike_forward == "true" and marina.bike_backward == "true")
-- The owner, 2026-11-08: "Destination only should also include a stop". A service road a
-- bicycle passes along is no longer destination-only for it, with no bicycle tag (its class
-- opens it) or beside a private `access` its own bicycle tag outranks. Until then these two
-- checks pinned that both stayed destination-only (hunt H1, T4).
local _, car_private = transform_way({ highway = "service", motor_vehicle = "private" })
check("a service road private to cars with no bicycle tag is not destination-only",
  car_private.private == "false" and car_private.bike_forward == "true", car_private.private)
check("and is still closed to cars", car_private.auto_forward == "false", car_private.auto_forward)
local _, all_private = transform_way({ highway = "service", access = "private", bicycle = "yes",
  motor_vehicle = "private" })
check("access=private with bicycle=yes on a service road is not destination-only",
  all_private.private == "false" and all_private.bike_forward == "true", all_private.private)
check("and is closed to cars", all_private.auto_forward == "false", all_private.auto_forward)
check("and open on foot", all_private.pedestrian_forward == "true", all_private.pedestrian_forward)
local _, drive_private = transform_way({ highway = "service", service = "driveway",
  motor_vehicle = "private" })
check("a private driveway stays destination-only (a stop)", drive_private.private == "true",
  drive_private.private)
local _, lot_private = transform_way({ highway = "service", service = "parking_aisle",
  access = "customers", bicycle = "yes" })
check("a business's lot stays destination-only (a stop)", lot_private.private == "true",
  lot_private.private)
local _, gated = transform_way({ highway = "residential", access = "private", bicycle = "yes" })
check("a gated complex's street stays destination-only (a stop)", gated.private == "true",
  gated.private)
local _, gated_trail = transform_way({ highway = "path", access = "no", bicycle = "yes", foot = "yes",
  motor_vehicle = "private" })
check("a gated trail, access=no + bicycle=yes + motor_vehicle=private, is not destination-only",
  gated_trail.private == "false" and gated_trail.bike_forward == "true", gated_trail.private)
local _, bragers = transform_way({ highway = "unclassified", name = "Bragers Road", access = "private",
  motor_vehicle = "private", bicycle = "designated", foot = "designated", ["rm:stress_tier"] = "2" })
check("the WB&A Trail on Bragers Road is not destination-only", bragers.private == "false"
  and bragers.bike_forward == "true", bragers.private)
check("and Bragers Road is closed to cars", bragers.auto_forward == "false", bragers.auto_forward)
local _, pentagon = transform_way({ highway = "footway", footway = "sidewalk", access = "private",
  bicycle = "yes", foot = "yes" })
check("the Pentagon sidewalk, access=private + bicycle=yes, is not destination-only",
  pentagon.private == "false" and pentagon.bike_forward == "true", pentagon.private)
end
local _, plain_aisle = transform_way({ highway = "service", service = "parking_aisle" })
check("an aisle that says nothing of bicycles stays an aisle", tonumber(plain_aisle.use) == 6,
  plain_aisle.use)
local _, trail_aisle = transform_way({ highway = "service", service = "parking_aisle",
  ["rm:aisle_link"] = "yes" })
check("an aisle the rebuild names a trail's link is a service road in the graph",
  tonumber(trail_aisle.use) == 11, trail_aisle.use)
check("and is not destination-only", trail_aisle.private == "false", trail_aisle.private)
check("and that mark never reaches the tile build", trail_aisle["rm:aisle_link"] == nil)
local _, private_aisle = transform_way({ highway = "service", service = "parking_aisle",
  bicycle = "yes", access = "private" })
check("a private lot's aisle stays an aisle", tonumber(private_aisle.use) == 6, private_aisle.use)

-- Graded: upstream reads the tier-4 marks as the edge's speed and lanes, and
-- nothing about access.
local plain4 = { highway = "secondary", maxspeed = "35 mph", lanes = "2" }
local marked4 = { highway = "secondary", maxspeed = "35 mph", lanes = "2", ["rm:stress_tier"] = "4" }
local marked3 = { highway = "secondary", maxspeed = "35 mph", lanes = "2", ["rm:stress_tier"] = "3" }
local _, plain4_out = transform_way(plain4)
local _, marked4_out = transform_way(marked4)
local _, marked3_out = transform_way(marked3)
check("tier 4: the top practical speed", tonumber(marked4_out.average_speed) == 140,
  tostring(marked4_out.average_speed))
check("and the top lane count each way", tonumber(marked4_out.forward_lanes) == 15
  and tonumber(marked4_out.backward_lanes) == 15,
  tostring(marked4_out.forward_lanes) .. "/" .. tostring(marked4_out.backward_lanes))
check("and the speed limit is OSM's", marked4_out.max_speed == plain4_out.max_speed,
  tostring(marked4_out.max_speed))
check("tier 3: none", marked3_out.average_speed == nil and marked3_out.forward_lanes == nil,
  tostring(marked3_out.average_speed))
check("and truck access is upstream's own", marked4_out.truck_forward == plain4_out.truck_forward)
check("and car access too", marked4_out.auto_forward == plain4_out.auto_forward)
check("and bicycle access both ways", marked4_out.bike_forward == "true" and marked4_out.bike_backward == "true")
local _, neutral4 = transform_way({ highway = "secondary", ["rm:stress_tier"] = "4", ["rm:facility_neutral"] = "yes" })
check("the no-trail variant: none", neutral4.average_speed == nil, tostring(neutral4.average_speed))

-- ---------------------------------------------------------------------------
-- Valhalla 3.6 (valhalla/valhalla#5560, #5802, #5023): access lists, `vehicle`
-- and `smoothness=impassable`, through the real transform.
-- ---------------------------------------------------------------------------

local function bike_of(tags)
  local filter, out = transform_way(tags)
  if filter ~= 0 or out == nil then return "dropped" end
  return tostring(out.bike_forward) .. "/" .. tostring(out.bike_backward)
end

-- Upstream alone reads a list part by part and lets a grant win; the remap
-- narrows it first, so a list that contradicts itself is closed.
for _, case in ipairs({
  { highway = "footway", bicycle = "no;yes" },
  { highway = "footway", bicycle = "yes;no" },
  { highway = "cycleway", bicycle = "no;designated" },
  { highway = "residential", access = "no;destination" },
  { highway = "residential", vehicle = "no;yes" },
  -- No `no` in them: the first part that is not a plain grant decides.
  { highway = "residential", access = "private;no" },
  { highway = "footway", bicycle = "private;no" },
  { highway = "residential", access = "agricultural;yes" },
  { highway = "residential", access = "no", cycleway = "no;lane" },
}) do
  local label = {}
  for k, v in pairs(case) do label[#label + 1] = k .. "=" .. v end
  table.sort(label)
  local result = bike_of(case)
  check("an access list that says no is closed: " .. table.concat(label, " "),
    result == "dropped" or result == "false/false", result)
end
check("a list of grants alone stays open",
  bike_of({ highway = "footway", bicycle = "yes;designated" }) == "true/true",
  bike_of({ highway = "footway", bicycle = "yes;designated" }))
-- Each direction's list too: upstream reads the bicycle:* and the vehicle:*
-- fallback part by part.
for _, case in ipairs({
  { key = "bicycle:forward", side = "bike_forward" },
  { key = "bicycle:backward", side = "bike_backward" },
  { key = "vehicle:forward", side = "bike_forward" },
  { key = "vehicle:backward", side = "bike_backward" },
}) do
  local _, out = transform_way({ highway = "residential", [case.key] = "no;yes" })
  check(case.key .. "=no;yes closes that direction", out ~= nil and out[case.side] == "false",
    out and tostring(out[case.side]))
end
-- A node's access list is narrowed as a way's is.
for _, tags in ipairs({
  { barrier = "gate", access = "no;yes" },
  { barrier = "bollard", access = "no;yes" },
  { barrier = "gate", bicycle = "no;yes" },
}) do
  local out = transform_node(tags)
  check("a node's list that says no bars bicycles: " .. tags.barrier .. " "
      .. (tags.access and "access" or "bicycle"),
    not bike_allowed(out), tostring(out.access_mask))
end
local narrowed = { highway = "footway", bicycle = "no;yes" }
remap.narrow_access_lists(narrowed)
check("the narrowing rewrites the tag in place", narrowed.bicycle == "no", narrowed.bicycle)

-- `vehicle` now speaks for bicycles.
check("vehicle=no closes a residential street to bicycles",
  bike_of({ highway = "residential", vehicle = "no" }) ~= "true/true",
  bike_of({ highway = "residential", vehicle = "no" }))
check("vehicle=agricultural now closes it too",
  bike_of({ highway = "residential", vehicle = "agricultural" }) ~= "true/true",
  bike_of({ highway = "residential", vehicle = "agricultural" }))
for _, value in ipairs({ "emergency", "psv" }) do
  for _, class in ipairs({ "residential", "service", "track", "path" }) do
    for _, tier in ipairs({ "1", "4" }) do
      local case = { highway = class, vehicle = value, ["rm:stress_tier"] = tier }
      check("vehicle=" .. value .. " closes a " .. class .. " at tier " .. tier,
        bike_of(case) == "false/false" or bike_of(case) == "dropped", bike_of(case))
    end
  end
  check("unless a bicycle tag opens it",
    bike_of({ highway = "service", vehicle = value, bicycle = "yes" }) == "true/true")
  check("or a cycleway tag does",
    bike_of({ highway = "service", vehicle = value, cycleway = "lane" }) == "true/true")
  for _, tag in ipairs({
    { "cycleway", "no" }, { "cycleway", "none" }, { "cycleway", "separate" },
    { "bicycle_road", "no" }, { "cyclestreet", "no" }, { "bicycle", "unknown" },
  }) do
    local case = { highway = "service", vehicle = value, [tag[1]] = tag[2] }
    check("vehicle=" .. value .. " stays closed with " .. tag[1] .. "=" .. tag[2],
      bike_of(case) == "false/false" or bike_of(case) == "dropped", bike_of(case))
  end
  local one = { highway = "service", vehicle = value, ["bicycle:forward"] = "yes" }
  check("a direction's own bicycle tag opens that direction alone",
    bike_of(one) == "true/false", bike_of(one))
end
check("vehicle=yes opens a footway (a bicycle is a vehicle)",
  bike_of({ highway = "footway", vehicle = "yes" }) == "true/true",
  bike_of({ highway = "footway", vehicle = "yes" }))
for _, class in ipairs({ "motorway", "motorway_link" }) do
  for _, grant in ipairs({ "yes", "designated", "permissive", "destination", "yes;designated" }) do
    check("but not a " .. class .. ": vehicle=" .. grant .. " is not a bicycle grant",
      bike_of({ highway = class, vehicle = grant }) ~= "true/true",
      bike_of({ highway = class, vehicle = grant }))
  end
  check("a " .. class .. " the mapper opens to bicycles stays open",
    bike_of({ highway = class, vehicle = "yes", bicycle = "yes" }) == "true/true",
    bike_of({ highway = class, vehicle = "yes", bicycle = "yes" }))
end

-- A restricted vehicle grant opens nothing the class or access closed.
for _, case in ipairs({
  { highway = "residential", access = "no", vehicle = "delivery" },
  { highway = "residential", access = "no", vehicle = "restricted" },
  { highway = "footway", vehicle = "permit" },
  { highway = "footway", vehicle = "private" },
  { highway = "pedestrian", vehicle = "residents" },
}) do
  check("a restricted vehicle grant keeps a closed way closed: " .. case.highway .. " "
      .. tostring(case.access) .. " " .. case.vehicle,
    bike_of(case) ~= "true/true", bike_of(case))
end
check("but on a road open by its class it reads as upstream reads it",
  bike_of({ highway = "residential", vehicle = "private" }) == "true/true",
  bike_of({ highway = "residential", vehicle = "private" }))
check("and a public vehicle grant on access=no stands",
  bike_of({ highway = "residential", access = "no", vehicle = "yes" }) == "true/true",
  bike_of({ highway = "residential", access = "no", vehicle = "yes" }))
-- A military or restricted way is not the public's: destination-only, as a private one is, so
-- a route may end there and never cuts through.
for _, value in ipairs({ "military", "restricted", "private" }) do
  for _, class in ipairs({ "residential", "service", "track", "path" }) do
    for _, key in ipairs({ "access", "vehicle" }) do
      for _, tier in ipairs({ "1", "4" }) do
        local _, out = transform_way({ highway = class, [key] = value, ["rm:stress_tier"] = tier })
        check(key .. "=" .. value .. " makes a " .. class .. " destination-only at tier " .. tier,
          out.private == "true" and out.bike_forward == "true" and out.bike_backward == "true",
          tostring(out.private) .. " " .. tostring(out.bike_forward))
      end
    end
  end
end
for _, value in ipairs({ "military", "restricted" }) do
  local _, out = transform_way({ highway = "service", access = value, bicycle = "yes" })
  check("a bicycle tag still passes along access=" .. value,
    out.private ~= "true" and out.bike_forward == "true", out.private)
  for _, key in ipairs({ "access", "vehicle" }) do
    check(key .. "=" .. value .. " opens no footway",
      bike_of({ highway = "footway", [key] = value }) ~= "true/true")
  end
  check("nor a closed road",
    bike_of({ highway = "residential", access = "no", vehicle = value }) ~= "true/true")
end
for _, case in ipairs({ { motorroad = "yes" } }) do
  local tags = { highway = "primary", oneway = "yes", cycleway = "opposite_lane" }
  for k, v in pairs(case) do tags[k] = v end
  check("a contraflow lane does not reopen a closed one-way", bike_of(tags) == "false/false", bike_of(tags))
  tags["bicycle:backward"] = "yes"
  check("a directional bicycle tag still opens its own direction",
    bike_of(tags) == "false/true", bike_of(tags))
end
check("access=private stays open to its own door",
  bike_of({ highway = "residential", access = "private" }) == "true/true")
check("a cycleway tag speaks before vehicle and is not overwritten", (function()
  local changes = remap.remap_way({ highway = "footway", vehicle = "private", cycleway = "track" }, {})
  return changes.bicycle == nil
end)())

-- smoothness as a surface (3.6.0, #4949) is not taken until the owner says.
check("smoothness comes off a way with no surface",
  remap.remap_way({ highway = "residential", smoothness = "intermediate" }, {}).smoothness == remap.REMOVE)
check("but not off one whose surface says",
  remap.remap_way({ highway = "residential", smoothness = "bad", surface = "asphalt" }, {}).smoothness == nil)
check("nor off one whose tracktype says",
  remap.remap_way({ highway = "track", smoothness = "bad", tracktype = "grade2" }, {}).smoothness == nil)
check("and smoothness=impassable stays, to close the way",
  remap.remap_way({ highway = "residential", smoothness = "impassable" }, {}).smoothness == nil)
local _, smooth_out = transform_way({ highway = "path", smoothness = "horrible" })
check("so upstream never sees it", smooth_out ~= nil and smooth_out.smoothness == nil,
  smooth_out and tostring(smooth_out.smoothness))

-- smoothness=impassable: closed by upstream, and no write of the remap's
-- reopens it - not the stress penalty, a real alley's charge, the facility
-- class or a bridge's legality row.
for label, derived in pairs({
  ["tier 4"] = { ["rm:stress_tier"] = "4" },
  ["a closed road"] = { ["rm:facility"] = "path" },
  ["a legal bridge"] = { ["rm:bridge_bicycle"] = "yes" },
}) do
  local tags = { highway = "residential", smoothness = "impassable" }
  for k, v in pairs(derived) do tags[k] = v end
  check("smoothness=impassable stays closed with " .. label,
    bike_of(tags) ~= "true/true", bike_of(tags))
end
local alley = { highway = "service", service = "alley", smoothness = "impassable", ["rm:stress_tier"] = "2" }
check("an impassable alley stays closed", bike_of(alley) ~= "true/true", bike_of(alley))
local impassable_path = { highway = "residential", impassable = "yes", ["rm:facility"] = "path" }
check("so does impassable=yes called a closed road",
  bike_of(impassable_path) ~= "true/true", bike_of(impassable_path))
check("a mapper's own bicycle=yes on it is upstream's to honour",
  bike_of({ highway = "residential", smoothness = "impassable", bicycle = "yes" }) == "true/true",
  bike_of({ highway = "residential", smoothness = "impassable", bicycle = "yes" }))

-- From 3.7.0 the parser types an `amenity=parking` node as parking, which can
-- overwrite a gate or a bollard type and drop its gate cost. The tag comes off
-- a barrier; a plain parking node keeps it.
-- A narrow gate: a wide, bare one is no longer a gate at all (hunt 4 R4-2, below).
local parking_gate = transform_node({ barrier = "gate", maxwidth = "1.2", amenity = "parking" })
check("a gate that is also tagged amenity=parking stays a gate",
  parking_gate.gate == "true" and parking_gate.amenity == nil, parking_gate.amenity)
local parking_bollard = transform_node({ barrier = "bollard", amenity = "parking" })
check("so does a bollard",
  parking_bollard.bollard == "true" and parking_bollard.amenity == nil, parking_bollard.amenity)
local parking_barrier = transform_node({ barrier = "cycle_barrier", motor_vehicle = "no", amenity = "parking" })
check("and a cycle barrier the remap makes a gate",
  parking_barrier.gate == "true" and parking_barrier.amenity == nil, parking_barrier.amenity)
local parking_only = transform_node({ amenity = "parking" })
check("a parking node with no barrier keeps its tag",
  parking_only.amenity == "parking", parking_only.amenity)

-- `rm:pci` (DC-PCI) is one more line of `derived_from`; read at upstream's output.
local _, pci_poor = transform_way({ highway = "residential", surface = "asphalt", ["rm:pci"] = "poor" })
check("rm:pci=poor reaches the graph as the compacted surface",
  pci_poor.surface == "compacted", pci_poor.surface)
check("and the derived tag is stripped", pci_poor["rm:pci"] == nil)
local _, pci_none = transform_way({ highway = "residential", surface = "asphalt" })
check("a street with no rm:pci keeps its surface", pci_none.surface == "asphalt", pci_none.surface)

-- `rm:hazard` (v0.10.0): a cobbled or railed street reaches the graph priced as LTS 4.
local _, hazard_way = transform_way({ highway = "residential", maxspeed = "25 mph",
  ["rm:stress_tier"] = "1", ["rm:hazard"] = "yes" })
local _, calm_way = transform_way({ highway = "residential", maxspeed = "25 mph", ["rm:stress_tier"] = "1" })
check("rm:hazard=yes reaches the graph with the stress penalty",
  hazard_way.bicycle == remap.STRESS_PENALTY_BICYCLE and calm_way.bicycle ~= remap.STRESS_PENALTY_BICYCLE,
  hazard_way.bicycle)
check("and the derived tag is stripped", hazard_way["rm:hazard"] == nil)

-- FOLLOWUP-SIGNAL-DERIVE, through the entry point: the remap's one permitted
-- node class write lands, and the mark that asked for it does not reach upstream.
local signalled = transform_node({ highway = "crossing", crossing = "traffic_signals" })
check("a signalised crossing node reaches upstream as a signal",
  signalled.highway == "traffic_signals", signalled.highway)
check("and the write is not refused as a forbidden one",
  signalled[remap.VIOLATION_TAG] == nil, signalled[remap.VIOLATION_TAG])
check("and bicycle access through it is unchanged", bike_allowed(signalled))
local marked = transform_node({ ["rm:crossing_signal"] = "yes" })
check("a node the rebuild marked reaches upstream as a signal",
  marked.highway == "traffic_signals" and marked["rm:crossing_signal"] == nil, marked.highway)
local agency_marked = transform_node({ highway = "crossing", crossing = "uncontrolled",
  ["rm:agency_signal"] = "yes" })
check("a crosswalk an agency lists as a HAWK reaches upstream as a signal",
  agency_marked.highway == "traffic_signals" and agency_marked["rm:agency_signal"] == nil,
  agency_marked.highway)
local refused = transform_node({ highway = "crossing", crossing = "traffic_signals", bicycle = "no" })
check("a crossing upstream reopens to bicycles keeps its class and its reopening",
  refused.highway == "crossing" and bike_allowed(refused), refused.highway)
logged = {}
io.stderr = { write = function(_, line) logged[#logged + 1] = line end }
real_remap_node = remap.remap_node
remap.remap_node = function() return { highway = "primary" } end
local wrong_class = transform_node({ name = "Junction" })
remap.remap_node = real_remap_node
io.stderr = real_stderr
check("any other class write on a node is still refused",
  wrong_class.highway == nil and wrong_class[remap.VIOLATION_TAG] ~= nil and #logged == 1)

-- A directional vehicle grant opens no more than a plain one (audit 2026-10-29): upstream
-- reads vehicle:forward for a bicycle's forward direction over plain bicycle, through its
-- bicycle table, which counts private, permit, residents and destination as grants.
for _, case in ipairs({
  { "a footway with vehicle:forward=private",
    { highway = "footway", ["vehicle:forward"] = "private" }, "false", nil },
  { "access=no with vehicle:backward=destination",
    { highway = "residential", access = "no", ["vehicle:backward"] = "destination" }, nil, "false" },
  { "bicycle=no with vehicle:forward=permit",
    { highway = "residential", bicycle = "no", ["vehicle:forward"] = "permit" }, "false", nil },
  { "bicycle=no with vehicle:backward=yes",
    { highway = "path", bicycle = "no", ["vehicle:backward"] = "yes" }, nil, "false" },
}) do
  local _, out = transform_way(case[2])
  check(case[1] .. " stays closed in that direction",
    out ~= nil and (case[3] == nil or out.bike_forward == case[3])
      and (case[4] == nil or out.bike_backward == case[4]),
    out and (tostring(out.bike_forward) .. "/" .. tostring(out.bike_backward)))
end
check("a public directional grant on a footway reads as a plain one does",
  bike_of({ highway = "footway", ["vehicle:forward"] = "yes" }):sub(1, 4) == "true",
  bike_of({ highway = "footway", ["vehicle:forward"] = "yes" }))
check("and a directional grant on a road open by its class stands",
  bike_of({ highway = "residential", ["vehicle:backward"] = "private" }) == "true/true",
  bike_of({ highway = "residential", ["vehicle:backward"] = "private" }))
check("a mapper's own bicycle:forward speaks over vehicle:forward",
  bike_of({ highway = "footway", ["vehicle:forward"] = "private", ["bicycle:forward"] = "yes" })
    :sub(1, 4) == "true",
  bike_of({ highway = "footway", ["vehicle:forward"] = "private", ["bicycle:forward"] = "yes" }))
-- The remap's table of upstream's bicycle grants is upstream's own.
for value, opens in pairs(bicycle) do
  check("UPSTREAM_BICYCLE_OPENS agrees with upstream on " .. value,
    (remap.UPSTREAM_BICYCLE_OPENS[value] == true) == (opens == "true"), value)
end
for value in pairs(remap.UPSTREAM_BICYCLE_OPENS) do
  check("UPSTREAM_BICYCLE_OPENS holds only upstream's values: " .. value, bicycle[value] == "true")
end
for value, opens in pairs(cycleway) do
  check("UPSTREAM_CYCLEWAY_OPENS agrees with upstream on " .. value,
    (remap.UPSTREAM_CYCLEWAY_OPENS[value] == true) == (opens == "true"), value)
end
for value in pairs(remap.UPSTREAM_CYCLEWAY_OPENS) do
  check("UPSTREAM_CYCLEWAY_OPENS holds only upstream's values: " .. value, cycleway[value] == "true")
end

-- A cemetery's ways (OWNER-DECISIONS 98): open, but destination-only, so a route may enter
-- only to reach a point inside; never a cut-through (audit 2026-10-29: untested before).
for _, tags in ipairs({
  { highway = "path", ["rm:cemetery"] = "yes", ["rm:trail_class"] = "yes" },
  { highway = "service", ["rm:cemetery"] = "yes", ["rm:stress_tier"] = "1" },
}) do
  local _, out = transform_way(tags)
  check("a cemetery " .. tags.highway .. " is open to bicycles",
    out.bike_forward == "true" and out.bike_backward == "true",
    tostring(out.bike_forward) .. "/" .. tostring(out.bike_backward))
  check("and destination-only", out.access == "destination" and out.private == "true",
    tostring(out.access) .. " " .. tostring(out.private))
  check("and the mark never reaches the tile build", out["rm:cemetery"] == nil)
end
do
-- A school's or hospital's own service road (the owner, 2026-11-26): destination-only the same way.
local _, school = transform_way({ highway = "service", ["rm:campus_grounds"] = "yes",
  ["rm:stress_tier"] = "1" })
check("a school's service road is open to bicycles",
  school.bike_forward == "true" and school.bike_backward == "true",
  tostring(school.bike_forward) .. "/" .. tostring(school.bike_backward))
check("and destination-only", school.access == "destination" and school.private == "true",
  tostring(school.access) .. " " .. tostring(school.private))
check("and the mark never reaches the tile build", school["rm:campus_grounds"] == nil)
local _, closed_school = transform_way({ highway = "service", access = "no",
  ["rm:campus_grounds"] = "yes", ["rm:stress_tier"] = "1" })
check("a school road its own access closes stays closed",
  closed_school.bike_forward == "false", tostring(closed_school.bike_forward))
end
local _, closed_cemetery = transform_way({ highway = "service", access = "no",
  ["rm:cemetery"] = "yes", ["rm:stress_tier"] = "1" })
check("a cemetery way its own access closes stays closed",
  closed_cemetery.bike_forward == "false", tostring(closed_cemetery.bike_forward))

-- The Zoo spur is opened only where it ends up destination-only.
for _, access in ipairs({ "no", "agricultural", "forestry" }) do
  local _, barred_spur = transform_way({ highway = "service", access = access,
    ["rm:destination_only"] = "zoo", ["rm:stress_tier"] = "1" })
  check("a Zoo spur on access=" .. access .. " is not opened",
    barred_spur.bike_forward == "false" and barred_spur.bike_backward == "false",
    tostring(barred_spur.bike_forward) .. "/" .. tostring(barred_spur.bike_backward))
end
for _, access in ipairs({ "yes", "private" }) do
  local _, spur = transform_way({ highway = "footway", access = access,
    ["rm:destination_only"] = "zoo" })
  check("a Zoo spur on access=" .. access .. " is opened, destination-only",
    spur.bike_forward == "true" and spur.private == "true",
    tostring(spur.bike_forward) .. " " .. tostring(spur.private))
end
-- The remap's table of upstream's destination-only access values is upstream's own.
for value, flag in pairs(private) do
  check("UPSTREAM_PRIVATE_ACCESS agrees with upstream on " .. value,
    (remap.UPSTREAM_PRIVATE_ACCESS[value] == true) == (flag == "true"), value)
end
for value in pairs(remap.UPSTREAM_PRIVATE_ACCESS) do
  check("UPSTREAM_PRIVATE_ACCESS holds only upstream's values: " .. value, private[value] == "true")
end

-- A conditional grant never reopens what the remap itself closed (audit 2026-10-29): a
-- bridge roadway the crossings fixture calls illegal stays closed both ways at every hour.
local _, illegal_bridge = transform_way({ highway = "primary", bridge = "yes", bicycle = "no",
  ["bicycle:conditional"] = "yes @ (Sa,Su)", ["rm:bridge_bicycle"] = "no",
  ["rm:stress_tier"] = "3" })
check("an illegal bridge's conditional grant opens neither direction",
  illegal_bridge.bike_forward == "false" and illegal_bridge.bike_backward == "false",
  tostring(illegal_bridge.bike_forward) .. "/" .. tostring(illegal_bridge.bike_backward))

-- ---------------------------------------------------------------------------
-- Hunt of 2026-11-08: tag shapes the graph read against the map (lua/routemaker_remap.lua).
-- ---------------------------------------------------------------------------

-- T2: a contraflow lane mapped the District's way stays open after the sharrow beside it is
-- taken off (before: bike_backward false), and with-flow lanes on both sides no longer open
-- the way against the traffic (before: bike_backward true).
;(function()
  local dc = { highway = "residential", oneway = "yes", ["cycleway:left"] = "lane",
    ["cycleway:left:oneway"] = "-1", ["cycleway:right"] = "shared_lane", ["rm:facility"] = "lane",
    ["rm:stress_tier"] = "2" }
  local _, dc_out = transform_way(dc)
  check("a DC contraflow lane is open against the traffic after the sharrow comes off",
    dc_out.bike_backward == "true" and dc_out.bike_forward == "true", dc_out.bike_backward)
  check("and its sharrow is gone", dc_out["cycleway:right"] == nil, dc_out["cycleway:right"])
  local _, one_side = transform_way({ highway = "residential", oneway = "yes",
    ["cycleway:left"] = "lane", ["cycleway:left:oneway"] = "-1", ["rm:facility"] = "lane" })
  check("a contraflow lane alone opens the reverse", one_side.bike_backward == "true",
    one_side.bike_backward)
  local _, reversed = transform_way({ highway = "residential", oneway = "-1",
    ["cycleway:right"] = "lane", ["cycleway:right:oneway"] = "yes", ["rm:facility"] = "lane" })
  check("on oneway=-1 a lane with the way's nodes is the contraflow one",
    reversed.bike_forward == "true" and reversed.bike_backward == "true",
    tostring(reversed.bike_forward) .. "/" .. tostring(reversed.bike_backward))
  local _, no_trail = transform_way({ highway = "residential", oneway = "yes",
    ["oneway:bicycle"] = "yes", ["cycleway:left"] = "lane", ["cycleway:left:oneway"] = "-1",
    ["rm:facility_neutral"] = "yes" })
  check("the no-trail graph's oneway:bicycle=yes keeps it closed", no_trail.bike_backward == "false",
    no_trail.bike_backward)
  local _, with_flow = transform_way({ highway = "secondary", oneway = "yes",
    ["cycleway:left"] = "lane", ["cycleway:left:oneway"] = "yes", ["cycleway:right"] = "lane",
    ["rm:facility"] = "lane", ["rm:stress_tier"] = "2" })
  check("with-flow lanes on both sides do not open the way against the traffic",
    with_flow.bike_backward == "false" and with_flow.bike_forward == "true", with_flow.bike_backward)
  -- A two-way cycle track on one side of a one-way rides both ways (review of e96cce84: the
  -- with-flow rule closed its reverse).
  local _, two_way_track = transform_way({ highway = "secondary", oneway = "yes",
    ["cycleway:left"] = "track", ["cycleway:left:oneway"] = "no", ["cycleway:right"] = "lane",
    ["rm:facility"] = "lane", ["rm:stress_tier"] = "2" })
  check("a two-way cycle track on a one-way stays open against the traffic",
    two_way_track.bike_backward == "true" and two_way_track.bike_forward == "true",
    two_way_track.bike_backward)
  local _, two_way_alone = transform_way({ highway = "residential", oneway = "yes",
    ["cycleway:left"] = "track", ["cycleway:left:oneway"] = "no", ["rm:facility"] = "protected" })
  check("and so does one alone on its side", two_way_alone.bike_backward == "true",
    two_way_alone.bike_backward)
  local _, two_way_no_trail = transform_way({ highway = "residential", oneway = "yes",
    ["oneway:bicycle"] = "yes", ["cycleway:left"] = "track", ["cycleway:left:oneway"] = "no",
    ["rm:facility_neutral"] = "yes" })
  check("but not on the no-trail graph", two_way_no_trail.bike_backward == "false",
    two_way_no_trail.bike_backward)
  local _, both = transform_way({ highway = "residential", oneway = "yes", ["cycleway:both"] = "lane",
    ["rm:facility"] = "lane" })
  check("nor does cycleway:both=lane on a one-way", both.bike_backward == "false", both.bike_backward)
  local _, two_way = transform_way({ highway = "residential", ["cycleway:both"] = "lane",
    ["rm:facility"] = "lane" })
  check("a two-way street with lanes both sides stays two-way",
    two_way.bike_backward == "true" and two_way.bike_forward == "true")
  for _, oneway in ipairs({ "1", "true", "-1" }) do
    local _, waived = transform_way({ highway = "residential", oneway = oneway, ["oneway:bicycle"] = "no" })
    check("oneway=" .. oneway .. " + oneway:bicycle=no opens both directions",
      waived.bike_forward == "true" and waived.bike_backward == "true",
      tostring(waived.bike_forward) .. "/" .. tostring(waived.bike_backward))
  end
  local _, closed = transform_way({ highway = "residential", oneway = "1", ["oneway:bicycle"] = "no",
    bicycle = "no" })
  check("oneway:bicycle=no never opens a way a bicycle may not ride",
    closed.bike_forward == "false" and closed.bike_backward == "false")
end)()

-- C1: a directional speed limit no longer undoes the graded LTS 4 speed (before: forward_speed
-- 56, backward_speed 48), nor 3.5's (before: 64).
;(function()
  local _, graded = transform_way({ highway = "primary", ["maxspeed:forward"] = "35 mph",
    ["maxspeed:backward"] = "30 mph", lanes = "4", ["rm:stress_tier"] = "4" })
  check("an LTS 4 road keeps its graded speed in both directions",
    tonumber(graded.forward_speed) == 140 and tonumber(graded.backward_speed) == 140,
    tostring(graded.forward_speed) .. "/" .. tostring(graded.backward_speed))
  local _, half = transform_way({ highway = "secondary", ["maxspeed:forward"] = "40 mph",
    ["rm:stress_tier"] = "3", ["rm:stress_half"] = "yes" })
  check("a 3.5 road keeps its half-step speed", tonumber(half.forward_speed) == 90, half.forward_speed)
  local _, fast = transform_way({ highway = "trunk", ["maxspeed:forward"] = "60 mph",
    ["rm:stress_tier"] = "3", ["rm:stress_half"] = "yes" })
  check("a faster directional speed is kept", tonumber(fast.forward_speed) == 97, fast.forward_speed)
end)()

-- T5: a signed sidepath mapped as a sidewalk is a footway in the graph (before: use 24, the
-- sidewalk, priced as a road), and so is a named trail's sidewalk stretch; a plain sidewalk
-- stays a sidewalk.
;(function()
  local _, sidepath = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "designated",
    ["rm:facility"] = "protected" })
  check("a signed sidepath is a footway in the graph", tonumber(sidepath.use) == 25, sidepath.use)
  check("priced as a path", tonumber(sidepath.cycle_lane_right) >= 1, sidepath.cycle_lane_right)
  local _, riverwalk = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "yes",
    name = "Anacostia Riverwalk Trail", ["rm:facility"] = "path" })
  check("a named trail's sidewalk stretch is a footway", tonumber(riverwalk.use) == 25, riverwalk.use)
  local _, segregated = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "yes",
    segregated = "yes" })
  check("a tagged sidepath is a segregated footway", tonumber(segregated.use) == 25
    and tonumber(segregated.cycle_lane_right) == 2, segregated.cycle_lane_right)
  local _, plain = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "yes" })
  check("a sidewalk a bicycle may merely use stays a sidewalk", tonumber(plain.use) == 24, plain.use)
  -- A sidewalk a bicycle may use beside a street closed to public driving (the Capitol
  -- grounds, 2026-11-22).
  local _, closed = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "yes",
    ["rm:no_public_traffic_sidewalk"] = "yes" })
  check("a closed street's sidewalk is a footway in the graph", tonumber(closed.use) == 25,
    closed.use)
  local _, untagged = transform_way({ highway = "footway", footway = "sidewalk",
    ["rm:no_public_traffic_sidewalk"] = "yes" })
  check("one no bicycle tag opens stays a sidewalk", tonumber(untagged.use) ~= 25, untagged.use)
  local _, barred = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "no",
    ["rm:no_public_traffic_sidewalk"] = "yes" })
  check("one closed to bicycles stays closed", barred.bike_forward == "false", barred.bike_forward)
end)()

-- A sidewalk a bicycle may use beside a calm road (the National Mall, 2026-12-10: the walks
-- beside Madison Drive carry bicycle=yes + segregated=no) is priced as a ridden sidewalk, not
-- a path (before: use 25, a shared path, below the 15 mph drive).
;(function()
  local mall = { highway = "footway", footway = "sidewalk", bicycle = "yes", segregated = "no" }
  local _, before = transform_way(mall)
  check("unmarked, a shared sidewalk is a path", tonumber(before.use) == 25, before.use)
  local _, calm = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "yes",
    segregated = "no", ["rm:calm_road_sidewalk"] = "yes" })
  check("beside a calm road it stays a sidewalk", tonumber(calm.use) == 24, calm.use)
  check("and stays open", calm.bike_forward == "true" and calm.bike_backward == "true",
    tostring(calm.bike_forward) .. "/" .. tostring(calm.bike_backward))
  local _, ridden = transform_way({ highway = "footway", footway = "sidewalk",
    ["rm:sidewalk"] = "yes" })
  check("at a ridden sidewalk's speed", calm.forward_speed == ridden.forward_speed,
    tostring(calm.forward_speed) .. " vs " .. tostring(ridden.forward_speed))
  local _, signed = transform_way({ highway = "footway", footway = "sidewalk",
    bicycle = "designated", ["rm:calm_road_sidewalk"] = "yes" })
  check("a signed side path stays a path", tonumber(signed.use) == 25, signed.use)
  local _, barred = transform_way({ highway = "footway", footway = "sidewalk", bicycle = "no",
    ["rm:calm_road_sidewalk"] = "yes" })
  check("one closed to bicycles stays closed", barred.bike_forward == "false", barred.bike_forward)
end)()

-- T8: a driveway a bicycle may not ride stays closed (before: upstream reopened it).
;(function()
  local _, driveway = transform_way({ highway = "service", service = "driveway", bicycle = "no" })
  check("a driveway tagged bicycle=no is closed both ways",
    driveway.bike_forward == "false" and driveway.bike_backward == "false",
    tostring(driveway.bike_forward) .. "/" .. tostring(driveway.bike_backward))
  local _, open_drive = transform_way({ highway = "service", service = "driveway" })
  check("an untagged driveway stays open", open_drive.bike_forward == "true")
end)()

-- Q4: a pedestrian street and a bridleway carry an explicit bicycle=no, so the country access
-- table cannot open them (before: no bicycle key, no bike_tag).
;(function()
  for _, tags in ipairs({ { highway = "pedestrian" }, { highway = "bridleway" },
      { highway = "bridleway", access = "no" } }) do
    local _, out = transform_way(tags)
    check("an untagged " .. tags.highway .. " is closed by a bicycle tag",
      out.bicycle == "no" and out.bike_forward == "false", out.bicycle)
  end
  local _, beach_drive = transform_way({ highway = "pedestrian", bicycle = "yes", motor_vehicle = "no" })
  check("a pedestrian street open to bicycles stays open", beach_drive.bike_forward == "true")
end)()

-- T6, A4: an easy rating on gravel no longer sets the surface (before: mtb:scale reached the
-- parser, which prices 0 as dirt and 1 as gravel).
;(function()
  local _, rated = transform_way({ highway = "path", surface = "fine_gravel", bicycle = "designated",
    ["mtb:scale"] = "1" })
  check("a designated gravel trail rated 1 reaches the parser as packed gravel",
    rated["mtb:scale"] == nil and rated.surface == "compacted", rated["mtb:scale"])
  local _, hard = transform_way({ highway = "path", surface = "gravel", ["mtb:scale"] = "3" })
  check("a hard rating on gravel stays", hard["mtb:scale"] == "3", hard["mtb:scale"])
  local _, dirt = transform_way({ highway = "path", surface = "dirt", ["mtb:scale"] = "1" })
  check("a rating on dirt stays", dirt["mtb:scale"] == "1", dirt["mtb:scale"])
end)()

-- Ferry review, 2026-12-19: upstream's ferry branch opened a boat that names no bicycle to
-- bicycles (`default_val = "true"`), a park's tour boat as much as a road ferry.
;(function()
  for _, tags in ipairs({ { route = "ferry" }, { route = "ferry", access = "private" },
      { route = "ferry", foot = "yes", motor_vehicle = "no" } }) do
    local _, out = transform_way(tags)
    check("a ferry that names no bicycle is closed to one",
      out.bike_forward == "false" and out.bike_backward == "false", out.bike_forward)
  end
  local _, jamestown = transform_way({ route = "ferry", bicycle = "yes", motor_vehicle = "yes",
    foot = "yes", duration = "00:20" })
  check("a ferry tagged bicycle=yes stays open both ways",
    jamestown.bike_forward == "true" and jamestown.bike_backward == "true", jamestown.bike_forward)
  check("and is still a ferry", jamestown.ferry == "true", jamestown.ferry)
  -- A car ferry that names no bicycle stays open (the owner, 2026-12-19): Merry Point's tags
  -- once motor_vehicle=yes is mapped.
  local _, car = transform_way({ route = "ferry", motor_vehicle = "yes", name = "Merry Point Ferry" })
  check("a car ferry that names no bicycle is open both ways",
    car.bike_forward == "true" and car.bike_backward == "true", car.bike_forward)
  local _, closed = transform_way({ route = "ferry", motor_vehicle = "yes", bicycle = "no" })
  check("a car ferry tagged bicycle=no is closed",
    closed.bike_forward == "false" and closed.bike_backward == "false", closed.bike_forward)
end)()

-- The "ATV trails" switch (the owner, 2026-12-24): an ATV trail the Mountain Bike graph keeps
-- open (`rm:atv`) is the graph's one toll edge, so the router's `exclude_tolls` keeps a ride
-- with the switch off off it; every other way, a real toll road included, is toll-free.
;(function()
  local _, atv = transform_way({ highway = "path", atv = "yes", motorcycle = "yes",
    ["rm:atv"] = "yes" })
  check("an ATV trail behind the switch is a toll edge", atv.toll == "true", atv.toll)
  check("and stays open to a bicycle", atv.bike_forward == "true", atv.bike_forward)
  check("rm:atv never reaches the tile build", atv["rm:atv"] == nil)
  local _, road = transform_way({ highway = "primary", toll = "yes" })
  check("a real toll road is toll-free here", road.toll == "false", road.toll)
  local _, ferry = transform_way({ route = "ferry", toll = "yes", bicycle = "yes" })
  check("so is a toll ferry", ferry.toll == "false", ferry.toll)
  local _, plain = transform_way({ highway = "path" })
  check("and a path with no rm:atv", plain.toll == "false", plain.toll)
end)()

io.write(string.format("%d checks, %d failures\n", checks, failures))
os.exit(failures == 0 and 0 or 1)
