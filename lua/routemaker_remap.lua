-- RouteMaker's derived-tag remap.
--
-- Valhalla's tile schema is fixed and unknown tags are dropped, so every derived
-- value that must influence routing has to be expressed through an attribute the
-- bicycle costing already reads. This module is the mapping, kept separate from
-- Valhalla's own graph.lua so that it can be unit tested and so that a Valhalla
-- upgrade is a rebase of their file rather than a merge of ours into it.
--
-- Two attributes are deliberately never written: `highway` and `maxspeed`.
-- They are not free fields. `highway` sets DirectedEdge::classification() and
-- use(), which decide the hierarchy level an edge lands on, whether shortcuts
-- are built over it, the road-class factor in bicycle costing, hierarchy-limit
-- pruning in bidirectional A*, and whether Odin emits a maneuver at all.
-- Downgrading a high-stress arterial so Beginner avoids it would also penalise
-- it for Mass Ride, which wants that roadway at maximum use_roads, demote it out
-- of the arterial hierarchy, and change the maneuver counts other invariants are
-- asserted on. One global remap cannot serve use_roads 0 and use_roads 1 through
-- the same field, so the stress signal travels by use_roads at layer 2 and
-- stress-weighted ranking at layer 4 instead.
--
-- One exception, and it is not this file's: the rebuild itself
-- (`pipeline.variants.with_speed_units`, review RL-5) rewrites a bare or upper-case
-- posted speed (`maxspeed=45`, `45 MPH`, and the `:forward`, `:backward` and
-- `:advisory` keys) to an explicit `45 mph` in every variant's extract before this
-- transform reads it. Upstream reads a bare number as km/h; the classifier, and the
-- sign, read it as mph. So the edge speed of such a way rises about 1.6 times, on
-- every graph, Mass Ride's no-trail graph included. The value is the way's own
-- surveyed number with its unit made explicit; this file still never writes
-- `maxspeed`, and `FORBIDDEN_KEYS` still refuses it here.

local M = {}

-- A tag this remap wants *removed* rather than rewritten. Lua tables cannot
-- carry a nil value, so a removal has to be signalled by a value the entry point
-- recognises. An earlier version wrote a `_clear_<key>` marker key instead,
-- which nothing consumed: the permissive access tag stayed, gate_cost stayed
-- inert on exactly the nodes it exists for, and the marker itself leaked into
-- Valhalla's tag table as a junk key. A unique table cannot collide with any
-- real tag value.
M.REMOVE = setmetatable({}, { __tostring = function() return "<remove>" end })

-- Reporting a rule violation from inside the transform.
--
-- `error()` does not halt a tile build. `LuaTagTransform::Transform` runs each
-- entry point under lua_pcall and, when the call fails, returns an *empty* tag
-- map for that element. So an element that trips an error() guard is not
-- refused, it is silently stripped of every tag and dropped out of the graph,
-- and the build reports success. Every guard here was written as error(), which
-- made each of them do the opposite of its comment: the border-control guard
-- exists to keep a state crossing passable and would have deleted the crossing
-- node instead.
--
-- A violation is therefore loud and leaves the element intact. The offending
-- change is not applied, a line goes to stderr under a fixed prefix that the
-- build-log check searches for, a sentinel tag is set on the element, and the
-- violation is appended here so an in-process harness can read it back.
--
-- The sentinel is deliberately a key Valhalla does not read: it cannot reach a
-- tile and cannot change routing, which is the point - it marks the element for
-- whoever is watching the transform without becoming a fact about the graph. It
-- sits outside the `rm:` namespace so the entry point does not strip it before
-- anything can see it.
M.VIOLATION_TAG = "rm_violation"
M.VIOLATION_LOG_PREFIX = "ROUTEMAKER-VIOLATION"
M.violations = {}

function M.record_violation(kv, reason)
  M.violations[#M.violations + 1] = reason
  if kv ~= nil then
    kv[M.VIOLATION_TAG] = reason
  end
  io.stderr:write(M.VIOLATION_LOG_PREFIX .. ": " .. reason .. "\n")
end

-- Access values that say no more than "the public may use this way".
--
-- An allowlist, not a deny list. Upstream's own `access` table maps six values
-- to false - no, agricultural, forestry, discouraged, emergency, psv - and six
-- more onto its private (destination-only) flag, and a deny list written from
-- memory catches `no` and misses the rest. Each of the six was checked through
-- the real transform; `no`, `agricultural`, `forestry` and `discouraged` are
-- dropped outright (filter 1) and `emergency` and `psv` arrive with bicycle
-- access already false.
M.PERMISSIVE_ACCESS = {
  yes = true,
  permissive = true,
  designated = true,
  official = true,
  public = true,
  allowed = true,
}

-- The keys that carry a way-level access statement this remap must not talk
-- over. `vehicle` belongs here and is easy to miss: OSM's `vehicle` includes
-- bicycles and upstream reads `vehicle=no` as barring them, so a cycleway write
-- flips that way from unroutable to routable exactly as `access=no` does.
M.ACCESS_KEYS = { "access", "vehicle", "bicycle", "bicycle:forward", "bicycle:backward" }

-- The values of `oneway` upstream's `oneway` table reads as one-way for motor
-- traffic, and the junctions it makes one-way whatever `oneway` says. The same
-- two lists as Python's `pipeline.variants.ONEWAY_VALUES` and
-- `ONEWAY_JUNCTIONS`; `reversible`, `alternating`, `no` and a way that says
-- nothing are two-way for this purpose.
M.MOTOR_ONEWAY = { yes = true, ["true"] = true, ["1"] = true, ["-1"] = true }
M.ONEWAY_JUNCTION = { roundabout = true, circular = true }

--- Whether a way is one-way for motor traffic, as upstream reads it.
function M.is_motor_oneway(tags)
  return M.MOTOR_ONEWAY[tags.oneway] or M.ONEWAY_JUNCTION[tags.junction] or false
end

-- What `pipeline.variants.close_contraflow` writes onto a one-way's
-- `bicycle:backward` on the no-trail graph: `none`, the value upstream's bicycle
-- table reads as false without mistaking it for a second direction. It closes
-- the direction against the traffic, which no rider on a one-way had by the
-- way's own class anyway, and says nothing about whether a bicycle may ride
-- the way with the traffic. So on a one-way it is not a restriction here:
-- read as one, a one-way tagged `bicycle:backward=yes` (a contraflow grant)
-- would turn restricted on the no-trail graph alone, and lose the stress
-- penalty and the lane removal that graph's rides are priced by.
M.CLOSED_REVERSE_BICYCLE = "none"

--- Whether a way's own tags leave bicycle access unrestricted.
function M.access_is_unrestricted(tags)
  for _, key in ipairs(M.ACCESS_KEYS) do
    local value = tags[key]
    if
      value ~= nil
      and not M.PERMISSIVE_ACCESS[value]
      and not (
        key == "bicycle:backward"
        and value == M.CLOSED_REVERSE_BICYCLE
        and M.is_motor_oneway(tags)
      )
    then
      return false
    end
  end
  return true
end

-- Whether the router keeps pricing ways as 3.5.1 did, ignoring `smoothness`
-- as a surface (see its use in `remap_way`).
M.SMOOTHNESS_SURFACE_IGNORED = true

-- Whether a way's own tags say it cannot be travelled at all. Upstream closes
-- every vehicle mode on both (`impassable=yes`, and from 3.6.0
-- `smoothness=impassable`, valhalla/valhalla#5023) by turning the class
-- default off, and then still reads any bicycle tag over that default - so a
-- write here that grants access (`use_sidepath`, `cycleway=track`, a bridge's
-- `bicycle=yes`) would open the way again. A mapper's own `bicycle=yes` on
-- such a way is theirs, and upstream honours it; this file adds none.
function M.physically_closed(tags)
  return tags.impassable == "yes" or tags.smoothness == "impassable"
end

-- How an access list reads here: a value with `;` in it is reduced to its most
-- restrictive part before anything else sees it. The keys are every one
-- upstream reads part by part for a bicycle (`any_in`, and the directional
-- `vehicle:*` fallback), `cycleway` and `bicycle_road` among them.
--
-- From 3.6.1 (valhalla/valhalla#5560) upstream reads `bicycle=no;yes`,
-- `access=private;no` and the like part by part and lets any part that grants
-- access win, so a list that contradicts itself became a way a bicycle may
-- ride. 3.5.1 read the whole string, found it in no table, and left the way
-- to its class. This project reads unclear access as closed, so the list
-- becomes `no` if any part is `no`, and otherwise its first part that is not
-- a plain grant (`private;yes` is `private`, `agricultural;forestry` is
-- `agricultural`). A list of grants alone (`yes;designated`) is left as it is:
-- every reading of it is open.
M.ACCESS_LIST_KEYS = {
  "access", "vehicle", "vehicle:forward", "vehicle:backward",
  "bicycle", "bicycle:forward", "bicycle:backward", "bicycle_road", "cycleway",
}

function M.most_restrictive(value)
  if type(value) ~= "string" or not value:find(";", 1, true) then return value end
  local first_limit
  for part in value:gmatch("[^;]+") do
    part = part:match("^%s*(.-)%s*$")
    if part == "no" then return "no" end
    if part ~= "" and first_limit == nil and not M.PERMISSIVE_ACCESS[part] then
      first_limit = part
    end
  end
  return first_limit or value
end

--- Reduce every access list on an element to its most restrictive part, in place.
function M.narrow_access_lists(kv)
  for _, key in ipairs(M.ACCESS_LIST_KEYS) do
    local value = kv[key]
    local narrowed = M.most_restrictive(value)
    if narrowed ~= value then kv[key] = narrowed end
  end
end

-- The four key forms a cycleway tag arrives in, and the same list Python's
-- `tags.CYCLEWAY_KEYS` holds. `cycleway` and `cycleway:both` speak for both
-- sides of the road, `cycleway:left` and `cycleway:right` for one side each.
M.CYCLEWAY_KEYS = { "cycleway", "cycleway:both", "cycleway:left", "cycleway:right" }

-- The precedence within one side, most specific first: the side key answers for
-- its side, `:both` for a side the side key leaves unsaid, and the bare key for
-- whatever is left. The same table as Python's `tags.CYCLEWAY_SIDE_KEYS`, which
-- the classifier reads, and `tests/test_lua_remap.py` holds the two together:
-- this file and the classifier have to agree about what a side says, or the
-- guard below and the tier it is guarding would be reading different roads.
M.CYCLEWAY_SIDE_KEYS = {
  left = { "cycleway:left", "cycleway:both", "cycleway" },
  right = { "cycleway:right", "cycleway:both", "cycleway" },
}

--- What one side of the road says about a cycleway, or nil if nothing does.
--
-- The value of the most specific key present, as Python's `_first` reads it:
-- an empty value is no value.
function M.cycleway_on_side(tags, side)
  for _, key in ipairs(M.CYCLEWAY_SIDE_KEYS[side]) do
    local value = tags[key]
    if value ~= nil and value ~= "" then return value end
  end
  return nil
end

--- Whether the way already says something about a cycleway on any side.
--
-- Presence, not value. A way tagged `cycleway:both=no` has been surveyed and
-- found to have none, and a way tagged `cycleway:left=lane` has a painted lane
-- on one side; writing `cycleway=track` over either is this file asserting a
-- separated track the mapper did not tag, and on the second it also overwrites
-- what they did tag. The guard read the bare `cycleway` key alone, so both of
-- those passed straight through it - and a one-sided lane is how most of the
-- District's network is written.
--
-- Read side by side, through the classifier's precedence, rather than key by
-- key: the question is whether either side of the road has been spoken for,
-- which is the question the classifier's side record answers before it scores
-- the way. The bare `cycleway=track` this file writes is, by the same
-- precedence, a statement about any side nobody has spoken for - so it may be
-- written only where neither side has been.
function M.declares_cycleway(tags)
  for _, side in ipairs({ "left", "right" }) do
    if M.cycleway_on_side(tags, side) ~= nil then return true end
  end
  return false
end

-- The way-level access statement the crossings fixture may not talk over. It is
-- `ACCESS_KEYS` minus the bicycle keys, and the difference between the two lists
-- is the whole of the fixture's authority; see `M.bridge_may_be_granted`.
M.WAY_ACCESS_KEYS = { "access", "vehicle" }

-- Classes where "the roadway is bike-legal" cannot be true whatever a fixture
-- row says. `trunk` is deliberately absent: US-1, US-50 and New York Avenue NE
-- are `trunk` here and are routinely bicycle-legal, which is the same call
-- `stress.MOTOR_ONLY` makes.
M.MOTOR_ONLY_HIGHWAY = { motorway = true, motorway_link = true }

-- The `vehicle` values upstream's table reads as a grant (its `vehicle` table
-- is its `motor_vehicle` table, lua/vendor/graph_upstream.lua).
M.VEHICLE_GRANTS = {
  yes = true, private = true, permissive = true, delivery = true, designated = true,
  destination = true, customers = true, official = true, public = true,
  restricted = true, allowed = true, permit = true, residents = true,
}

-- The `access` values upstream's table reads as false (see PERMISSIVE_ACCESS).
M.ACCESS_CLOSES = {
  no = true, agricultural = true, forestry = true, discouraged = true,
  emergency = true, psv = true,
}

-- The keys upstream reads for a bicycle before it falls back to `vehicle`.
M.BICYCLE_SPECIFIC_KEYS = {
  "bicycle", "bicycle:forward", "bicycle:backward", "cycleway", "bicycle_road", "cyclestreet",
}

--- Whether upstream would open this way to a bicycle on its `vehicle` tag
-- alone where this project keeps it closed (see the call in `remap_way`).
-- Read after `narrow_access_lists`, so a list still standing is grants alone.
function M.vehicle_reopens_for_bicycle(tags)
  local vehicle = tags.vehicle
  if vehicle == nil then return false end
  for _, key in ipairs(M.BICYCLE_SPECIFIC_KEYS) do
    if tags[key] ~= nil then return false end
  end
  local granted, public = false, true
  for part in vehicle:gmatch("[^;]+") do
    part = part:match("^%s*(.-)%s*$")
    if M.VEHICLE_GRANTS[part] then granted = true end
    if not M.PERMISSIVE_ACCESS[part] then public = false end
  end
  if not granted then return false end
  if M.MOTOR_ONLY_HIGHWAY[tags.highway] then return true end
  if public then return false end
  return not M.BICYCLE_BY_DEFAULT_HIGHWAY[tags.highway] or M.ACCESS_CLOSES[tags.access] == true
end

-- The `vehicle` values that close a way as the same `access` does (`ACCESS_CLOSES`) and that
-- upstream's `vehicle` table does not know. The same set as `trailaccess.REMAP_VEHICLE_CLOSES`.
M.VEHICLE_CLOSES = { emergency = true, psv = true }

--- Whether the way is kept to emergency or public service vehicles, and no tag upstream reads
-- for a bicycle before `vehicle` opens it. A value that opens nothing (`cycleway=no`) does not
-- count, and `bicycle:forward` / `bicycle:backward` still speak for their own direction.
function M.vehicle_closes_for_bicycle(tags)
  if not M.VEHICLE_CLOSES[tags.vehicle] then return false end
  for key, opens in pairs({
    bicycle = M.UPSTREAM_BICYCLE_OPENS, bicycle_road = M.UPSTREAM_BICYCLE_OPENS,
    cyclestreet = M.UPSTREAM_BICYCLE_OPENS, cycleway = M.UPSTREAM_CYCLEWAY_OPENS,
  }) do
    for part in (tags[key] or ""):gmatch("[^;]+") do
      if opens[part] then return false end
    end
  end
  return true
end

-- The `access` / `vehicle` values that keep the public off a way, though upstream neither
-- closes them nor reads them as destination-only (it knows no `military`, and reads
-- `restricted` as a plain grant).
M.CLOSED_TO_THE_PUBLIC = { military = true, restricted = true }

--- Whether a way is a motor-vehicle-only road (`motorroad=yes`) no bicycle tag opens. A
-- directional bicycle key still opens its own direction; `cycleway` says what is on the
-- road, not who may ride it, so it opens nothing.
function M.untagged_motorroad(tags, derived)
  return tags.motorroad == "yes" and tags.bicycle == nil and tags.bicycle_road ~= "yes"
    and tags.cyclestreet ~= "yes" and not derived.is_trail_class
end

--- The values upstream's own `bicycle` table reads as open (lua/vendor/graph_upstream.lua);
-- tests/lua/test_graph_entry.lua holds the two together through the real transform.
M.UPSTREAM_BICYCLE_OPENS = {
  yes = true, designated = true, use_sidepath = true, permissive = true, destination = true,
  dismount = true, lane = true, track = true, shared = true, shared_lane = true, sidepath = true,
  share_busway = true, allowed = true, private = true, official = true, permit = true,
  residents = true,
}

--- The values upstream's `cycleway` table reads as open, held to it by the same test.
M.UPSTREAM_CYCLEWAY_OPENS = {
  yes = true, designated = true, use_sidepath = true, permissive = true, destination = true,
  dismount = true, lane = true, track = true, shared = true, shared_lane = true, sidepath = true,
  share_busway = true, allowed = true, private = true, cyclestreet = true, crossing = true,
}

--- Whether a directional `vehicle:forward` / `vehicle:backward` value would open that
-- direction to a bicycle where this project keeps it closed. Upstream reads
-- `bicycle:<side>` and falls back to `vehicle:<side>` through its *bicycle* table, which
-- counts `private`, `permit`, `residents` and `destination` as grants, and writes that
-- direction over whatever plain `bicycle` said. `bicycle` is the way's bicycle value as
-- the remap leaves it (its own write, else OSM's). Where it closes, any grant reopens;
-- where nothing speaks, the rule is `vehicle_reopens_for_bicycle`'s for a plain `vehicle`.
function M.directional_vehicle_reopens(tags, value, bicycle)
  local granted = false
  for part in value:gmatch("[^;]+") do
    if M.VEHICLE_GRANTS[part:match("^%s*(.-)%s*$")] then granted = true end
  end
  if not granted then return false end
  if bicycle ~= nil then return not M.UPSTREAM_BICYCLE_OPENS[bicycle] end
  return M.vehicle_reopens_for_bicycle({
    highway = tags.highway, access = tags.access, vehicle = value,
  })
end

--- Whether the fixture's `roadway_bicycle_legal: true` may be written onto this way.
--
-- The write is a *widening* one, so it needs the guard the cycleway write has,
-- and it needs a different one, because the two writes answer to different
-- authorities.
--
-- What the fixture may override: an explicit `bicycle=no` on the roadway. PLAN
-- names this write as "bridge legality sets `bicycle=yes/no` per roadway or
-- sidepath way", and a row saying a bridge's roadway is legal is exactly a
-- reviewed correction to OSM's own `bicycle` tagging on that bridge - which is
-- the thing the fixture exists to carry, at the confidence its note states.
-- Refusing the override would leave the `yes` half of the write able to do
-- nothing at all: a bridge whose roadway OSM already leaves unrestricted needs
-- no row to be routable.
--
-- What it may not override: the way's own `access` or `vehicle` statement. A
-- crossing row is community knowledge about whether bicycles may use a roadway;
-- it is not a claim that a way tagged `access=no` or `access=private` is open to
-- the public, and `vehicle=no` bars bicycles under OSM semantics. Upstream
-- drops `access=no` outright (filter 1, no edge at all), so writing `bicycle=yes`
-- over it is the same widening the cycleway write was guarded against in round
-- 4 - a legal claim in the widening direction with no override row and no
-- review, bypassing the table the plan makes the sole audited path for an
-- access correction.
--
-- Nor a motor-only class. No row in the fixture claims a motorway roadway is
-- legal and none should; a row that did would be a fixture error, and this is
-- the one place it could turn into `bicycle=yes` on an interstate.
--
-- The `false` half needs no guard at all and gets none: it only ever narrows,
-- and a fixture that says a roadway is barred agreeing with tagging that
-- already bars it costs nothing.
function M.bridge_may_be_granted(tags)
  if M.MOTOR_ONLY_HIGHWAY[tags.highway] then return false end
  -- A legality row says whether the law lets a bicycle on; it says nothing
  -- about a deck the mapper calls impassable.
  if M.physically_closed(tags) then return false end

  -- `electric_bicycle` is deliberately *not* read here, and this file used to
  -- read it.
  --
  -- The e-bike variant is built by writing `bicycle=no` onto every way tagged
  -- `electric_bicycle=no` (`variants.inject_tags`), because Valhalla's bicycle
  -- costing is what reads the bicycle tag and there is no e-bike access mask to
  -- write to. That change is made in the extract; this transform then runs over
  -- the extract, sees a bridge whose roadway the fixture calls legal and whose
  -- `bicycle=no` looks exactly like OSM's own tagging on a barred bridge, and
  -- would override it back to `yes`, reverting the variant's whole decision on
  -- the one class of way this file is allowed to widen.
  --
  -- The protection is real and it belongs in the injection, not here. One Lua
  -- script serves all seven extracts - `mjolnir.graph_lua_name` is a single
  -- path in every build config - so a guard in this file cannot tell which
  -- variant is being parsed and has to decline the legality row on the standard
  -- and no-trail extracts too, where the row applies and nothing has written
  -- `bicycle=no`. `inject_tags` knows the variant, so it suppresses the
  -- bridge-legality tag on an `electric_bicycle=no` way for the EBIKE variant
  -- alone and leaves the other extracts carrying it. Declining the grant
  -- here as well would take the row away from the variants that are
  -- entitled to it, so this function stays silent about the key.
  for _, key in ipairs(M.WAY_ACCESS_KEYS) do
    local value = tags[key]
    if value ~= nil and not M.PERMISSIVE_ACCESS[value] then
      return false
    end
  end
  return true
end

-- Increasing roughness, matching Valhalla's surface enum ordering.
M.SURFACE_ORDER = {
  paved_smooth = 1, paved = 2, paved_rough = 3, compacted = 4,
  dirt = 5, gravel = 6, path = 7, impassable = 8,
}

-- The minimum ridable surface per bicycle_type (see below for when Valhalla refuses an
-- edge worse than this).
M.MIN_RIDABLE = { Road = 4, Hybrid = 5, Cross = 6, Mountain = 7 }

-- The strictest configured type's threshold. Used as a ceiling on roughness: a
-- reviewer penalty may not push a surface past it.
--
-- The reason is narrower than an earlier comment here claimed. Valhalla's hard
-- exclusion arms only when avoid_bad_surfaces is exactly 1.0; below that,
-- surface is a cost multiplier and nothing is refused outright. So this cap is
-- not usually the difference between a route and no route - it is what keeps a
-- penalty from making an edge disproportionately expensive, and what keeps it
-- safe for any preset that does arm the exclusion by setting the dial to its
-- maximum.
M.MAX_PENALISED_ROUGHNESS = M.MIN_RIDABLE.Road
M.REVIEWER_PENALTY_FLOOR = M.MAX_PENALISED_ROUGHNESS  -- retained name, see above

--- Cap a surface downgrade so it stays ridable under every configured type.
--
-- Two bounds, and the second is easy to omit. A penalty may not push a surface
-- past the strictest ridable threshold, and it may not *improve* one that is
-- already rougher than that threshold: clamping naively lifts a genuine gravel
-- road to compacted, which would quietly overwrite surveyed data with the cap
-- and make the rural references look better surfaced than they are.
--
-- `current` is the way's own OSM `surface` (nil when untagged) and `proposed`
-- a class name from SURFACE_ORDER. The result is an OSM `surface` value, or
-- `current` itself where the penalty changes nothing (nil: write nothing).
-- Both ends go through the parser's own reading (FOLLOWUP-VALHALLA-36-LEFTOVERS,
-- item 1): Valhalla reads `surface` by substring (src/mjolnir/pbfgraphparser.cc,
-- the `surface` handler at 3.9.1), so the class names themselves are not tags
-- it can read - `paved_rough` and `paved` contain "paved" and read as
-- paved_smooth, `path` and `impassable` match nothing and fall back to the
-- class default - and `asphalt` or `ground` were not in this table at all, so
-- a ground path read as `paved` here and a penalty could "improve" it.
function M.bounded_surface(current, proposed)
  local now = M.SURFACE_ORDER[M.valhalla_surface(current)] or M.SURFACE_ORDER.paved_smooth
  local want = M.SURFACE_ORDER[proposed] or now
  local ceiling = math.max(now, M.REVIEWER_PENALTY_FLOOR)
  local capped = math.min(math.max(want, now), ceiling)
  if capped == now then return current end
  for name, rank in pairs(M.SURFACE_ORDER) do
    if rank == capped then return M.SURFACE_TAG[name] end
  end
  return current
end

-- An OSM `surface` value the parser reads as each class, for the classes a
-- penalty can land on (at most the cap, `compacted`; a rougher class is only
-- ever the way's own, kept as it is).
M.SURFACE_TAG = {
  paved_smooth = "asphalt", paved = "paving_stones", paved_rough = "cobblestone",
  compacted = "compacted", dirt = "dirt", gravel = "gravel", path = "grass",
}

-- The parser's substring reading of `surface`, in its own order (pbfgraphparser.cc
-- at 3.9.1, the `surface` handler): the first list a value contains a word of
-- decides. nil where none matches, as the parser then uses the class default.
M.SURFACE_WORDS = {
  { "gravel", { "unpaved" } },
  { "paved_smooth", { "paved", "pavement", "asphalt", "concrete", "cement", "chipseal", "metal" } },
  { "paved", { "tartan", "pavingstone", "paving_stones", "sett", "grass_paver" } },
  { "paved_rough", { "cobblestone", "brick" } },
  { "compacted", { "compacted", "wood", "boardwalk" } },
  { "dirt", { "dirt", "natural", "earth", "ground", "mud", "clay", "laterite" } },
  { "gravel", { "gravel", "pebblestone", "sand" } },
  { "path", { "grass", "stepping_stones" } },
}

--- The surface class Valhalla's parser gives an OSM `surface` value, or nil.
function M.valhalla_surface(value)
  if type(value) ~= "string" then return nil end
  value = value:lower()
  for _, entry in ipairs(M.SURFACE_WORDS) do
    for _, word in ipairs(entry[2]) do
      if value:find(word, 1, true) then return entry[1] end
    end
  end
  return nil
end

--- Remap one way's tags. Returns a table of *changes* only.
-- What a way inside a cemetery is made (remap_way): destination-only.
M.CEMETERY_ACCESS = "destination"

-- The `access` values upstream reads as destination-only (its `private` table,
-- lua/vendor/graph_upstream.lua; tests/lua/test_graph_entry.lua holds the two equal).
M.UPSTREAM_PRIVATE_ACCESS = {
  private = true, destination = true, customers = true, delivery = true, permit = true,
  residents = true,
}

-- A parking aisle, driveway or drive-through that its own tags open to bicycles
-- is a link in the bicycle network, not a local-access road. Valhalla's parser
-- (3.6 to 3.9.1, `pbfgraphparser.cc`) makes every edge of those three uses
-- destination-only, and bicycle costing charges `destination_only_penalty` (600 s)
-- on entering one. So the Rhode Island Avenue Trolley Trail's only link past
-- Queensbury Rd in Riverdale Park, a 19 m aisle (way 967106155,
-- `service=parking_aisle` + `bicycle=yes`) to the East-West Highway underpass,
-- cost as much as 1.3 km of side streets, and routes left the trail there (owner
-- report, 2026-10-18). On such a way the service value is removed: it becomes the
-- service road it is, priced by `service_penalty`. Only where its own `access`
-- and `vehicle` leave it open, so a private lot's aisle keeps upstream's flag
-- (and a `motor_vehicle=private` one keeps it through upstream's own `private`).
--
-- And the same where the way carries no bicycle tag but the rebuild found it is where a
-- trail ends (`rm:aisle_link`, routemaker.aisle_links): the Rock Creek Trail starts in
-- the lot where Beach Drive crosses into Maryland, joined to the road only by two aisles
-- of about 60 ft, and a ride north stayed half a mile on the stretch open to cars beside
-- it (owner report, 2026-10-26).
M.BICYCLE_LINK_SERVICES = { parking_aisle = true, driveway = true, ["drive-through"] = true }
M.BICYCLE_LINK_GRANTS = { yes = true, designated = true, permissive = true }

function M.bicycle_link_service(tags)
  if tags.highway ~= "service" or not M.BICYCLE_LINK_SERVICES[tags.service] then
    return false
  end
  if not M.BICYCLE_LINK_GRANTS[tags.bicycle] then
    return false
  end
  for _, key in ipairs({ "access", "vehicle" }) do
    if tags[key] ~= nil and not M.PERMISSIVE_ACCESS[tags[key]] then
      return false
    end
  end
  return true
end

-- A way open to bicycles by its own tag whose motor traffic alone is private: the Mount
-- Vernon Trail runs 260 ft at Belle Haven Marina on a service road tagged
-- `motor_vehicle=private` + `bicycle=yes` (way 984055921). Upstream's parser
-- (lua/vendor/graph_upstream.lua, `kv["private"]`) reads `private` from `motor_vehicle`
-- and `motorcar` as well as `access` and `vehicle`, and its flag is the edge's
-- destination-only, which bicycle costing charges 600 s (`destination_only_penalty`) to
-- enter, whatever the bicycle tag says. So that link cost as much as 2 mi of trail, and
-- routes left the trail to cross the George Washington Parkway at grade at Tulane Dr (no
-- signal) and come back by side streets (owner report, 2026-11-08: "Why wouldn't we just
-- stay on the mount vernon trail? It's totally fine there."). On such a way the motor key
-- is written `no`: still closed to cars in the graph, a narrowing for them and never a
-- widening for anyone, and no longer destination-only for the bicycle the way admits.
-- Only where the way's own `access` and `vehicle` leave it open (those are a bicycle's
-- restriction too, and keep upstream's flag).
M.MOTOR_KEYS = { "motor_vehicle", "motorcar" }

-- Wider since the owner's rule of 2026-11-08 on what destination-only is for: "Destination
-- only should also include a stop, basically somewhere that there's a specific decision to
-- enter." Valhalla's charge stays where a bicycle enters to stop there - a business's lot, a
-- private drive, a gated complex's streets - and comes off the ways a bicycle passes along:
-- trails, sidewalks, and paths and service roads its tags leave open to it (the hunt of
-- 2026-11-08, H1 and T4: the sidewalk at the Pentagon reservation, way 345398651,
-- `access=private` + `bicycle=yes`; the service road between 17th St and Colorado Ave NW, way
-- 83423506, `access=private` + `bicycle=permissive`; the WB&A Trail's stretch of Bragers Road,
-- way 11507607, `access=private` + `bicycle=designated`; the gated Rock Creek park road, way
-- 274709114, `motor_vehicle=private` and no bicycle tag). Each such way cost a bicycle 600 s
-- to enter, as the marina did. So, besides the marina's case:
--
-- - A motor key that is private comes off (written `no`) wherever a bicycle is granted by its
--   own tag, whatever `access` or `vehicle` say, unless that is itself a private value on a way
--   a bicycle turns into to stop (below): `access=no` + `bicycle=yes` + `motor_vehicle=private`,
--   the usual gated trail, keeps cars out and is no longer destination-only. Only narrows.
-- - On a way a bicycle passes along (`M.passes_through`: `M.PASS_THROUGH_HIGHWAY`, or a way
--   signed `bicycle=designated`; never a lot's aisle, a driveway or a drive-through), a private `access` or `vehicle` is written `no` where a bicycle is
--   granted by its own tag: OSM's more specific key speaks for the bicycle, and `no` keeps
--   every other vehicle off (see `M.private_access_passed_through` for pedestrians).
-- - On a path, cycleway or (not a lot's, a drive's or a drive-through's) service road with no
--   bicycle tag at all, open to bicycles by its class and its own `access`, a private motor key
--   comes off too: OSM restricts motor traffic there and nothing else, which is what
--   `routemaker.stress` already reads (tests/test_motor_restriction.py). A street
--   (`motor_vehicle=destination` on a residential road, "local traffic only") keeps it: there
--   the owner's "stop" reading is the mapper's too.
M.PASS_THROUGH_HIGHWAY = {
  path = true, cycleway = true, footway = true, bridleway = true, pedestrian = true,
  track = true, service = true,
}
M.OPEN_BY_CLASS_PASS_THROUGH = { path = true, cycleway = true, service = true }

--- Whether a bicycle passes along this way rather than entering it to stop: a trail, a
-- sidewalk or a service road, or any way signed for bicycles (`bicycle=designated`, as the
-- WB&A Trail's stretch of Bragers Road is), but never a lot's aisle, a driveway or a
-- drive-through.
function M.passes_through(tags)
  return (M.PASS_THROUGH_HIGHWAY[tags.highway] == true or tags.bicycle == "designated")
    and not M.BICYCLE_LINK_SERVICES[tags.service or ""]
end

function M.private_to_motors_only(tags)
  local granted = M.BICYCLE_LINK_GRANTS[tags.bicycle]
  if not granted then
    -- No bicycle tag: only on a pass-through class open to bicycles by default.
    if tags.bicycle ~= nil or not M.OPEN_BY_CLASS_PASS_THROUGH[tags.highway]
      or not M.passes_through(tags) then
      return {}
    end
  end
  for _, key in ipairs({ "access", "vehicle" }) do
    local value = tags[key]
    if value ~= nil and not M.PERMISSIVE_ACCESS[value] then
      if not granted then return {} end
      -- A private `access` or `vehicle` keeps the flag where a bicycle enters to stop.
      if M.UPSTREAM_PRIVATE_ACCESS[value] and not M.passes_through(tags) then return {} end
    end
  end
  local keys = {}
  for _, key in ipairs(M.MOTOR_KEYS) do
    if M.UPSTREAM_PRIVATE_ACCESS[tags[key]] then
      keys[#keys + 1] = key
    end
  end
  return keys
end

--- The `access` and `vehicle` keys whose private value comes off a way a bicycle passes
-- along and is granted by its own tag (see above), written `no`.
function M.private_access_passed_through(tags)
  if not M.BICYCLE_LINK_GRANTS[tags.bicycle] or not M.passes_through(tags) then
    return {}
  end
  local keys = {}
  for _, key in ipairs(M.WAY_ACCESS_KEYS) do
    if M.UPSTREAM_PRIVATE_ACCESS[tags[key]] then
      keys[#keys + 1] = key
    end
  end
  return keys
end

--- Writes what clears a bicycle's way, or a barrier node a bicycle passes, of upstream's
-- `private` flag (the two functions above), into `out`. A private `access` written `no`
-- would also close the way or node to pedestrians where no `foot` key speaks, so `foot`
-- is given the value `access` had: still open on foot, as upstream read it, and no longer
-- flagged (the flag is the edge's, one for every mode, so it cannot be cleared for
-- bicycles alone). Returns whether it wrote anything.
function M.clear_private_for_bicycle(tags, out)
  local wrote = false
  for _, key in ipairs(M.private_access_passed_through(tags)) do
    if key == "access" and tags.foot == nil and out.foot == nil then
      out.foot = tags.access
    end
    out[key] = "no"
    wrote = true
  end
  for _, key in ipairs(M.private_to_motors_only(tags)) do
    out[key] = "no"
    wrote = true
  end
  return wrote
end

--- A parking aisle the rebuild names a trail's link (`rm:aisle_link`), whose own
-- `access` and `vehicle` leave it open.
function M.aisle_link(tags, derived)
  if not derived.aisle_link or tags.highway ~= "service" or tags.service ~= "parking_aisle" then
    return false
  end
  if tags.bicycle ~= nil then return false end
  for _, key in ipairs({ "access", "vehicle" }) do
    if tags[key] ~= nil and not M.PERMISSIVE_ACCESS[tags[key]] then
      return false
    end
  end
  return true
end

function M.remap_way(tags, derived)
  derived = derived or {}
  local out = {}

  -- Stress tier travels through the facility and comfort attributes the bicycle
  -- costing already reads, never through road class.
  -- Never on a trail-class way. Upstream's transform derives bike access from
  -- the cycleway tag, so writing cycleway=track onto a footway, a sidewalk or
  -- steps that carry no explicit bicycle tag turns bicycle access *on* for them.
  -- DC's sidewalk mapping is extensive, and it would put every preset on the
  -- pavement. Those ways already land on a cycleway or path use class and get
  -- upstream's accommodation factor, so the write gains nothing there anyway.
  --
  -- And never on a way whose own tags restrict access. This is the same
  -- mechanism as the trail-class case and it is the more serious half of it:
  -- upstream derives bicycle access from the cycleway tag, so writing
  -- cycleway=track onto a way tagged access=no takes it from dropped
  -- (filter=1, no edge at all) to routable in both directions. `classify()`
  -- rates a private farm track, a closed NPS service road and a gated living
  -- street LTS1 - correctly, it grades stress and not access - and the write
  -- then turned each of them into a legal claim in the widening direction, with
  -- no override row and no review, bypassing the table the plan makes the sole
  -- audited path for an access correction. That is the geometry the rural Group
  -- Ride references sit on.
  --
  -- The guard is wider than the ways that demonstrably flip today. A way tagged
  -- access=private, destination, customers, permit or residents keeps its
  -- bicycle access under upstream's tables but arrives marked private,
  -- destination-only; writing "there is a separated cycle track here" onto it
  -- asserts provision the tagging denies. The write only ever carried a comfort
  -- signal that use_roads at layer 2 and stress-weighted ranking at layer 4
  -- carry anyway, so declining it on a restricted way costs nothing that
  -- matters and removes a whole class of this failure rather than one instance.
  --
  -- Superseded, 2026-09-27. Stress used to reach the graph as `cycleway=track`
  -- on every tier-1 roadway, which priced a quiet residential street exactly as
  -- a protected cycle track and below an off-road trail, and priced tiers 3 and
  -- 4 no differently from tier 2. The owner's order (`routemaker.facility`)
  -- puts ordinary streets last whatever their stress, and asks for a slider
  -- that runs from the fastest legal route to "low stress routes are used
  -- unless there's no other option". So the signal now travels two separate
  -- ways: the facility class (`M.apply_facility`), and the stress penalty below
  -- (`M.STRESS_PENALTY_TIER`), whose weight is the request's `use_roads`.
  --
  -- The cautions above still bind both: neither writes a cycleway key onto a
  -- trail-class way, and neither widens access.
  M.apply_facility(tags, derived, out)
  -- On the no-trail variant the neutral rewrite has already removed the
  -- value, so the split finds nothing to copy there.
  M.split_both(tags, out)
  -- A two-way lane or track on one side of a two-way road prices both directions.
  M.split_two_way_side(tags, out)

  -- From 3.6.0 upstream's parser prices `smoothness` as a surface where no
  -- `surface` or `tracktype` tag says (valhalla/valhalla#4949): excellent and
  -- good as paved_smooth, intermediate as paved_rough (the cobblestone class),
  -- bad as compacted, very_bad as dirt, horrible as gravel, very_horrible as
  -- path. 3.5.1 ignored it, and OWNER-DECISIONS 440 counts only cobblestone as
  -- paved but rough. Until the owner decides to take it
  -- (FOLLOWUP-SMOOTHNESS-SURFACE), the tag comes off such a way so it is priced
  -- as before. `impassable` stays: it closes the way (M.physically_closed).
  if M.SMOOTHNESS_SURFACE_IGNORED and tags.smoothness ~= nil and tags.smoothness ~= "impassable"
    and tags.surface == nil and tags.tracktype == nil
  then
    out.smoothness = M.REMOVE
  end

  -- A hard surface Valhalla would price rough reaches the graph as paved
  -- (OWNER-DECISIONS 440, `M.GRAPH_SURFACE`).
  local graph_surface = M.GRAPH_SURFACE[tags.surface or ""]
  if graph_surface then
    out.surface = graph_surface
  end

  -- Gravel reaches the graph as packed gravel (`M.PACKED_GRAVEL`).
  if M.is_packed_gravel(tags) then
    out.surface = "compacted"
  end

  -- DDOT's Pavement Condition Index on a District street (DC-PCI, `rm:pci`;
  -- `routemaker.pavement` decides where it applies and the band). The owner,
  -- 2026-10-11: "DC score in most cases takes priority over OSM data", so the
  -- band is the way's smoothness reading: OSM's `smoothness` comes off, and a
  -- fair or poor street reaches the graph as the surface class upstream gives
  -- the matching smoothness (valhalla/valhalla#4949: intermediate as
  -- paved_rough, bad as compacted), written as the OSM value the parser
  -- reads that way (`M.PCI_SURFACE`). Only on a paved street or one with no
  -- surface tag, so it never makes a rougher surface look better.
  if derived.pci and not derived.is_trail_class then
    if tags.smoothness ~= nil and tags.smoothness ~= "impassable" then
      out.smoothness = M.REMOVE
    end
    local want = M.PCI_SURFACE[derived.pci]
    if want and (tags.surface == nil or M.is_paved(tags)) then
      out.surface = want
    end
  end

  if derived.reviewer_surface_penalty then
    -- Packed gravel is already the roughest a penalty may make a way (the cap,
    -- `compacted`), so a penalty on one leaves it there, as the road panel says.
    local current = M.is_packed_gravel(tags) and "compacted" or tags.surface
    local penalised = M.bounded_surface(current, derived.reviewer_surface_penalty)
    if penalised ~= nil then out.surface = penalised end
  end

  -- The road-bike graph (`rm:rough_unpaved`, `pipeline.variants.Variant.PAVED`): gravel, fine
  -- gravel and compacted reach it as gravel, the class Valhalla's road bicycle prices steeply,
  -- whatever the lines above wrote (`M.ROUGH_UNPAVED`).
  if derived.rough_unpaved and M.ROUGH_UNPAVED[tags.surface or ""] then
    out.surface = "gravel"
  end

  -- A `vehicle` grant opens no more to a bicycle than it did under 3.5.1.
  -- From 3.6.2 upstream reads `vehicle` for bicycles when nothing bicycle-
  -- specific speaks (valhalla/valhalla#5802), and its table counts
  -- `private`, `delivery`, `destination`, `customers`, `restricted`, `permit`
  -- and `residents` as grants. So `access=no` + `vehicle=delivery`, a footway
  -- tagged `vehicle=permit` and a motorway tagged `vehicle=yes` all became
  -- ways a bicycle may ride. Under OSM's hierarchy a bicycle is a vehicle, so a
  -- public grant (`yes`, `designated`, ...) on a trail-class way is taken as
  -- meant; a restricted one is unclear, and is closed wherever the class or
  -- `access` would have closed the way. A motorway is closed on any grant: a
  -- mapper who means bicycles on an interstate says `bicycle=yes`, which is
  -- left to speak for itself. Only narrows.
  if M.vehicle_reopens_for_bicycle(tags) or M.vehicle_closes_for_bicycle(tags) then
    out.bicycle = "no"
  end

  -- Bridge legality is per roadway or sidepath way, from the crossings fixture
  -- rather than from the midpoint heuristic.
  --
  -- The two halves are not symmetric and were written as though they were. `no`
  -- only narrows and is always written. `yes` widens - it is the same class of
  -- write as `cycleway=track` above, and on a way tagged `access=no` upstream
  -- takes it from dropped to routable - so it goes through
  -- `bridge_may_be_granted`, which lets the fixture override an explicit
  -- `bicycle=no` on the roadway (that is what a legality row *is*) but never an
  -- `access` or `vehicle` restriction, and never on a motor-only class.
  if derived.bridge_bicycle_legal == false then
    out.bicycle = "no"
  elseif derived.bridge_bicycle_legal and M.bridge_may_be_granted(tags) then
    out.bicycle = "yes"
  end

  -- A way bicycles may not ride: a sidewalk in the District's Central Business
  -- District on any ride type (OWNER-DECISIONS 104; `routemaker.cbd` decides which,
  -- and never a way signed bicycle=designated or a road), or mountain-bike
  -- singletrack on every graph but Mountain Bike's, which opens it (OWNER-DECISIONS
  -- 111; `routemaker.singletrack`).
  -- Only narrows. Singletrack is closed rather than charged: upstream sets a
  -- trail's use from its highway class and ignores `service` there, so the
  -- tier-5 entry charge cannot reach it, and `highway` may not be rewritten.
  --
  -- `bicycle=no` alone does not close every way. Upstream lets a directional
  -- key decide its own direction over plain `bicycle`, so the directions are
  -- closed too, last, below (`M.close_both_directions`). And a way that carries
  -- a mountain-bike rating, as nearly every singletrack way does, is reopened
  -- by Valhalla's C++ parser after the transform: lua/graph.lua strips the
  -- ratings from whatever upstream's transform leaves closed
  -- (`M.strip_ratings_if_closed`).
  if derived.no_bicycle then
    out.bicycle = "no"
  end

  -- A motor-vehicle-only road, unless a bicycle tag or a write above opens it. Before the
  -- stress penalty, whose value upstream reads as a bicycle tag: with one, Valhalla skips its own
  -- closing of `motorroad=yes` (countryaccess.cc, `GetAccess`), which reaches only primary and up.
  local motorroad_closed = out.bicycle == nil and M.untagged_motorroad(tags, derived)
  if motorroad_closed then
    out.bicycle = "no"
  end

  -- A known hazard (`rm:hazard`; v0.10.0, pipeline.hazard_layer): cobblestones or rails
  -- in the road. The owner, 2026-10-19: "Roads with hazards like this should get a major
  -- penalty." From here on the way is priced as LTS 4 (`M.hazard_priced`): the stress
  -- penalty and the graded marks below, so a route takes it only where the way round is
  -- as bad. Its rating, what the map and the road panel show, is unchanged.
  derived = M.hazard_priced(derived)

  -- OSM's own `bicycle=use_sidepath` never opens a road something else closes (review
  -- RL-1): upstream reads it as "true" over a motorway's class default, `motorroad=yes`
  -- and a closing `access` or `vehicle`, so there it is written as `no`, as
  -- `routemaker.facility.is_use_sidepath_road` and `map_class` read it. A write above
  -- (a bridge legality) is an explicit grant and stands; so do directional keys.
  if
    out.bicycle == nil
    and tags.bicycle == M.STRESS_PENALTY_BICYCLE
    and (
      M.MOTOR_ONLY_HIGHWAY[tags.highway]
      or tags.motorroad == "yes"
      or M.USE_SIDEPATH_CLOSING_ACCESS[tags.access]
      or M.USE_SIDEPATH_CLOSING_ACCESS[tags.vehicle]
    )
  then
    out.bicycle = "no"
  end

  -- OSM's own `bicycle=use_sidepath` (review RL-1): legal, and rated Avoid only where a
  -- side path is mapped beside the road (`routemaker.facility.use_sidepath_paths`); with
  -- none the road is rated on its own merits. Upstream prices the tag as the stress
  -- penalty below whatever the tier, so below the penalty's tier it is written as plain
  -- access, and the road costs what its tier says (as `routemaker.calm` reads it).
  if
    out.bicycle == nil
    and tags.bicycle == M.STRESS_PENALTY_BICYCLE
    and derived.stress_tier ~= nil
    and derived.stress_tier < M.STRESS_PENALTY_TIER
    and not derived.is_trail_class
  then
    out.bicycle = "yes"
  end

  -- The stress penalty: `bicycle=use_sidepath` on every way the classifier or
  -- a curated override rates tier 3 or more (never a trail-class way).
  -- Upstream's transform reads `use_sidepath` as bicycle access in both
  -- directions, exactly as `yes`, and Valhalla adds `3 * (1 - use_roads)` to
  -- the accommodation factor of such an edge (sif/bicyclecost.cc,
  -- `sidepath_factor_`) without changing its speed: a cost, not a bar, and no
  -- change to a route's reported duration. The request's `use_roads` - the
  -- stress slider - scales it from nothing at the fastest-legal end to "unless
  -- there's no other option" at the other, so one graph serves every position.
  -- `use_sidepath` is used here only for its cost; its OSM meaning, a
  -- compulsory sidepath, is not claimed, and nothing user-facing reads it.
  --
  -- It replaced the crossings fixture's ordinary-ride penalty (retired by the
  -- owner, 2026-09-27: "Retire it (Recommended)"), which wrote the same tag on
  -- the 11th Street local span and its south landing for the owner's "Steer to
  -- the path" of 2026-09-26 ("Keep it legal but add a penalty on that roadway
  -- for ordinary rides so the Riverwalk wins when it's close in length."); those
  -- ways are now curated LTS 4 (fixtures/overrides/2026-09-27-owner-stress.json)
  -- and so carry it by their tier.
  --
  -- Only where the way is already open to a bicycle, because `use_sidepath`
  -- grants access like `yes` and so must never be written over a refusal: not
  -- over `bicycle=no` (OSM's own, the e-bike variant's bar, a mass-ride-only
  -- roadway's bar, or a legality of false above), nor over a value that says
  -- more than "may ride" (`dismount`, `destination`, ...). On a way with no
  -- bicycle tag, only where nothing else restricts it *and* its road class
  -- admits a bicycle by default: upstream reads `use_sidepath` as "true" over
  -- the class default, so on an untagged motorway, footway or platform it
  -- would open a way the class keeps closed. Nor on an untagged
  -- `impassable=yes` way of an open class: upstream closes every mode there,
  -- and then reads `use_sidepath` as "true" all the same.
  --
  -- OSM's own alleys pay it too, whatever their tier (OWNER-DECISIONS 100 and
  -- 110: "Alley cut throughs should only be used if the roads are very
  -- problematic nearby", then "Stronger"): an alley is priced like an LTS 3
  -- street, so a route takes one only where the way round is LTS 4 or worse.
  -- Its stress tier - what the map shows - is unchanged, and it is not graded.
  if
    derived.stress_tier ~= nil
    and (derived.stress_tier >= M.STRESS_PENALTY_TIER or M.is_real_alley(tags))
    and not derived.is_trail_class
  then
    if M.may_penalise(tags, out.bicycle or tags.bicycle) then
      out.bicycle = M.STRESS_PENALTY_BICYCLE
    end
  end

  -- A winding trail on the road-bike graph (`rm:winding`, `routemaker.winding`): the same
  -- penalty, so a road bike rides round Sligo Creek Trail's bends as it would round an LTS 3
  -- street (the owner, 2026-11-02: road bikes "stay away from trails with lots of direction
  -- changes"). Only where the trail is open to a bicycle, as above.
  if derived.winding and derived.is_trail_class
    and M.may_penalise(tags, out.bicycle or tags.bicycle)
  then
    out.bicycle = M.STRESS_PENALTY_BICYCLE
  end

  -- Graded (the owner, 2026-09-28: "Yes, grade them (Recommended)" - "LTS 4
  -- penalised more than LTS 3 at every slider position" - and "I'd probably
  -- want LTS 4 to be twice the stress level of LTS 3 at least."). A way's
  -- stress level is the cost its tier adds per metre over the same edge with
  -- no tier, as a multiple of the time cost (docs/DEVELOPMENT.md, "Graded
  -- stress"). With the penalty above alone the two tiers add the same, so a
  -- slider move could swap a tier-3 street for a shorter tier-4 one.
  --
  -- Valhalla's bicycle costing (3.5.1 to 3.9.1) has no per-tier weight; what it prices
  -- per edge is fixed by the edge (sif/bicyclecost.cc): the roadway stress
  -- grows with the lane count (`0.05 * road_factor` a lane) and is multiplied
  -- by a speed penalty that rises with the edge's speed, and both are then
  -- multiplied by the accommodation factor the `use_sidepath` penalty lifts.
  -- So LTS 4 and up are given the graph's top speed and lane count - speed
  -- `maxspeed:practical` 140 (kMaxOSMSpeed), 15 lanes each way
  -- (kMaxLaneCount) - which lifts their added cost to at least twice LTS 3's
  -- at every slider position above 0 on roads posted up to 50 mph (the table
  -- in docs/DEVELOPMENT.md; faster tier-4 roads come to 1.75 or more). Only the
  -- cost moves: a bicycle's time comes from its own speed, not the edge's, and
  -- access from the bicycle keys. Only where the stress penalty holds (the
  -- way is open to a bicycle), never on a trail-class way, and not on the
  -- no-trail variant: Mass Ride's slider is locked at 0 and a mass ride takes
  -- the big roads by design.
  if
    derived.stress_tier ~= nil
    and derived.stress_tier >= M.GRADED_TIER
    and not derived.is_trail_class
    and not derived.facility_neutral
    and (out.bicycle or tags.bicycle) == M.STRESS_PENALTY_BICYCLE
  then
    out["maxspeed:practical"] = M.GRADED_SPEED
    out["lanes:forward"] = M.GRADED_LANES
    out["lanes:backward"] = M.GRADED_LANES
  end

  -- Half steps (OWNER-DECISIONS 441i-441l, 461a; `rm:stress_half`, phase 3 of
  -- the half-step editor). A half step's cost is the midpoint of its two levels'
  -- (461a), which Valhalla's bicycle costing cannot be told directly, so each is
  -- carried by the same marks as the levels around it, at an intermediate value
  -- (`M.half_step_marks`; the figures, modelled from sif/bicyclecost.cc 3.5.1,
  -- are in docs/stress/stress-number.md section 3):
  --
  -- - 3.5 (tier 3 plus a half): the LTS 3 penalty above, and a practical speed
  --   and lane count between the road's own and LTS 4's top marks. Its added
  --   cost comes to 0.89-1.14 of the midpoint between LTS 3 and LTS 4 on the
  --   modelled roads at every slider position.
  -- - 2.5 (tier 2 plus a half): no `use_sidepath` (that is LTS 3's whole
  --   penalty), only a lane count. That lands at about a quarter of the way from
  --   LTS 2 to LTS 3 (0.4-0.5 of the midpoint) and never above LTS 3 at any slider
  --   position: the closest the graph comes without a costing fork, and on the
  --   side that keeps every level's order. RouteMaker's own ranking adds the
  --   exact midpoint (core.refine).
  -- - 1.5 adds nothing: LTS 1 and 2 cost the same in the graph.
  -- - 4.5 is priced as LTS 4 (the graded marks above), and never as Avoid
  --   (441k): no alley mark, so no entry charge (the default taken 2026-10-10,
  --   owner to confirm).
  --
  -- Only under the same conditions as the marks it borrows: a road open to a
  -- bicycle, not a trail-class way, and not a facility-neutral one.
  local half = M.half_step_marks(tags, derived, out)
  for key, value in pairs(half) do
    out[key] = value
  end

  -- "Legal but avoid" (stress tier 5; the owner, 2026-09-27: "Maybe make a
  -- 5th category for legal but to be avoided"), charged only there (the
  -- owner's "Only tier-5 roads (Recommended)": "Rework it so only 'legal but
  -- avoid' roads pay the penalty; local-access streets stay normal."). On top
  -- of the stress penalty above, which Mass Ride's use_roads of 1.0 weighs at
  -- nothing, the roadway is given upstream's alley use (`service=alley`, which
  -- upstream reads onto `use` whatever the road class): Valhalla charges
  -- `alley_penalty` (core.presets.AVOID_ENTRY_PENALTY_S) each time a route
  -- enters an alley from something that is not one - cost only, no time, on
  -- every preset, and the edge stays routable. Nothing else in bicycle costing
  -- reads the alley use, and the road keeps its class. Bicycle costing reads
  -- no toll (it disables toll booth costs) and destination-only is shared with
  -- OSM's own local-access ways, which is why neither is the mechanism.
  --
  -- Only where the way is open to a bicycle and says nothing about service
  -- already. OSM's own alleys (`highway=service` + `service=alley`) would pay the
  -- same charge, so on them the service value is removed: they become the
  -- service roads they are, priced by `service_penalty` (Valhalla's 15 s) in
  -- place of `alley_penalty` (its 5 s).
  if
    derived.stress_tier == M.AVOID_TIER
    and not derived.is_trail_class
    and tags.highway ~= "service"
    and tags.service == nil
    and out.bicycle ~= "no"
    and (tags.bicycle == M.STRESS_PENALTY_BICYCLE or M.may_penalise(tags, tags.bicycle))
  then
    out.service = M.AVOID_SERVICE
  elseif tags.service == M.AVOID_SERVICE and tags.highway == "service" then
    out.service = M.REMOVE
  elseif M.bicycle_link_service(tags) or M.aisle_link(tags, derived) then
    out.service = M.REMOVE
  end

  if derived.lit ~= nil then
    out.lit = derived.lit and "yes" or "no"
  end

  -- Never over a closure the remap itself wrote above (a bridge the crossings fixture
  -- calls illegal, a restricted vehicle grant, a closing use_sidepath): the conditional is
  -- weighed against OSM's own bicycle value, which upstream would then read the
  -- direction's grant over (audit 2026-10-29).
  if out.bicycle ~= "no" then
    for key, value in pairs(M.remap_conditional_access(tags)) do
      out[key] = value
    end
  end

  -- A way inside a cemetery (`rm:cemetery`, pipeline.restricted_areas): no
  -- through-route, only a trip that starts or ends inside. The owner,
  -- 2026-09-29: "I don't want to encourage a cemetary cut through as it's
  -- disrespectful." (OWNER-DECISIONS 98). `access=destination` is upstream's
  -- destination-only (its `private` flag), so a route may enter only to reach
  -- a point inside. Written only where the way's own `access` leaves it open:
  -- a stricter statement (no, private) stays as it is, and a narrowing is
  -- never a widening.
  -- A school's or a hospital's own service road (`rm:campus_grounds`,
  -- pipeline.restricted_areas `campus_ways`) the same way: the owner, 2026-11-26, "Allow
  -- with a destination, stop, or via" and "cutting through school grounds feels weird as
  -- an adult if you don't have a reason to go there", then "some hospitals too".
  if (derived.cemetery or derived.campus_grounds)
    and (tags.access == nil or M.PERMISSIVE_ACCESS[tags.access]) then
    out.access = M.CEMETERY_ACCESS
  end

  -- A military or restricted way no bicycle tag speaks for: destination-only, as upstream
  -- makes a private one, so no route cuts through it but one may end there (the owner,
  -- 2026-10-29, of roads not open to the public: "It would only be routed to if there's a
  -- destination that would use those roads"; `core.routing.NOT_PUBLIC_REASONS`).
  if tags.bicycle == nil
    and (M.CLOSED_TO_THE_PUBLIC[tags.access]
      or (M.CLOSED_TO_THE_PUBLIC[tags.vehicle]
        and (tags.access == nil or M.PERMISSIVE_ACCESS[tags.access]))) then
    out.access = M.CEMETERY_ACCESS
  end

  -- The Zoo's access spur (`rm:destination_only`, routemaker.zoo; OWNER-DECISIONS
  -- 291(4)): open to a bicycle, but only to reach a point on or beside it. Like a
  -- cemetery's ways, `access=destination` is upstream's destination-only, so a
  -- route may enter only to end there; and `bicycle=destination` opens the
  -- footways and sidewalks the spur runs over, which upstream closes by class
  -- (or by `bicycle=no`). The spur, the walk links (station footways and short informal
  -- connectors) and the ridden sidewalks below are the only places this remap widens a
  -- bicycle tag, and only for the ways the rebuild names.
  -- The spur is opened only where it ends up destination-only: an open `access` (written
  -- `destination` here) or one upstream already reads as destination-only. Over any other
  -- (`no`, `agricultural`, ...) a bicycle grant would carry no destination-only flag
  -- (upstream reads it from `access` and `vehicle`), so it is left closed (audit 2026-10-29).
  local spur_access_open = tags.access == nil or M.PERMISSIVE_ACCESS[tags.access]
  if derived.destination_only
    and (spur_access_open or M.UPSTREAM_PRIVATE_ACCESS[tags.access]) then
    if spur_access_open then
      out.access = M.CEMETERY_ACCESS
    end
    out.bicycle = "destination"
  end

  -- A bicycle's way private to motor traffic alone, or a way a bicycle passes along that its
  -- own tag grants it, is not destination-only for the bicycle (M.private_to_motors_only,
  -- M.private_access_passed_through). Not where the remap itself closed it or made it
  -- destination-only above (a cemetery, the Zoo's spur).
  if out.bicycle ~= "no" and out.access == nil and not derived.no_bicycle then
    M.clear_private_for_bicycle(tags, out)
  end

  -- A footway into a rail station (`rm:walk_link`, routemaker.station_links; the owner,
  -- 2026-10-20, "Yes, walk your bike"), or a short informal connector a link walks
  -- (routemaker.sidewalks, the owner, 2026-10-23): open at a walk, as OSM's own short
  -- `bicycle=dismount` connectors are (OWNER-DECISIONS 291(5)). Upstream closes a
  -- footway with no bicycle tag by its class; walking a bicycle is walking, so this
  -- widens nothing a pedestrian may not do. Only where no bicycle tag speaks and no
  -- closure reason stands. Before the ridden sidewalks, so a station's stays walked.
  if derived.walk_link and tags.bicycle == nil and out.bicycle == nil and not derived.no_bicycle then
    out.bicycle = "dismount"
  end

  -- A walkway at a rail platform that `bicycle=yes` opens (`rm:platform_walk`,
  -- routemaker.station_links.platform_walks; the owner, 2026-10-27: "For some strange
  -- reason the handicap ramp at the Kensington rail station was marked as a bike path"):
  -- walked as a station link is. This narrows the tag, from riding to walking, and only
  -- for the ways the rebuild names; a closure reason still closes.
  if derived.platform_walk and out.bicycle == nil and not derived.no_bicycle then
    out.bicycle = "dismount"
  end

  -- A short dirt link the trail rules closed and the rebuild reopens (`rm:link_walk`,
  -- routemaker.short_links; the owner, 2026-10-28, "Ride paved/unknown, walk dirt"):
  -- walked, whatever its own bicycle tag. A closure reason still closes.
  if derived.link_walk and out.bicycle == nil and not derived.no_bicycle
    and tags.bicycle ~= "no" then
    out.bicycle = "dismount"
  end

  -- A sidewalk ridden as a last resort (`rm:sidewalk`, routemaker.sidewalks; the
  -- owner, 2026-10-20: "Bikes can go on sidewalks, especially in more rural parts",
  -- then "Also sidewalks as last resort"): a sidewalk or crosswalk, or a short footway
  -- link where a bike way stops, that no bicycle tag speaks for. Upstream closes a
  -- footway with no bicycle tag by its class; `use_sidepath` opens it, as upstream reads
  -- it, and adds the stress penalty, and `SIDEWALK_SPEED` raises its roadway stress:
  -- Valhalla prices a sidewalk's or crosswalk's use as a road's (sif/bicyclecost.cc,
  -- 3.9.1), from its speed. Together, on a tile build of a road and the sidewalk beside
  -- it (docs/OPERATIONS.md, "Sidewalks as a last resort"), the sidewalk loses to the road
  -- at LTS 1 to 3.5 at every slider position, and wins over LTS 4, 4.5 and Avoid from
  -- the slider's 40 up; below that the road is taken. Only cost moves: a bicycle's time
  -- comes from its own speed. Only where no bicycle tag speaks and no closure stands.
  --
  -- The owner, 2026-10-21: "a lot of people would still ride on some lts 4 roads than take
  -- the sidewalk, especially with sliplanes", choosing "Beside 4.5/Avoid only". So a
  -- sidewalk beside a calmer road (`rm:sidewalk=last_resort`, `M.LAST_RESORT_SIDEWALK`)
  -- also carries LTS 4's top lane count: on the same tile build it loses to LTS 4 and 4.5
  -- roads at every slider position and is taken only over Avoid or where nothing else
  -- connects. The links, and the sidewalks beside a 4.5 or Avoid road, keep the price above.
  --
  -- One a rater rates a side path (`rm:sidewalk=sidepath`, `M.SIDEPATH_SIDEWALK`; the rater
  -- brief, 2026-11-26, "Sidewalks where the law lets bikes ride them") is opened plainly,
  -- with no penalty or sidewalk speed, and priced as the path it is (`M.priced_as_sidepath`).
  if derived.sidewalk and tags.bicycle == nil and out.bicycle == nil and not derived.no_bicycle then
    if derived.sidewalk == M.SIDEPATH_SIDEWALK then
      out.bicycle = "yes"
    else
      out.bicycle = M.STRESS_PENALTY_BICYCLE
      out["maxspeed:practical"] = M.SIDEWALK_SPEED
      if derived.sidewalk == M.LAST_RESORT_SIDEWALK then
        out["lanes:forward"] = M.GRADED_LANES
        out["lanes:backward"] = M.GRADED_LANES
      end
    end
  elseif derived.calm_road_sidewalk and M.calm_road_bike_sidewalk(tags, derived)
    and out.bicycle == nil and not derived.no_bicycle then
    -- A sidewalk a bicycle may use beside a calm road (`rm:calm_road_sidewalk`,
    -- pipeline.run.calm_road_bike_sidewalks; the owner, 2026-12-10, of the Mall's walks
    -- beside Madison and Jefferson Drives: "It tends to route me too much onto sidewalks
    -- along the mall ... The roads are often fine."): priced as a ridden sidewalk, so it
    -- loses to the calm road beside it. It stays open, as its tag says.
    out.bicycle = M.STRESS_PENALTY_BICYCLE
    out["maxspeed:practical"] = M.SIDEWALK_SPEED
  end

  -- A directional `vehicle` grant opens no more than a plain one (audit 2026-10-29):
  -- upstream reads `vehicle:forward` for a bicycle's forward direction where no
  -- `bicycle:forward` speaks, over plain `bicycle`, so `vehicle:forward=private` on a
  -- footway, or on a way the remap closed, opened that direction. Closed here as
  -- `vehicle_reopens_for_bicycle` closes a plain grant. Only narrows.
  for _, side in ipairs({ "forward", "backward" }) do
    local key = "bicycle:" .. side
    local value = tags["vehicle:" .. side]
    if value ~= nil and tags[key] == nil and out[key] == nil
      and M.directional_vehicle_reopens(tags, value, out.bicycle or tags.bicycle) then
      out[key] = "no"
    end
  end

  -- A paved way is not a mountain-bike trail (`M.strip_paved_ratings`), and an easy rating
  -- on gravel does not make it rougher gravel (`M.strip_easy_gravel_ratings`).
  M.strip_paved_ratings(tags, out)
  M.strip_easy_gravel_ratings(tags, out)

  -- A signed sidepath mapped as a sidewalk is priced as the path it is
  -- (`M.priced_as_sidepath`): `footway=sidewalk` comes off.
  if M.priced_as_sidepath(tags, derived) and out.bicycle ~= "no" and not derived.no_bicycle then
    out.footway = M.REMOVE
  end
  -- A connector mapped as a sidewalk is traced as the footway it is (`M.CONNECTOR_SIDEWALK`).
  if derived.sidewalk == M.CONNECTOR_SIDEWALK and tags.highway == "footway"
    and tags.footway == "sidewalk" and tags.bicycle == nil
    and out.bicycle ~= "no" and not derived.no_bicycle then
    out.footway = M.REMOVE
  end

  -- The directional speeds, so they cannot undo a practical speed written above
  -- (`M.directional_speeds`).
  for key, value in pairs(M.directional_speeds(tags, out)) do
    out[key] = value
  end

  -- A driveway a bicycle may not ride stays closed (hunt T8, 2026-11-08). Upstream sets every
  -- mode open on `service=driveway` with no `access` ("service=driveway means all are
  -- routable"), after it has read the bicycle tag, so `bicycle=no` there, OSM's own or one
  -- this remap wrote, was reopened. Both directional keys are what upstream applies after
  -- that line (`M.close_both_directions`). Only narrows.
  if tags.highway == "service" and tags.service == "driveway" and tags.access == nil
    and out.access == nil and (out.bicycle or tags.bicycle) == "no" then
    M.close_both_directions(out)
  end

  -- A pedestrian street or a bridleway that no bicycle key speaks for is closed to bicycles
  -- in so many words (`M.COUNTRY_OPENED_HIGHWAY`).
  if M.COUNTRY_OPENED_HIGHWAY[tags.highway] and out.bicycle == nil
    and not M.speaks_of_bicycle(tags) then
    out.bicycle = "no"
  end

  -- A ferry that no bicycle key speaks for is closed to bicycles, unless it carries cars
  -- (`M.closes_unclear_ferry`, `M.ferry_bike_unclear`).
  if M.closes_unclear_ferry(tags) and out.bicycle == nil then
    out.bicycle = "no"
  end

  -- A one-way's direction against the traffic, as its cycle lanes say (`M.contraflow_reverse`).
  if not derived.no_bicycle then
    local reverse = M.contraflow_reverse(tags, out)
    if reverse ~= nil then out["bicycle:backward"] = reverse end
  end

  -- Upstream opens a one-way's reverse on `cycleway=opposite_lane` whatever `bicycle` says.
  if motorroad_closed then
    for _, key in ipairs({ "bicycle:forward", "bicycle:backward" }) do
      if tags[key] == nil then out[key] = "no" end
    end
  end

  -- Last, so no line above can grant a direction back: the conditional-access
  -- resolution writes `bicycle:forward` / `:backward` from OSM's own
  -- `bicycle=no` + `bicycle:conditional=yes @ ...`.
  if derived.no_bicycle then
    M.close_both_directions(out)
  end

  return out
end

-- A paved way's mountain-bike rating comes off before the tile build.
--
-- Valhalla's PBF parser (3.5.1 to 3.9.1) reads `mtb:scale` and `mtb:scale:imba` as the
-- edge's surface: `mtb:scale=0` prices it as dirt, 2 and up as the roughest
-- class, whatever its `surface` says. So the paved Rock Creek Trail in
-- Montgomery County (`highway=cycleway`, `surface=paved`, `mtb:scale=0`; way
-- 851669430 among them), the ICC Trail and
-- Northwest Branch were priced as dirt and avoided, though the segment table
-- rates them paved and LTS 1. `routemaker.singletrack` already says a paved
-- trail is not singletrack whatever its rating; this takes the same paved test
-- (`M.PAVED_SURFACES`) to the graph. 172 road-paved ways carried a rating in the
-- 2026-10-03 extract.
--
-- Paved is every hard surface (OWNER-DECISIONS 440), as `routemaker.surfaces`
-- defines it and tests/test_surfaces.py keeps equal: road paving and its `:`
-- variants, wood, metal, brick, sett, tartan, rubber and cobblestone. So a
-- wooden bridge on the Rock Creek Trail (`mtb:scale=0`) is priced as its deck
-- and not as dirt. A rated wooden MTB feature loses its rating too, and stays
-- closed: `routemaker.singletrack` reads only road paving as leaving
-- singletrack, so `rm:no_bicycle` closes it below, and taking a rating off
-- only ever removes the parser's grant.
--
-- Access is not changed. The parser grants bicycle access from any rating, but
-- graph.lua already strips the ratings from every way upstream leaves closed
-- (`M.strip_ratings_if_closed`), so on a closed way the rating was never what
-- decided access, and on an open one it grants nothing new. `sac_scale` is left
-- alone: upstream reads it for no bicycle (only in its ferry-and-rail branch),
-- and it sets the surface only where no `surface` tag does. `mtb:scale:uphill` comes
-- off too: the parser sets the surface from it where no `mtb:scale` is (below 2 as
-- gravel; see `M.SURFACE_RATING_KEYS`), so with only `mtb:scale` taken off a paved trail
-- rated on both was priced as gravel (terrain hunt 3, T3-6). `mtb:scale:imba` sets no
-- surface (as `M.SURFACE_RATING_KEYS` reads the parser) and comes off only as before.
-- `mtb:description` stays as it is.
M.PAVED_SURFACES = { asphalt = true, concrete = true, paved = true,
  paving_stones = true, chipseal = true, wood = true, boardwalk = true,
  cobblestone = true, unhewn_cobblestone = true, metal = true, metal_grid = true,
  brick = true, bricks = true, sett = true, tartan = true, rubber = true }
M.PAVED_PREFIXES = { "concrete:", "paving_stones:", "asphalt:" }
M.PAVED_RATING_KEYS = { "mtb:scale", "mtb:scale:imba", "mtb:scale:uphill" }

function M.is_paved(tags)
  local surface = tags.surface or ""
  if M.PAVED_SURFACES[surface] == true then return true end
  for _, prefix in ipairs(M.PAVED_PREFIXES) do
    if surface:sub(1, #prefix) == prefix then return true end
  end
  return false
end

-- The surface the graph is handed where Valhalla would price a paved one rough.
--
-- Valhalla's parser (3.5.1 to 3.9.1) reads `surface=wood` and `boardwalk` as `compacted`,
-- the gravel class, and `brick` / `bricks` as `paved_rough`, the cobblestone
-- class (tests/test_tile_build_access.py, which reads the tile). OWNER-DECISIONS
-- 440 counts all of them paved and only cobblestone rough, so they reach the
-- graph as `paving_stones`, which the parser prices `paved`, the class of sett
-- and paving stones: a deck or a brick path has seams a road's asphalt does
-- not. Metal, tartan, rubber, sett and the `:` variants already price paved or
-- better, and cobblestone stays `paved_rough`. A reviewer surface penalty,
-- written after this, reads the way's own tag and wins.
M.GRAPH_SURFACE = { wood = "paving_stones", boardwalk = "paving_stones",
  brick = "paving_stones", bricks = "paving_stones" }

-- Gravel reaches the graph as packed gravel (`compacted`).
--
-- Valhalla's parser reads every value with "gravel" in it as its `gravel` class,
-- which it ranks rougher than dirt: Default's hybrid rides it at 40% of its pace
-- and adds a bad-surface charge on top, so a gravel walk cost about four times a
-- paved LTS 1 street and Default rode Jefferson Drive beside the National Mall's
-- walks instead of them. The owner, 2026-11-01: "why does it avoid the gravel
-- paths? They are fine for riding", then, asked how far it goes, "All gravel
-- everywhere": every way tagged gravel or fine gravel, road, track or path, on
-- every ride type, is priced as `compacted`, the parser's packed-gravel class.
-- Other loose surfaces (pebblestone, sand, dirt, plain `unpaved`, and mixed
-- values such as `gravel;dirt`) keep their own. A mountain-bike rating still
-- sets the edge's surface in the parser, after this (see `M.PAVED_RATING_KEYS`),
-- so a rated gravel trail is priced by its rating. A reviewer surface penalty
-- leaves packed gravel as it is: `compacted` is already the penalty cap.
M.PACKED_GRAVEL = { gravel = true, fine_gravel = true }

function M.is_packed_gravel(tags)
  return M.PACKED_GRAVEL[tags.surface or ""] == true
end

-- What the road-bike graph prices as gravel (`rm:rough_unpaved`). Every other graph prices
-- gravel and fine gravel as packed gravel (`M.PACKED_GRAVEL`), and Valhalla's road bicycle,
-- at the most it can be told to avoid a surface, prices packed gravel at about three times a
-- paved path: too little to keep a road bike off it. On this graph they, and `compacted`
-- itself, are Valhalla's `gravel` class, about seventeen times a paved path for a road
-- bicycle at `avoid_bad_surfaces` 0.9 (bicyclecost.cc at 3.9.1: speed factor 0.3, surface
-- factor 4.5 over the road bicycle's minimum). The owner, 2026-11-02: the setting "is
-- intended for road bikes that can't handle gravel or dirt". Dirt, ground and the rest keep
-- their own class, which a road bicycle already prices steeply. A PCI-poor street and a
-- reviewer's penalty, which also write `compacted`, are left alone: this reads the way's own tag.
M.ROUGH_UNPAVED = { gravel = true, fine_gravel = true, compacted = true }

-- The surface a DC street's PCI band reaches the graph as (DC-PCI; see its use
-- in `remap_way`). `good` writes no surface: the street keeps its own.
-- `cobblestone` is the parser's paved_rough class and `compacted` its compacted
-- class (the comment on `M.GRAPH_SURFACE` above has where that was measured);
-- compacted is also `MAX_PENALISED_ROUGHNESS`, the roughest a penalty may make
-- a way, so a poor street stays ridable on every bicycle type.
M.PCI_SURFACE = { fair = "cobblestone", poor = "compacted" }

--- Write REMOVE for each rating key a paved way carries; returns whether any.
function M.strip_paved_ratings(tags, out)
  if not M.is_paved(tags) then return false end
  local any = false
  for _, key in ipairs(M.PAVED_RATING_KEYS) do
    if tags[key] ~= nil then
      out[key] = M.REMOVE
      any = true
    end
  end
  return any
end

-- An easy rating on gravel comes off before the tile build (hunt T6 and A4, 2026-11-08).
--
-- The parser sets the edge's surface from `mtb:scale` whatever `surface` says
-- (pbfgraphparser.cc at 3.9.1: 0 as dirt, 1 as gravel, 2 and up as path), and from
-- `mtb:scale:uphill` where no `mtb:scale` is (below 2 as gravel). So a crushed-stone trail
-- rated `mtb:scale=0` ("easy") was priced as dirt, and one rated 1 as the gravel class the
-- owner's "All gravel everywhere" (2026-11-01, `M.PACKED_GRAVEL`) priced out of the graph.
-- On a gravel, fine-gravel or compacted way (`M.ROUGH_UNPAVED`, the packed-gravel class and
-- what is written as it) whose ratings are all 0 or 1, the surface-setting ratings come off
-- and the way is priced as packed gravel. A harder rating (2 and up) is technical ground
-- whatever the surface, and stays. Access is as in `M.strip_paved_ratings`: the parser's
-- grant from a rating is never what decides an open way, and `M.strip_ratings_if_closed`
-- already takes ratings off a closed one. `mtb:scale:imba` sets no surface and is left.
M.SURFACE_RATING_KEYS = { "mtb:scale", "mtb:scale:uphill" }
M.EASY_RATING_MAX = 1

local function rating_grade(value)
  if type(value) ~= "string" then return nil end
  return tonumber(value:match("^%s*(%d+)"))
end

--- Write REMOVE for each surface-setting rating on a gravel way rated 0 or 1; returns whether any.
function M.strip_easy_gravel_ratings(tags, out)
  if not M.ROUGH_UNPAVED[tags.surface or ""] then return false end
  local present = {}
  for _, key in ipairs(M.SURFACE_RATING_KEYS) do
    if tags[key] ~= nil then
      local grade = rating_grade(tags[key])
      if grade == nil or grade > M.EASY_RATING_MAX then return false end
      present[#present + 1] = key
    end
  end
  for _, key in ipairs(present) do out[key] = M.REMOVE end
  return #present > 0
end

-- A signed sidepath, or a trail's stretch, mapped as a sidewalk (hunt T5, 2026-11-08).
--
-- Upstream gives `highway=footway` + `footway=sidewalk` the sidewalk use (24), and
-- Valhalla's bicycle costing prices a sidewalk as a road (sif/bicyclecost.cc at 3.9.1: only
-- cycleway, footway and path uses get the path factors), with no cycle lane, the service
-- class's factor and a 25 km/h class speed: about 2.24 times its time at Default, against
-- 1.88 for a residential street beside it. So the graph took a parallel street over the
-- Veirs Mill and Kemp Mill sidepaths, which `routemaker.facility` rates protected
-- (`bicycle=designated`, OWNER-DECISIONS 66), and over the Anacostia Riverwalk Trail's
-- sidewalk stretches, which the map keeps as the trail's (a named way open to bicycles), as
-- it keeps the sidepaths mapped with `segregated` (OWNER-DECISIONS 115). On those ways the
-- `footway` value comes off, and upstream types them as the footway they are (use 25),
-- priced as a shared path, or a segregated one where `segregated=yes` says so. Upstream
-- reads `footway` for the use and nothing else, so no access moves. A sidewalk a bicycle may
-- merely use, and one ridden as a last resort (`rm:sidewalk`, no bicycle tag), keep the
-- sidewalk's price, so a route keeps the calm street beside it.
--
-- But not one a bicycle may use beside a street closed to public driving, and beside none
-- the public drives (`rm:no_public_traffic_sidewalk`,
-- routemaker.sidewalks.no_public_traffic_sidewalks; Stephen, 2026-11-22, of the walk beside
-- Delaware Ave NE on the Capitol grounds: "People with authorization can drive on it, but the
-- sidewalks and paths are open to everyone"). At a road's price the route rode a V of the
-- grounds' paths 36% longer round it. Priced as the path it is.
M.SIDEPATH_GRANTS = { yes = true, designated = true, permissive = true, official = true }

-- A sidewalk a bicycle may use (not one signed for it) beside a calm road and beside no
-- busier one (`rm:calm_road_sidewalk`, pipeline.run.calm_road_bike_sidewalks, which leaves
-- out a named, segregated or rated one and a street closed to public driving): priced as a
-- ridden sidewalk, never as a path (the owner, 2026-12-10, of the National Mall).
M.ALLOWING_BICYCLE = { yes = true, permissive = true, official = true }

function M.calm_road_bike_sidewalk(tags, derived)
  return derived ~= nil and derived.calm_road_sidewalk == true
    and tags.highway == "footway" and tags.footway == "sidewalk"
    and M.ALLOWING_BICYCLE[tags.bicycle] == true
end

function M.priced_as_sidepath(tags, derived)
  if tags.highway ~= "footway" or tags.footway ~= "sidewalk" then return false end
  if tags.bicycle == "designated" then return true end
  if M.calm_road_bike_sidewalk(tags, derived) then return false end
  if derived and derived.sidewalk == M.SIDEPATH_SIDEWALK and tags.bicycle == nil then return true end
  if derived and derived.no_public_traffic_sidewalk and M.SIDEPATH_GRANTS[tags.bicycle] then return true end
  return M.SIDEPATH_GRANTS[tags.bicycle] == true and (tags.name ~= nil or tags.segregated ~= nil)
end

-- The directional speeds where this remap writes a practical speed (hunt C1, 2026-11-08).
--
-- Upstream turns `maxspeed:practical` into the way's speed but still hands on
-- `maxspeed:forward` and `:backward`, and Valhalla's graph builder then gives each direction
-- its tagged speed over the way's (graphbuilder.cc at 3.9.1, `forward_tagged_speed`), copying
-- one tagged direction onto the other of a two-way. So on an LTS 4 road whose speed limit is
-- tagged by direction (a limit that changes along the road, a school zone) the graded speed of
-- 140 (and 3.5's 90) never reached the edge, and the road cost about half its graded price,
-- below the owner's "LTS 4 at least twice LTS 3". Each directional speed below the practical
-- one is written as it; a higher one stays, as the half step keeps a road's own higher speed.
-- A bicycle's time comes from its own speed, so only cost moves.
function M.directional_speeds(tags, out)
  local writes = {}
  local practical = out["maxspeed:practical"]
  local kph = M.speed_kph(practical)
  if kph == nil then return writes end
  for _, key in ipairs({ "maxspeed:forward", "maxspeed:backward" }) do
    local own = M.speed_kph(tags[key])
    if own ~= nil and own < kph then writes[key] = practical end
  end
  return writes
end

-- The classes Valhalla's country defaults would open to bicycles (hunt Q4, 2026-11-08).
--
-- Upstream closes `highway=pedestrian` and `highway=bridleway` to a bicycle by class, and
-- RouteMaker's rules read them so (`routemaker.trailaccess.upstream_open`). But the tile
-- build applies the country access table (`apply_country_overrides`, with the admin
-- database), whose United States row opens both to bicycles wherever no bicycle tag was read
-- (mjolnir/adminconstants.h and countryaccess.cc at 3.9.1), `access=no` included. Whether it
-- fires depends on the admin database holding the country, which the tile-build test turns
-- off. So where no bicycle key speaks (`M.speaks_of_bicycle`), `bicycle=no` is written: what
-- upstream's transform reads already, now a tag the country table does not override. Path and
-- cycleway are open by class in both, and footway and track have no US row.
M.COUNTRY_OPENED_HIGHWAY = { pedestrian = true, bridleway = true }

-- A passenger ferry with no bicycle rule in OSM carries no bicycle (ferry review, 2026-12-19).
-- Upstream's ferry branch (`elseif ferry or rail`) opens every mode the way does not name, even
-- on `access=private`, so park tour boats and private landings routed bikes. Any key
-- `M.speaks_of_bicycle` reads (`bicycle=yes` on Jamestown-Scotland) keeps upstream's reading;
-- a way that is also a `highway` keeps its class's rules, and a public car ferry stays open
-- (`M.ferry_bike_unclear`). Only narrows.
function M.closes_unclear_ferry(tags)
  return tags.route == "ferry" and tags.highway == nil and not M.speaks_of_bicycle(tags)
    and not M.ferry_bike_unclear(tags)
end

-- A public car ferry with no bicycle rule stays open to bicycles, its rule unclear: ferries
-- open to vehicles are seldom closed to bikes (the owner, 2026-12-19). It carries cars when
-- `motor_vehicle`, `motorcar`, `hgv` or `motorcycle` is granted, or `ferry=<road class>`
-- (OSM wiki, Tag:route=ferry).
M.FERRY_MOTOR_KEYS = { "motor_vehicle", "motorcar", "hgv", "motorcycle" }
M.FERRY_MOTOR_GRANTS = { yes = true, designated = true, permissive = true }
M.FERRY_ROAD_CLASSES = {
  motorway = true, trunk = true, primary = true, secondary = true, tertiary = true,
  unclassified = true, residential = true, service = true, living_street = true,
}

function M.ferry_carries_motor_vehicles(tags)
  if M.FERRY_ROAD_CLASSES[tags.ferry] then return true end
  for _, key in ipairs(M.FERRY_MOTOR_KEYS) do
    if M.FERRY_MOTOR_GRANTS[tags[key]] then return true end
  end
  return false
end

--- Whether the way is a public car ferry no bicycle key speaks for: open, its bike rule unclear.
function M.ferry_bike_unclear(tags)
  return tags.route == "ferry" and tags.highway == nil and not M.speaks_of_bicycle(tags)
    and (tags.access == nil or M.PERMISSIVE_ACCESS[tags.access] == true)
    and M.ferry_carries_motor_vehicles(tags)
end

M.BICYCLE_SPEAKING_KEYS = { bicycle_road = true, cyclestreet = true, vehicle = true, sac_scale = true }

--- Whether any key on the way speaks of a bicycle as upstream reads it: a `bicycle*` or
-- `cycleway*` key, `vehicle*`, `bicycle_road`, `cyclestreet`, or a `sac_scale` (hiking opens).
function M.speaks_of_bicycle(tags)
  for key in pairs(tags) do
    if type(key) == "string" then
      if M.BICYCLE_SPEAKING_KEYS[key] or key:sub(1, 7) == "bicycle" or key:sub(1, 8) == "cycleway"
        or key:sub(1, 8) == "vehicle:" then
        return true
      end
    end
  end
  return false
end

-- A one-way's direction against the traffic, from its cycle lanes (hunt T2, 2026-11-08).
--
-- Upstream opens both directions of a way with a lane-class facility on both sides (or on
-- `cycleway:both`) and reads neither `oneway:bicycle` nor `cycleway:<side>:oneway` there; it
-- reads `oneway:bicycle=no` only beside `oneway=yes`. `routemaker.tags` (`cycleway_sides`,
-- what the map draws) reads a side's own `:oneway`. They disagreed three ways:
--
-- - The District's contraflow lane (`oneway=yes`, `cycleway:left=lane`,
--   `cycleway:left:oneway=-1`, a sharrow on the right) was open against the traffic only
--   through the sharrow, and `M.apply_facility` takes sharrows off every ordinary street, so
--   the graph closed the lane the map draws. A side whose own `:oneway` runs against the
--   traffic now opens the reverse (`bicycle:backward=yes`), where `oneway:bicycle` says
--   nothing.
-- - `oneway=1`, `true` or `-1`, or a roundabout, with `oneway:bicycle=no` (or `false`, `0`)
--   got no contraflow; the remap (`M.speaks_for_reverse`) and the map read it as contraflow.
--   It is written as `bicycle:backward=yes` too, which upstream reads on every spelling.
-- - A two-way lane or track on one side (`cycleway:<side>:oneway=no`, `M.side_two_way`) opens
--   the reverse the same way.
-- - Lanes on both sides that both run with the traffic (`cycleway:both=lane`, or a left lane
--   tagged or left `:oneway=yes`) were opened against it on every graph but the no-trail one
--   (`pipeline.variants.close_lanes_on_both_sides`). Where nothing on the way speaks for the
--   reverse, it is closed (`bicycle:backward=none`, the value the no-trail graph writes, which
--   upstream reads as false without mistaking it for a second direction). Only narrows.
--
-- `forward` and `backward` are relative to the one-way's direction in upstream's reading,
-- `oneway=-1` included, so `backward` is the reverse on every one-way. Never where a
-- directional key, `vehicle:backward` or a backward conditional already speaks, nor where a
-- bicycle may not ride the way at all; and the no-trail graph's `oneway:bicycle=yes`
-- (`pipeline.variants.close_contraflow`) keeps a contraflow lane closed there.
M.LANE_CLASS_VALUES = {
  shared_lane = true, share_busway = true, shared = true, track = true,
  opposite_track = true, lane = true, opposite_lane = true, buffered_lane = true,
}
M.FORWARD_ONEWAY = { yes = true, ["true"] = true, ["1"] = true }
M.WAIVED_ONEWAY_BICYCLE = { no = true, ["false"] = true, ["0"] = true }

--- Whether one side's facility runs against a one-way's traffic by its own `:oneway`, read
-- at the key its value came from, as `routemaker.tags._against_traffic` reads it.
function M.side_against_traffic(tags, side)
  if not M.is_motor_oneway(tags) then return false end
  for _, key in ipairs(M.CYCLEWAY_SIDE_KEYS[side]) do
    local value = tags[key]
    if value ~= nil and value ~= "" then
      if not M.LANE_CLASS_VALUES[value] then return false end
      local own = tags[key .. ":oneway"]
      if own == "-1" then return tags.oneway ~= "-1" end
      if M.FORWARD_ONEWAY[own] then return tags.oneway == "-1" end
      return false
    end
  end
  return false
end

--- Whether one side's facility is a two-way lane or track on a one-way (`cycleway:<side>:oneway=no`,
-- read at the key its value came from): a bicycle may ride it both ways, so it speaks for the
-- reverse as a contraflow lane does. Kept apart from `M.side_against_traffic`, which reads only
-- `-1` and the forward values, as `routemaker.tags._against_traffic` (the map) does.
-- On a two-way road the same tagging is priced, not opened: `M.split_two_way_side` copies the
-- side's value to the other side, the parity of `routemaker.tags._directions` (hunt 3, stress 1).
function M.side_two_way(tags, side)
  if not M.is_motor_oneway(tags) then return false end
  for _, key in ipairs(M.CYCLEWAY_SIDE_KEYS[side]) do
    local value = tags[key]
    if value ~= nil and value ~= "" then
      return M.LANE_CLASS_VALUES[value] == true and tags[key .. ":oneway"] == "no"
    end
  end
  return false
end

local function written(tags, out, key)
  local value = out[key]
  if value == M.REMOVE then return nil end
  if value ~= nil then return value end
  return tags[key]
end

--- The `bicycle:backward` a one-way's cycle lanes call for (see above): "yes", "none" or nil.
function M.contraflow_reverse(tags, out)
  if not M.is_motor_oneway(tags) then return nil end
  for _, key in ipairs({ "bicycle:backward", "vehicle:backward", "bicycle:backward:conditional" }) do
    if tags[key] ~= nil or out[key] ~= nil then return nil end
  end
  local waived = tags["oneway:bicycle"]
  local against = M.side_against_traffic(tags, "left") or M.side_against_traffic(tags, "right")
    or M.side_two_way(tags, "left") or M.side_two_way(tags, "right")
  local opens = (M.WAIVED_ONEWAY_BICYCLE[waived] and not (tags.oneway == "yes" and waived == "no"))
    or (waived == nil and against)
  if opens then
    local bicycle = out.bicycle or tags.bicycle
    if bicycle == nil then
      if not (M.BICYCLE_BY_DEFAULT_HIGHWAY[tags.highway] and M.access_is_unrestricted(tags)) then
        return nil
      end
    elseif not (M.REVERSE_GRANT[bicycle] or bicycle == M.STRESS_PENALTY_BICYCLE) then
      return nil
    end
    return "yes"
  end
  if against or M.speaks_for_reverse(tags) then return nil end
  local both = M.LANE_CLASS_VALUES[written(tags, out, "cycleway:both") or ""]
    or (M.LANE_CLASS_VALUES[written(tags, out, "cycleway:left") or ""]
      and M.LANE_CLASS_VALUES[written(tags, out, "cycleway:right") or ""])
  if both then return M.CLOSED_REVERSE_BICYCLE end
  return nil
end

-- From 3.7.0 Valhalla's parser types a node tagged `amenity=parking` as a
-- parking node (src/mjolnir/pbfgraphparser.cc:2186 at 3.9.1), in the same
-- loop that types a gate or a bollard, so whichever of the tags it meets last
-- wins. A gate typed as parking loses the gate cost and penalty the Cargo dial
-- prices (including the cycle barriers `remap_node` rewrites to gates) and a
-- private gate loses its private-access cost. A barrier is the more important
-- thing to know about a node, so on one the parking tag comes off after
-- upstream's transform. Node access is read separately and is unaffected.
function M.keep_barrier_type(out)
  if type(out) == "table" and out.amenity == "parking"
    and (out.gate == "true" or out.bollard == "true")
  then
    out.amenity = nil
  end
end

-- `rm:no_bicycle` closes both directions, whatever else the way says.
--
-- `bicycle=no` is not upstream's last word on a direction. Its transform reads
-- `bicycle:forward`, then `vehicle:forward`, over plain `bicycle`, and before
-- that `oneway:bicycle=no`, `cycleway=opposite*` and the `cycleway:*` lane
-- tables can each set a direction open. So a singletrack way OSM also tags
-- `bicycle:forward=yes`, `oneway=yes` + `oneway:bicycle=no` or
-- `cycleway=opposite_lane` kept that direction open under `bicycle=no` alone
-- (SINGLETRACK-review-r0, finding 8). No singletrack or CBD sidewalk carries
-- any of them today; the NO-BIKE-PATHS rules will reach ways that do.
--
-- Writing both directional keys is the whole remedy. Upstream applies them
-- after every one of those grants (graph_upstream.lua's `:forward` and
-- `:backward` overrides follow the oneway and cycleway handling), and nothing
-- after them sets bicycle access true: the later lines only swap the two
-- directions (`oneway=-1`, `oneway:bicycle=-1`) or close them.
function M.close_both_directions(out)
  out["bicycle:forward"] = "no"
  out["bicycle:backward"] = "no"
end

-- Mountain-bike ratings reopen a closed way, in Valhalla's C++ and not its Lua.
--
-- Valhalla's PBF parser (3.5.1 to 3.9.1) reads `mtb:scale`, `mtb:scale:imba`,
-- `mtb:scale:uphill` and `mtb:description` itself, after the Lua transform has
-- run, and any of them, whatever its value, `0` included, sets bicycle access
-- on the way, in each direction a one-way leaves to bicycles (a one-way's reverse
-- stays closed). It overrides `bicycle=no`, `bicycle=none`,
-- `access=no` and `vehicle=no`, on a path, footway, track or service road
-- alike. Upstream's graph.lua never reads these keys (only bare `mtb`, which
-- does not reopen anything), so neither this remap's suites nor
-- `supported_keys.txt`, which is extracted from that file, could see it. Only a
-- real tile build shows it (tests/test_tile_build_access.py).
--
-- That is why `rm:no_bicycle=singletrack` (OWNER-DECISIONS 90, 91, 111) never
-- reached the live graphs. `routemaker.singletrack` picks a way *by* its
-- `mtb:scale` rating, the remap writes `bicycle=no`, and the parser opens the
-- way again from the same rating. 753 of the 920 singletrack ways (461 km) were
-- routable in the 2026-10-03 build. The other 167 were closed only because
-- they also carry `foot=no`, so upstream's transform drops them before the
-- parser gets to them. 27 OSM-tagged `bicycle=no` / `access=no` rated ways had
-- been reopened the same way.
--
-- So lua/graph.lua calls this on the table upstream's transform returns, which
-- is the last thing the parser sees. Upstream has already settled access by
-- then, so its own `bike_forward` and `bike_backward` say whether the way is
-- closed, with no second reading of the access tags to drift from it. Where
-- either direction is closed, every `mtb:*` key is removed, and the tile
-- carries exactly the access upstream's transform decided.
--
-- One direction closed counts as closed. With the rating left on, the parser
-- reopens a direction `bicycle:forward=no` or `bicycle:backward=no` closed,
-- which is what stock Valhalla does. Without it, the tile holds
-- upstream's reading: the closed direction stays closed and the open one stays
-- open. "Closed" is anything but "true", as the parser reads it: a value
-- upstream's tables do not know leaves `bike_forward` unset, which the parser
-- takes as no access.
--
-- What the rating costs where it is removed: besides access, the parser also
-- reads a rating as the edge's surface. An open dirt path rated `mtb:scale=2`
-- gets the surface class `path`, and `dirt` without the rating. So the
-- strip is not made where access does not need it.
--
-- A one-way open to bicycles in its own direction keeps its ratings: the
-- parser keeps a one-way's reverse closed whatever the rating
-- (tests/test_tile_build_access.py), so there is nothing for it to reopen, and
-- stripping cost a rated one-way its surface class (SINGLETRACK-review-r1, the
-- Green Loop Trail, ways 1324891525 and 1324891526, `oneway=yes`,
-- `mtb:scale=3`). That trail is asphalt, so since fix round 2 its `mtb:scale`
-- comes off in the remap anyway and it is priced paved (`M.strip_paved_ratings`). Upstream's output says it is that case without a
-- second reading of the access tags: `oneway` is "true", and the direction the
-- one-way runs - `bike_forward`, or `bike_backward` where `oneway_reverse` is
-- "true" (`oneway=-1`, which upstream has already swapped) - is "true". A
-- one-way closed in its own direction is stripped like any closure. A way open
-- both ways is untouched too: the C&O towpath keeps its `mtb:scale:imba=0`.
M.MTB_RATING_PREFIX = "mtb:"

--- Remove every `mtb:*` key from upstream's output when either direction is
-- closed to bicycles, but for a one-way's own reverse. Takes and changes the
-- table upstream's `ways_proc` returned; returns whether it removed anything.
function M.strip_ratings_if_closed(kv)
  if kv.bike_forward == "true" and kv.bike_backward == "true" then return false end
  if kv.oneway == "true" then
    local own = kv.oneway_reverse == "true" and kv.bike_backward or kv.bike_forward
    if own == "true" then return false end
  end
  local keys = {}
  for key in pairs(kv) do
    if type(key) == "string" and key:sub(1, #M.MTB_RATING_PREFIX) == M.MTB_RATING_PREFIX then
      keys[#keys + 1] = key
    end
  end
  for _, key in ipairs(keys) do kv[key] = nil end
  return #keys > 0
end

-- Directional conditional access, for the parkway reversal.
--
-- Valhalla's Lua transform reads `bicycle:forward` and `bicycle:backward` -
-- both are in the checked-in supported-key list - and no `*:conditional` key
-- (3.5.1's graph.lua carried a bare `-- TODO access:conditional`). So, as far
-- as the static tags go, a road signed against bicycles except at certain
-- hours arrives in the graph as simply barred, in both directions, at every
-- hour of the week. (Corrected 2026-10-10, re-checked at 3.6.3: the C++ parser
-- does read `bicycle:conditional` - in 3.5.1 too - and from 3.6.0
-- `access:conditional`, as timed restrictions a request's `date_time` is
-- checked against (src/mjolnir/pbfgraphparser.cc:2586-2665 at 3.6.3,
-- valhalla/valhalla#5048). This file was written believing otherwise; what
-- that means for the static resolution below is FOLLOWUP-CONDITIONAL-ACCESS.)
--
-- The static resolution is the *least* restrictive value across the base tag and
-- the conditional branches, never the most. A tile build cannot represent time,
-- so the choice is between a way that is routable when it is legal and a way
-- that is unroutable when it is legal too. An unroutable edge also tells the
-- rider nothing: the route simply goes another way and no part of the interface
-- can say why.
--
-- What this expresses, plainly, because the name it was given claims more than
-- it does. It opens a way that its base tags bar and a conditional permits: a
-- parkway signed `bicycle=no` with `bicycle:forward:conditional=yes @ (Sa,Su)`
-- becomes rideable in that direction at every hour, not only at the permitted
-- ones. It cannot express the reverse, and the Rock Creek and Potomac Parkway
-- rush-hour reversal it is named for is the reverse: a carriageway that is open
-- most of the week and closed, or reversed, during weekday rush hours is barred
-- only during those hours, and a static graph that tightened on the conditional
-- would bar it for the whole week. This remap therefore leaves that case
-- exactly as the base tags leave it. The reversal is not represented in the
-- graph at all; representing it needs either the time-conditioned report that
-- is phase 3's or the carriageway split named as the fallback in the plan.
--
-- Never tightening is the deliberate half of that and is not up for quiet
-- revision: tightening on a conditional is the one direction that would make
-- the graph assert a legal claim, which is the thing this project does not do.
--
-- The router applies the window (FOLLOWUP-CONDITIONAL-ACCESS; the owner,
-- 2026-10-29, of Pulaski Highway's one-ways, `bicycle=no` with `bicycle:conditional=
-- yes @ (Sa-Su dawn-dusk; PH dawn-dusk)`). The static grant above opens the way, and
-- Valhalla's C++ parser reads the undirected `bicycle:conditional` grant as a timed
-- restriction: the edge is then open only inside the window, checked against the
-- request's `date_time` (every plan sends the ride time's representative moment). The
-- parser cannot read a sun event (dawn, dusk, sunrise, sunset: `timeparsing.cc` calls them
-- unsupported and drops the rule), nor a grant other than `yes`, `designated`,
-- `private` or `delivery` (`permissive @` reads as a denial), nor more than one rule set. So
-- for an undirected grant the remap writes `bicycle:conditional` again as one `yes @ (...)`
-- of the granting branches, each sun event a fixed time that keeps inside the real window
-- all year in the region (`M.SUN_LATEST` for a start, `M.SUN_EARLIEST` for an end), and
-- opens the way only where every condition can be so written (`M.router_window`): a grant
-- the router cannot time stays closed, as unclear access is, and so does one on holidays
-- alone, whose rules the parser drops (no rule left would read as open at every hour). A directional conditional
-- (`bicycle:forward:conditional`), which the parser does not read, is resolved statically
-- as before.
M.ACCESS_RANK = {
  no = 1, private = 2, customers = 3, destination = 4,
  permissive = 5, designated = 6, yes = 6,
}

-- The values upstream's own `bicycle` table carries, read out of
-- lua/vendor/graph_upstream.lua rather than remembered. A value outside it maps
-- to nil there, which drops the override rather than granting it, so emitting
-- one is a silent no-op: it looks like a relaxation in this file and reaches the
-- graph as nothing. `customers` is the one rank above that upstream does not
-- carry. It stays in ACCESS_RANK because it can appear on an OSM way as the base
-- value a conditional is compared against, and it is never written.
M.EMITTABLE_BICYCLE = {
  no = true, private = true, destination = true,
  permissive = true, designated = true, yes = true,
}

--- Parse an OSM conditional value into a list of { value, condition } entries.
--
-- The separator is not parsed. Conditions carry `;` and `,` inside them, so the
-- rules are matched as `value @ (condition)` wherever they appear, which is
-- exact for every shape the wiki documents and cannot be tripped by a separator
-- inside a condition.
function M.parse_conditional(value)
  local out = {}
  if not value then return out end
  for branch, condition in value:gmatch("([%a_]+)%s*@%s*%(([^)]*)%)") do
    out[#out + 1] = { value = branch, condition = condition }
  end
  if #out == 0 and value:match("^%s*[%a_]+%s*$") then
    -- A bare value with no condition is not conditional at all, but it appears
    -- in the wild on these keys and reads as unconditional.
    out[#out + 1] = { value = value:match("^%s*([%a_]+)%s*$"), condition = nil }
  end
  return out
end

--- A conditional value that is less restrictive than the base, or nil.
--
-- An absent base tag counts as fully permissive, not as unknown. Valhalla's own
-- defaults already allow a bicycle on an untagged road, so there is nothing to
-- open and a time-limited restriction must not be written as a permanent one:
-- that is the tightening this remap does not do.
function M.least_restrictive(base, conditional_value)
  local branches = M.parse_conditional(conditional_value)
  if #branches == 0 then return nil end

  local best, best_rank = nil, M.ACCESS_RANK[base] or M.ACCESS_RANK.yes
  for _, branch in ipairs(branches) do
    local rank = M.ACCESS_RANK[branch.value]
    if rank and rank > best_rank and M.EMITTABLE_BICYCLE[branch.value] then
      best, best_rank = branch.value, rank
    end
  end
  return best
end

-- Sun events as fixed local times that keep a grant inside its real window every day of the
-- year here (Baltimore and DC, civil twilight for dawn and dusk, daylight saving included):
-- the latest each comes, for a window's start, and the earliest, for its end.
M.SUN_LATEST = { dawn = "07:15", sunrise = "07:45", sunset = "20:40", dusk = "21:10" }
M.SUN_EARLIEST = { dawn = "05:05", sunrise = "05:35", sunset = "16:40", dusk = "17:10" }
-- The words Valhalla's condition parser reads: weekdays, holidays (dropped there, never
-- widening) and months.
M.ROUTER_WORDS = {
  Mo = true, Tu = true, We = true, Th = true, Fr = true, Sa = true, Su = true,
  PH = true, SH = true,
  Jan = true, Feb = true, Mar = true, Apr = true, May = true, Jun = true,
  Jul = true, Aug = true, Sep = true, Oct = true, Nov = true, Dec = true,
}
-- The grants the router times as allowed (kTimedAllowed); written as `yes`.
M.ROUTER_GRANTS = { yes = true, designated = true, permissive = true }

local function clock(value)
  local hours, minutes = value:match("^(%d%d?):(%d%d)$")
  if not hours then return nil end
  return string.format("%02d:%s", tonumber(hours), minutes)
end

--- A grant's condition as Valhalla's parser reads it, or nil where it cannot be: each sun
-- event in a range a fixed time inside the real window (`SUN_LATEST` at a start,
-- `SUN_EARLIEST` at an end), and nothing left but weekdays, holidays, months, numbers and
-- times.
function M.router_window(condition)
  if condition == nil then return nil end
  local ok = true
  local written = condition:gsub("([%w:]+)%s*%-%s*([%w:]+)", function(first, last)
    local from_sun, to_sun = M.SUN_LATEST[first:lower()], M.SUN_EARLIEST[last:lower()]
    if not from_sun and not to_sun then return nil end
    local from = from_sun or clock(first)
    local to = to_sun or clock(last)
    -- Fixed, a window across midnight could hold hours the real one does not.
    if not from or not to or from >= to then
      ok = false
      return nil
    end
    return from .. "-" .. to
  end)
  if not ok or written:find("[^%w%s:,;%-]") then return nil end
  for word in written:gmatch("%a+") do
    if not M.ROUTER_WORDS[word] then return nil end
  end
  -- The parser drops a rule that starts with a holiday (unless a weekday list follows), and
  -- a grant left with no rule at all would reach it as no restriction: open at every hour.
  for rule in written:gmatch("[^;]+") do
    local head = rule:match("^%s*(%a+)")
    if not (head == "PH" or head == "SH") or rule:match("^%s*%a+%s*,%s*%u%l%f[^%a]") then
      return written
    end
  end
  return nil
end

-- What on a one-way's own tags gives a bicycle the direction against the traffic,
-- as `pipeline.variants.has_contraflow_tag` reads them: `oneway:bicycle` waived
-- (or reversed), an `opposite*` cycleway value, a reverse-direction grant.
M.CONTRAFLOW_ONEWAY_BICYCLE = { no = true, ["false"] = true, ["0"] = true, ["-1"] = true }
M.REVERSE_GRANT = { yes = true, designated = true, permissive = true }

--- Whether a one-way's own tags speak for the direction against its traffic:
-- they grant contraflow, or carry a `bicycle:backward:conditional`, which is the
-- mapper's statement about that direction and no other.
function M.speaks_for_reverse(tags)
  if M.CONTRAFLOW_ONEWAY_BICYCLE[tags["oneway:bicycle"]] then return true end
  if M.REVERSE_GRANT[tags["bicycle:backward"]] or M.REVERSE_GRANT[tags["vehicle:backward"]] then
    return true
  end
  if tags["bicycle:backward:conditional"] ~= nil then return true end
  for _, key in ipairs(M.CYCLEWAY_KEYS) do
    local value = tags[key]
    if value ~= nil and value:sub(1, #"opposite") == "opposite" then return true end
  end
  -- A lane whose own `:oneway` runs against the traffic (`M.contraflow_reverse`).
  if M.side_against_traffic(tags, "left") or M.side_against_traffic(tags, "right")
    or M.side_two_way(tags, "left") or M.side_two_way(tags, "right") then
    return true
  end
  return false
end

--- Resolve conditional access onto the directional keys Valhalla reads.
--
-- On a one-way for motor traffic the undirected `bicycle:conditional` speaks
-- for the traffic's direction only, and the reverse is not widened from it
-- unless the way itself speaks for the reverse (`speaks_for_reverse`). Written
-- as `bicycle:backward`, the widening is read by upstream as a second
-- direction: Pulaski Highway (`highway=trunk`, `oneway=yes`, `bicycle=no`,
-- `bicycle:conditional=yes @ (Sa-Su dawn-dusk; PH dawn-dusk)`) came out
-- rideable both ways on the standard, weekend and e-bike graphs, a remap
-- artifact and not a contraflow lane (contraflow review r1). `forward` and
-- `backward` are relative to the one-way's direction in upstream's reading,
-- `oneway=-1` included, so `backward` is the reverse on every one-way.
function M.remap_conditional_access(tags)
  local out = {}
  -- The undirected conditional applies to both directions unless a directional
  -- one is present for that direction, which is the wiki's own precedence.
  local both = tags["bicycle:conditional"]
  local reverse_closed = M.is_motor_oneway(tags) and not M.speaks_for_reverse(tags)
  -- An undirected grant alone is the router's to time (see above ACCESS_RANK).
  local timed = both ~= nil and tags["bicycle:forward:conditional"] == nil
    and tags["bicycle:backward:conditional"] == nil
  local written

  for _, side in ipairs({ "forward", "backward" }) do
    local key = "bicycle:" .. side
    local conditional = tags[key .. ":conditional"] or both
    if side == "backward" and reverse_closed then conditional = nil end
    if conditional and timed then
      local base = tags[key] or tags.bicycle
      local resolved = M.least_restrictive(base, conditional)
      if resolved and resolved ~= base and M.ROUTER_GRANTS[resolved] then
        local windows, always = {}, false
        for _, branch in ipairs(M.parse_conditional(conditional)) do
          if M.ROUTER_GRANTS[branch.value] then
            -- A bare value with no condition reads as unconditional, as before.
            if branch.condition == nil then always = true end
            windows[#windows + 1] = M.router_window(branch.condition) or false
          end
        end
        local readable = #windows > 0
        for _, window in ipairs(windows) do
          if not window then readable = false end
        end
        if always then
          out[key] = resolved
        elseif readable then
          out[key] = resolved
          written = "yes @ (" .. table.concat(windows, "; ") .. ")"
        end
      elseif resolved and resolved ~= base then
        out[key] = resolved
      end
    elseif conditional then
      -- Nothing is recorded about the condition here. An earlier version wrote
      -- `rm:access_conditional_<side>` for phase 3 to report on, and the entry
      -- point stripped it three lines later, before anything could read it: a
      -- write with no reader, and a comment claiming a consumer that does not
      -- exist. The source tag is still on the way in the extract, which is where
      -- phase 3's reporting will read it from when there is something to report
      -- it to.
      local base = tags[key] or tags.bicycle
      local resolved = M.least_restrictive(base, conditional)
      if resolved and resolved ~= base then
        out[key] = resolved
      end
    end
  end
  if written and written ~= both then
    out["bicycle:conditional"] = written
  end

  return out
end

-- One foot, in metres. OSM's maxwidth is metres unless a unit says otherwise,
-- and the unit that appears here is feet: the wiki's own imperial form is
-- `5'6"`, with `3'`, `3 ft` and `3 feet` all in use.
M.FOOT_M = 0.3048

--- An OSM maxwidth value in metres, or nil if it cannot be read.
--
-- The earlier version was `tonumber((value:gsub("[^%d%.]", "")))`, which does
-- not fail on the forms it cannot read - it silently returns a different
-- number. `3'` came out as 3 rather than 0.91, and `1,5` as fifteen metres
-- rather than one and a half: both a bollard the Cargo preset should be charged
-- for, read as a gap wide enough to ignore.
--
-- Anything this cannot read returns nil and the node keeps upstream's own
-- reading, which is the direction to fail in. Converting a bollard to a gate
-- adds cost; refusing to convert one leaves the rider's route no more expensive
-- than Valhalla already makes it, so an unreadable value costs an unmodelled
-- squeeze rather than a detour around a barrier that is not there.
function M.parse_width_m(value)
  if type(value) ~= "string" then return nil end
  local text = (value:lower():gsub("%s", ""))

  -- Comma as the decimal separator: "1,5" is one and a half metres. Only when
  -- it separates digits and appears once, so a list like "1,5,2" is refused
  -- rather than guessed at.
  local whole, fraction = text:match("^(%d+),(%d+)$")
  if whole then text = whole .. "." .. fraction end

  -- Feet, with or without inches: 5'6", 3', 3ft, 3feet.
  local feet, inches = text:match([[^(%d+%.?%d*)'(%d+%.?%d*)"?$]])
  if not feet then
    feet = text:match([[^(%d+%.?%d*)'$]])
      or text:match("^(%d+%.?%d*)ft$")
      or text:match("^(%d+%.?%d*)feet$")
  end
  if feet then
    return tonumber(feet) * M.FOOT_M + (tonumber(inches) or 0) * M.FOOT_M / 12
  end

  -- Metres, with or without the unit spelled out.
  local metres = text:match("^(%d+%.?%d*)$") or text:match("^(%d+%.?%d*)m$")
  return metres and tonumber(metres) or nil
end

-- The barriers a bicycle is lifted over or squeezed through, made gates (see `remap_node`).
M.HARD_BARRIERS = { kissing_gate = true, stile = true, turnstile = true }

--- At a barrier node a bicycle may pass, write what clears upstream's `private` flag (see
-- `remap_node`): a private `motor_vehicle` as `no`, and a private `access` as `no` where the
-- node's own `bicycle` tag grants a bicycle (with `foot` given `access`'s old value where no
-- `foot` key speaks, so a pedestrian keeps the way). Not where a bicycle is refused or is
-- private itself (`access=private` and no grant). Only narrows. Returns whether it wrote.
function M.clear_private_at_node(tags, out)
  local granted = M.BICYCLE_LINK_GRANTS[tags.bicycle]
  if tags.bicycle ~= nil and not granted then return false end
  if not granted then
    for _, key in ipairs(M.WAY_ACCESS_KEYS) do
      if tags[key] ~= nil and not M.PERMISSIVE_ACCESS[tags[key]] then return false end
    end
  end
  local wrote = false
  if M.UPSTREAM_PRIVATE_ACCESS[tags.access] then
    if tags.foot == nil then out.foot = tags.access end
    out.access = "no"
    wrote = true
  end
  if M.UPSTREAM_PRIVATE_ACCESS[tags.motor_vehicle] then
    out.motor_vehicle = "no"
    wrote = true
  end
  return wrote
end

-- A plain `barrier=gate` a bicycle passes freely and wide (hunt 4 R4-2): no restriction on
-- `access`, `vehicle`, `bicycle` or `foot` (absent or permissive), no motor-vehicle key, no
-- `opening_hours` (a gate locked at night keeps its gate type, as before), no `locked` other
-- than `no` (a locked gate keeps its gate type), and no `maxwidth` or one of at least
-- NARROW_GAP_M. Its barrier tag comes off, so Valhalla reads a plain node
-- and Cargo's and Tandem's narrow-gap charge (core.presets CARGO_GATE_PENALTY_S) stays on
-- the cycle barriers, narrow bollards, kissing gates, stiles and turnstiles this remap makes
-- gates. Two such gates on the Anacostia Riverwalk (nodes 5243351984 and 812598638) sent
-- Cargo and Tandem onto cobbles, a sidewalk and side streets, 38-78% further. Asked "Should
-- the Cargo and Tandem barrier charge apply only to gaps under 1.5 m, stiles and cycle
-- barriers?", the owner, 2026-11-09: "Yes. Tandems regularly use that trail."
-- Valhalla charges `gate_cost` and `gate_penalty` together, only at a gate with no access
-- tag, so the 30 s every other ride type paid at such a gate (PLAN item 336(2), "maybe 30
-- seconds") goes too. Asked that on a decision card, "Can plain wide trail gates cost nothing
-- for every ride type?", the owner, 2026-11-09, chose "Free for everyone". Any tag Valhalla's
-- tagged_access reads with a restricting value already kept the charge off, and such a gate
-- is left exactly as it was. An unreadable `maxwidth` keeps the gate, as a bollard's keeps
-- upstream's reading.
M.GATE_FREE_KEYS = { "access", "vehicle", "bicycle", "foot" }
M.GATE_MOTOR_KEYS = {
  "motor_vehicle", "motorcar", "hgv", "motorcycle", "moped", "mofa",
  "bus", "taxi", "psv", "hov", "wheelchair",
}
function M.wide_open_gate(tags)
  if tags.barrier ~= "gate" or tags.opening_hours ~= nil then return false end
  if tags.locked ~= nil and tags.locked ~= "no" then return false end
  for _, key in ipairs(M.GATE_FREE_KEYS) do
    if tags[key] ~= nil and not M.PERMISSIVE_ACCESS[tags[key]] then return false end
  end
  for _, key in ipairs(M.GATE_MOTOR_KEYS) do
    if tags[key] ~= nil then return false end
  end
  if tags.maxwidth ~= nil then
    local width = M.parse_width_m(tags.maxwidth)
    if not width or width < M.NARROW_GAP_M then return false end
  end
  return true
end

--- Remap one node's tags.
function M.remap_node(tags)
  local out = {}

  -- gate_cost and gate_penalty apply only at gate nodes, while the narrow-gap
  -- furniture on trails here is overwhelmingly bollards and cycle barriers, for
  -- which Valhalla exposes no cost of its own. Mapping them onto the gate node
  -- type is what makes the Cargo preset's gate dial bite.
  -- gate_cost applies only where the node is a gate *and* carries no access
  -- tags: Valhalla multiplies the cost by (not tagged_access), and it sets
  -- tagged_access to 1 if *any* of access, motorcar, motor_vehicle, hgv, bus,
  -- taxi, psv, foot, wheelchair, bicycle, moped, mofa, motorcycle or hov is
  -- present, whatever the value says. Converting the barrier alone would leave
  -- the Cargo preset's dial inert on exactly the nodes it exists for.
  --
  -- Two lists, because they are two different questions.
  --
  -- A *permissive* value on a key that speaks about a bicycle grants nothing
  -- that an untagged node does not already grant, so clearing it changes no
  -- access and arms the cost. A restrictive value on those keys is left exactly
  -- alone: that is a real refusal, and clearing it would be this graph asserting
  -- a legal claim in the widening direction.
  --
  -- A key that speaks *only* about motor vehicles is cleared whatever its value,
  -- because it says nothing about whether a bicycle can pass the barrier, and it
  -- is the common case that made the dial inert - a trail bollard or cycle
  -- barrier tagged `motor_vehicle=no`. Checked through the real transform: the
  -- bicycle bit of access_mask is unchanged by the removal and tagged_access
  -- falls from 1 to 0.
  --
  -- `vehicle` is deliberately in neither list, though a round-3 note pairs it
  -- with motor_vehicle. It is not a motor-vehicle key - OSM's `vehicle` covers
  -- bicycles and upstream reads `vehicle=no` as barring them, so clearing it
  -- would widen bicycle access - and it appears nowhere in upstream's
  -- tagged_access test, so it was never what held the dial off. A node tagged
  -- `vehicle=no` alone already reaches tagged_access 0 on its own.
  -- `wheelchair` is likewise left alone: it is a statement about people on foot,
  -- and a residual tagged_access from one is accepted rather than laundered.
  local BICYCLE_ACCESS_KEYS = { "access", "bicycle", "foot" }
  local PERMISSIVE_NODE_ACCESS = { yes = true, permissive = true, designated = true }
  local MOTOR_VEHICLE_ONLY_KEYS = {
    "motor_vehicle", "motorcar", "hgv", "motorcycle", "moped", "mofa",
    "bus", "taxi", "psv", "hov",
  }

  local function clear_access_that_holds_off_gate_cost(out_table)
    for _, key in ipairs(BICYCLE_ACCESS_KEYS) do
      if PERMISSIVE_NODE_ACCESS[tags[key]] then
        out_table[key] = M.REMOVE
      end
    end
    for _, key in ipairs(MOTOR_VEHICLE_ONLY_KEYS) do
      if tags[key] ~= nil then
        out_table[key] = M.REMOVE
      end
    end
  end

  -- The gap a bollard has to leave before it is furniture a rider slows for
  -- rather than street decoration. A metre and a half is a loaded cargo bike or
  -- a trailer with room to spare; wider than that and there is nothing to
  -- charge for, so the node stays a bollard and keeps upstream's own reading.
  --
  -- What a gate costs is the ride type's (core.presets): the owner, 2026-11-08, "was intended
  -- just for Tandem, and possibly cargo too. Basically, bollards aren't huge deterrents in most
  -- cases." So every ride type but Cargo pays Valhalla's 30 s here and no penalty, and Cargo
  -- keeps its large one.
  --
  -- The barriers a bicycle is lifted over or squeezed through (`M.HARD_BARRIERS`: a kissing
  -- gate, a stile, a turnstile) are gates too (hunt T7, 2026-11-08). Upstream types a kissing
  -- gate as a bollard and leaves a bicycle through it free, and does not read a stile or a
  -- turnstile at all, so a cargo bike was routed through all three at no cost; PLAN item 345
  -- names them as the barriers a tandem cannot pass. As gates they cost every ride type the
  -- same small slow-down as a cycle barrier, and Cargo its large charge. Access is unchanged
  -- for a bicycle: a gate, like the plain node a stile was, leaves every mode its own tags.
  local barrier = tags.barrier
  if barrier == "cycle_barrier" or M.HARD_BARRIERS[barrier] then
    out.barrier = "gate"
    clear_access_that_holds_off_gate_cost(out)
  elseif barrier == "bollard" and tags.maxwidth then
    local width = M.parse_width_m(tags.maxwidth)
    if width and width < M.NARROW_GAP_M then
      out.barrier = "gate"
      clear_access_that_holds_off_gate_cost(out)
    end
  elseif M.wide_open_gate(tags) then
    out.barrier = M.REMOVE
  end

  -- A gate or bollard a bicycle passes that is private to motor traffic alone, or private
  -- with a bicycle granted by its own tag: Valhalla charges every costing
  -- `gate_cost + private_access_penalty` (450 s) at a gate or bollard flagged private
  -- (sif/dynamiccost.h, base_transition_cost), and upstream's `nodes_proc` reads the flag from
  -- `access` and `motor_vehicle` whatever `bicycle` says. So the two gates across car-free
  -- Beach Drive NW at about 38.9443 N (nodes 971094676 and 13314069319, `bicycle=yes`,
  -- `foot=yes`, `motor_vehicle=private`) cost every ride along it 480 s (hunt H2, T3, C3,
  -- 2026-11-08). The node twin of the marina's way (`M.private_to_motors_only`): the motor key
  -- is written `no`, a private `access` beside a bicycle grant is written `no` with `foot`
  -- kept, and the node stays closed to cars. A node the lines above made a gate has had its
  -- motor keys cleared already.
  if barrier ~= nil and out.barrier == nil then
    M.clear_private_at_node(tags, out)
  end

  if M.derives_signal(tags) then
    out.highway = "traffic_signals"
    -- Kept on the node for anything that reads the crossing's own scheme; the
    -- parser reads only `highway` (src/mjolnir/pbfgraphparser.cc, the node loop).
    if tags.highway == "crossing" and tags.crossing == nil then
      out.crossing = "traffic_signals"
    end
  end

  return out
end

-- FOLLOWUP-SIGNAL-DERIVE. Valhalla's parser sets a node's traffic-signal flag
-- from `highway=traffic_signals` and nothing else (src/mjolnir/pbfgraphparser.cc
-- at 3.9.1, `n.set_traffic_signal(tag.second == "traffic_signals")`), so a
-- signalised trail crossing mapped the other two ways OSM maps one read "no
-- signal mapped" in the junction model (`core.junctions`):
--   * on the node, `highway=crossing` + `crossing=traffic_signals` (or
--     `crossing:signals=yes`), read here from the node's own tags;
--   * on the crossing way alone, which the transform never sees with the road
--     it crosses, so the rebuild marks the shared node `rm:crossing_signal=yes`
--     (`pipeline.signals`) and this reads the mark.
-- The node becomes `highway=traffic_signals` only where it says nothing else
-- about its control: no other `highway` value (a stop or give-way sign is left
-- alone) and no `crossing` value that says there is no signal.
M.SIGNAL_MARK = "rm:crossing_signal"
-- OSM's wiki: `uncontrolled` and `unmarked` crossings have no traffic signals. A
-- contradiction is read as no signal, the reading the model had before.
M.NOT_SIGNALISED = { uncontrolled = true, unmarked = true, no = true, informal = true }
-- Upstream's `nodes_proc` reopens a `highway=crossing` node to bicycles when its
-- `bicycle` value maps to 0 ("do not shut off bike access if there is a highway
-- crossing"), and these are the values that map to 0 in its `bicycle_node`.
-- Rewriting such a node's class would close the road through it to bicycles, so
-- it keeps `highway=crossing` and no signal.
M.CROSSING_REGRANTS_BICYCLE = { no = true, none = true }

function M.signalised_crossing(tags)
  local crossing = tags.crossing
  if crossing == "traffic_signals" then
    return tags["crossing:signals"] ~= "no"
  end
  return tags["crossing:signals"] == "yes" and not M.NOT_SIGNALISED[crossing]
end

-- v0.10.0: a junction or crosswalk at a signal an agency lists (DDOT, Alexandria)
-- that OSM does not map, marked by the rebuild (`pipeline.agency_signals`). DC data
-- beats OSM (the owner, 2026-10-11), so this mark is a signal over what the node
-- itself says: an `uncontrolled` or `unmarked` crossing (a HAWK's crosswalk, as OSM
-- often still tags it) and a stop or give-way sign mapped on the junction node. Only
-- a crossing whose class upstream reopens to bicycles keeps it, as above.
M.AGENCY_SIGNAL_MARK = "rm:agency_signal"
M.AGENCY_OVERRIDES_CLASS = { crossing = true, stop = true, give_way = true }

function M.derives_signal(tags)
  local highway = tags.highway
  if tags[M.AGENCY_SIGNAL_MARK] == "yes" then
    if highway == "crossing" and M.CROSSING_REGRANTS_BICYCLE[tags.bicycle] then return false end
    return highway == nil or M.AGENCY_OVERRIDES_CLASS[highway] == true
  end
  if highway ~= nil and highway ~= "crossing" then return false end
  if M.NOT_SIGNALISED[tags.crossing] or tags["crossing:signals"] == "no" then return false end
  if highway == "crossing" and M.CROSSING_REGRANTS_BICYCLE[tags.bicycle] then return false end
  if tags[M.SIGNAL_MARK] == "yes" then return true end
  return highway == "crossing" and M.signalised_crossing(tags)
end

-- The one forbidden write a node may make: its class to a signal. `highway` on a
-- way sets hierarchy, shortcuts and the road-class factor; on a node the parser
-- reads it only for the signal, stop and give-way flags (and `motorway_junction`).
M.NODE_WRITES_ALLOWED = { highway = "traffic_signals" }

--- Whether a set of remapped tags is safe to apply.
-- A border-control node exists to be charged for, not to refuse passage: a
-- mapping that denied bicycle access there would make every state crossing
-- unroutable rather than merely costly.
function M.denies_bicycle_at_border(tags, remapped)
  if tags.barrier ~= "border_control" then return false end
  local merged = {}
  for k, v in pairs(tags) do merged[k] = v end
  for k, v in pairs(remapped) do
    if v == M.REMOVE then merged[k] = nil else merged[k] = v end
  end
  return merged.bicycle == "no" or merged.access == "no"
end

-- Attributes this remap must never write, asserted by the test suite rather
-- than left to review. (A bare `maxspeed` reaches it already rewritten to an
-- explicit mph by the rebuild, review RL-5: see the header.)
M.FORBIDDEN_KEYS = { highway = true, maxspeed = true }

M.NARROW_GAP_M = 1.5

-- The stress penalty's value, and the bicycle values it may replace: the ones
-- upstream's own `bicycle` table maps to plain access, so the swap changes the
-- cost and nothing about who may ride.
M.STRESS_PENALTY_BICYCLE = "use_sidepath"
-- The `access` / `vehicle` values that keep the public off a way whatever OSM's own
-- `bicycle=use_sidepath` says (`routemaker.facility.KEEPS_PUBLIC_OUT`, held
-- equal by tests/test_facility.py): no public access, and upstream's own closing values
-- (`ACCESS_CLOSES`), over which it reads `use_sidepath` as a grant.
M.USE_SIDEPATH_CLOSING_ACCESS = {
  no = true, private = true, military = true, restricted = true, permit = true,
  agricultural = true, forestry = true, discouraged = true, emergency = true, psv = true,
}
M.PENALISABLE_BICYCLE = { yes = true, designated = true, permissive = true }

-- The road classes upstream's highway table opens to a bicycle when the way
-- says nothing about bicycles (`bike_forward = "true"`). An allow list rather
-- than a list of the barred classes, so a class this file does not know -
-- `construction`, or one a future upstream adds - fails closed: the penalty
-- is simply not written there. It never includes `MOTOR_ONLY_HIGHWAY`, and
-- tests/lua/test_graph_entry.lua holds it equal to upstream's table.
M.BICYCLE_BY_DEFAULT_HIGHWAY = {
  trunk = true, trunk_link = true, primary = true, primary_link = true,
  secondary = true, secondary_link = true, tertiary = true, tertiary_link = true,
  unclassified = true, residential = true, residential_link = true,
  living_street = true, service = true, road = true, track = true,
  cycleway = true, path = true, steps = true,
}

--- Whether the use_sidepath penalty may replace this way's bicycle value.
--
-- The guard the stress penalty is written with. See the comment at its call
-- in `remap_way`.
function M.may_penalise(tags, bicycle)
  return M.PENALISABLE_BICYCLE[bicycle]
    or (
      bicycle == nil
      and M.BICYCLE_BY_DEFAULT_HIGHWAY[tags.highway]
      and M.access_is_unrestricted(tags)
      and not M.physically_closed(tags)
    )
    or false
end

-- The stress tiers the penalty lands on: LTS 3 and 4, the two the classifier
-- says most adults will not ride in mixed traffic.
M.STRESS_PENALTY_TIER = 3

-- The tier that costs more again (see `remap_way`): LTS 4, and so 5, at the
-- graph's top speed (kph) and lane count.
M.GRADED_TIER = 4
M.GRADED_SPEED = "140"
M.GRADED_LANES = "15"

--- What a known hazard is priced at (`rm:hazard`, see `remap_way`): the derived values
-- with the tier raised to `GRADED_TIER` and no half step, where the way has a tier
-- below it and is not trail-class (a cobbled path keeps its own price). A higher tier
-- (4.5, Avoid) keeps its own marks. The table passed in is never changed.
-- @param derived table: the rm:* values
-- @return table
function M.hazard_priced(derived)
  if not derived.hazard or derived.is_trail_class or derived.stress_tier == nil
    or derived.stress_tier >= M.GRADED_TIER then
    return derived
  end
  local priced = {}
  for key, value in pairs(derived) do priced[key] = value end
  priced.stress_tier = M.GRADED_TIER
  priced.stress_half = false
  return priced
end

-- A ridden sidewalk's practical speed (kph; see `remap_way`, `rm:sidewalk`), which sets
-- the roadway stress Valhalla prices a sidewalk's or crosswalk's use at.
M.SIDEWALK_SPEED = "90"
-- `rm:sidewalk`'s value for a sidewalk priced above an LTS 4 road (routemaker.sidewalks).
M.LAST_RESORT_SIDEWALK = "last_resort"
-- `rm:sidewalk`'s value for a sidewalk that is a connector (routemaker.sidewalks.CONNECTOR): a
-- link where a bike way stops, or a walk beside no road, such as one joining two cul-de-sacs.
-- Priced as any link is, and traced as the footway it is, not as a sidewalk (the owner,
-- 2026-12-10: "Make sure not to skip connectors ... There are short connectors between
-- Cul-De-Sacs in the suburbs which tend to be fine for rides"): `footway=sidewalk` comes off,
-- since Valhalla prices a sidewalk's use as a road's (sif/bicyclecost.cc, 3.9.1).
M.CONNECTOR_SIDEWALK = "connector"
-- `rm:sidewalk`'s value for a sidewalk a rater rates a side path (routemaker.sidewalks.SIDEPATH).
M.SIDEPATH_SIDEWALK = "sidepath"

-- Half steps' marks (see `remap_way`): 3.5's practical speed (kph) and lanes
-- each way, between a road's own and LTS 4's `GRADED_*`, and 2.5's lanes.
M.HALF_GRADED_SPEED = "90"
M.HALF_GRADED_LANES = "11"
M.HALF_LOW_LANES = "10"

--- A speed tag as whole km/h ("50", "35 mph", "35mph"), or nil when it is not a
-- number (none, walk, signals, a range).
-- @param value string|nil
-- @return number|nil
function M.speed_kph(value)
  if type(value) ~= "string" then return nil end
  local number, unit = value:match("^%s*(%d+%.?%d*)%s*(%a*)%s*$")
  number = tonumber(number)
  if number == nil then return nil end
  if unit == "mph" then return math.floor(number * 1.609344 + 0.5) end
  if unit == "" or unit == "kmh" or unit == "kph" then return math.floor(number + 0.5) end
  return nil
end

--- The marks a half step adds (`rm:stress_half`): 3.5 the LTS 3 penalty plus
-- an intermediate speed and lane count; 2.5 an intermediate lane count; 1.5 and
-- 4.5 nothing (4.5 is LTS 4's own marks, already written). Never on a
-- trail-class or facility-neutral way, and never where the way is not open to a
-- bicycle: the 3.5 marks need the penalty to be there, and 2.5's need what the
-- penalty would need (`M.may_penalise`), so neither opens a way.
-- @param tags table: the way's OSM tags
-- @param derived table: the rm:* values
-- @param out table: what `remap_way` has written so far
-- @return table: the keys to write
function M.half_step_marks(tags, derived, out)
  local marks = {}
  if not derived.stress_half or derived.stress_tier == nil then return marks end
  if derived.is_trail_class or derived.facility_neutral then return marks end
  local bicycle = out.bicycle or tags.bicycle
  if derived.stress_tier == M.STRESS_PENALTY_TIER and bicycle == M.STRESS_PENALTY_BICYCLE then
    -- Never below the road's own speed: a 3.5 road posted over 90 km/h (56 mph)
    -- keeps its own, so the mark only ever raises the price.
    local own = M.speed_kph(tags["maxspeed:practical"]) or M.speed_kph(tags.maxspeed)
    local floor = tonumber(M.HALF_GRADED_SPEED)
    marks["maxspeed:practical"] = tostring(math.max(own or 0, floor))
    marks["lanes:forward"] = M.HALF_GRADED_LANES
    marks["lanes:backward"] = M.HALF_GRADED_LANES
  elseif derived.stress_tier == M.STRESS_PENALTY_TIER - 1 and bicycle ~= "no"
    and M.may_penalise(tags, bicycle) then
    marks["lanes:forward"] = M.HALF_LOW_LANES
    marks["lanes:backward"] = M.HALF_LOW_LANES
  end
  return marks
end

-- "Legal but avoid", and the write that carries it (see `remap_way`).
M.AVOID_TIER = 5
M.AVOID_SERVICE = "alley"

--- An alley as OSM maps it, as distinct from the tier-5 roads this file marks
-- `service=alley` for the entry charge (`M.AVOID_TIER`).
function M.is_real_alley(tags)
  return tags.highway == "service" and tags.service == M.AVOID_SERVICE
end

-- --- Facility ------------------------------------------------------------------
--
-- The owner's order (2026-09-27, quoted in `routemaker.facility`): off-road
-- paths first, protected lanes next, painted lanes well behind them, ordinary
-- streets last, and sharrows counting for nothing.
-- The class is computed once, in Python (`routemaker.facility`), written onto
-- the segment table, and handed here as `rm:facility`. What this does with it
-- is choose, for each class, the cycle-lane state Valhalla's bicycle costing
-- prices it at (sif/bicyclecost.cc, 3.5.1 to 3.9.1; `u` is the request's use_roads):
--
--   highway=cycleway, any class: as upstream, `0.8u`       (no pedestrians)
--   off-road footpath or path:  segregated, `0.1 + 0.9u`   (upstream: 0.2 + u)
--   protected, on the roadway:  track,      `(0.15 + 0.6u) * stress`
--   car-free road (a path):     track,      `(0.15 + 0.6u) * stress`
--   painted lane:               shared,     `(0.9 + 0.05u) * stress`
--   sharrow, ordinary street:   none,       `1.0 * stress`
--
-- `stress` is the roadway term, below 1 on a slow street and above it on a
-- fast one. Upstream's own reading would price a painted lane at
-- `0.4 + 0.45u`, within a few per cent of a protected lane on the same street,
-- which is not the wide gap the owner asked for, and an off-road path open to walkers at
-- `0.2 + u`, dearer than a protected lane; both are moved. What is not moved,
-- because nothing but an access tag could move it: upstream prices every
-- `highway=cycleway` it reads as closed to pedestrians at `0.8u`, and DC maps
-- most of its protected lanes as exactly that, so a separately mapped
-- protected lane and an off-road cycleway tie. Writing `foot=yes` would
-- separate them and is an access claim; it is not written.
--
-- The writes are comfort signals the costing reads and nothing user-facing
-- reads: `segregated` on a trail-class way is read by upstream's transform for
-- its cycle-lane state and for nothing else, and the roadway rewrites only move
-- a value between the three cycle-lane classes upstream reads, every one of
-- which it already reads as bicycle access (`shared`, `dedicated`,
-- `separated`), or remove one only where the way is open to a bicycle without
-- it. So none of them can open or close a way.

-- The roadway values that name a cycle lane of one of upstream's three classes,
-- other than the contraflow ones: `opposite*` also carries access against a
-- one-way's traffic (upstream's `bike_reverse`) and is never touched.
M.LANE_VALUES = { lane = true, buffered_lane = true }
M.TRACK_VALUES = { track = true }
M.SHARED_VALUES = { shared_lane = true, shared = true, share_busway = true }

-- The value a painted lane is rewritten to: upstream's shared class.
M.PAINTED_LANE_VALUE = "shared_lane"

--- Whether a roadway's cycle-lane values may be moved or removed.
--
-- Upstream opens a way to bicycles in both directions when both sides (or
-- `:both`) carry a lane of any class, over `bicycle=no` if need be, so a
-- removal there could close a way. Only where nothing but the road class
-- decides access, and the class opens it anyway.
function M.lanes_may_move(tags)
  return not M.TRAIL_CLASS_HIGHWAY[tags.highway]
    and M.BICYCLE_BY_DEFAULT_HIGHWAY[tags.highway]
    and (tags.bicycle == nil or M.PENALISABLE_BICYCLE[tags.bicycle])
    and M.access_is_unrestricted(tags)
    or false
end

M.TRAIL_CLASS_HIGHWAY = {
  cycleway = true, footway = true, path = true, pedestrian = true,
  bridleway = true, steps = true,
}

--- Rewrite each cycleway key's value through `rewrite(value)`.
local function rewrite_lanes(tags, out, rewrite)
  for _, key in ipairs(M.CYCLEWAY_KEYS) do
    local value = tags[key]
    if value ~= nil then
      local new = rewrite(value)
      if new ~= nil and new ~= value then out[key] = new end
    end
  end
end

function M.apply_facility(tags, derived, out)
  local facility = derived.facility
  if derived.facility_neutral then
    -- The no-trail variant, which Mass Ride routes on. The owner, 2026-09-27:
    -- "Mass rides don't need to consider these. Even protected bike lanes
    -- aren't used." A field of hundreds takes the general roadway, so no lane
    -- of any class makes a street cheaper for it.
    if M.lanes_may_move(tags) then
      rewrite_lanes(tags, out, function(value)
        if M.LANE_VALUES[value] or M.TRACK_VALUES[value] or M.SHARED_VALUES[value] then
          return M.REMOVE
        end
      end)
    end
    return
  end
  if facility == nil then return end

  if M.TRAIL_CLASS_HIGHWAY[tags.highway] then
    -- Only where the mapper has not said, and never a cycleway key.
    if tags.segregated == nil and facility == "path" then
      out.segregated = "yes"
    end
    return
  end

  if facility == "path" then
    -- A road closed to motor traffic (for good, or for the weekend on the
    -- weekend graph). Only where the way is already open to a bicycle by its
    -- own tags: the Python class is computed from those same tags, and this
    -- repeats the check at the write. Sharrows count for nothing here as
    -- anywhere, so they are taken off first - Beach Drive NW's weekend span is
    -- tagged `cycleway=shared_lane`, and a sharrow left on it priced the
    -- closed road as a street. `cycleway=track` is then written only where no
    -- side is spoken for by anything else, as the tier-1 write it replaces was.
    if
      M.BICYCLE_BY_DEFAULT_HIGHWAY[tags.highway]
      and (
        M.PENALISABLE_BICYCLE[tags.bicycle]
        or (tags.bicycle == nil and M.access_is_unrestricted(tags) and not M.physically_closed(tags))
      )
    then
      local spoken = false
      for _, key in ipairs(M.CYCLEWAY_KEYS) do
        local value = tags[key]
        if M.SHARED_VALUES[value] then
          out[key] = M.REMOVE
        elseif value ~= nil and value ~= "" then
          spoken = true
        end
      end
      if not spoken then out.cycleway = "track" end
    end
    return
  end

  if not M.lanes_may_move(tags) then return end
  rewrite_lanes(tags, out, function(value)
    if M.SHARED_VALUES[value] then return M.REMOVE end
    if M.LANE_VALUES[value] then
      -- A painted lane with a physical separation tagged is protected.
      if facility == "protected" then return "track" end
      return M.PAINTED_LANE_VALUE
    end
  end)
end

--- Spell `cycleway:both` out as the two sides upstream prices.
--
-- Upstream's transform reads `cycleway:both` for access (both sides carrying a
-- lane opens a way both ways) and never for the cycle-lane state the costing
-- prices: that comes from `cycleway`, `cycleway:right` and `cycleway:left`
-- alone. So a street mapped `cycleway:both=track` was priced as a street with
-- no lane at all - 308 ways in the DC box. Copying the value (after the
-- facility rewrite above) onto a side nobody has spoken for changes the price
-- and nothing else: the access override reads both sides already, and it is
-- satisfied the same way by the copy. Only a painted lane or a track (a
-- sharrow counts for nothing), never a contraflow value (`opposite*` also
-- carries access against a one-way's traffic), and only where the facility
-- rewrite may move lanes at all (`lanes_may_move`: never a trail-class way,
-- nor a way whose own tags restrict access).
function M.split_both(tags, out)
  local original = tags["cycleway:both"]
  if not (M.LANE_VALUES[original] or M.TRACK_VALUES[original]) then return end
  if not M.lanes_may_move(tags) then return end
  local both = out["cycleway:both"] or original
  if both == M.REMOVE then return end
  for _, key in ipairs({ "cycleway:left", "cycleway:right" }) do
    if tags[key] == nil and out[key] == nil then out[key] = both end
  end
end

--- Spell a two-way lane or track on one side of a two-way road out as both sides.
--
-- The two-way-road counterpart of `M.split_both` (hunt 3, stress 1). The
-- classifier (`routemaker.tags._directions`) lets a side whose own
-- `cycleway:<side>:oneway=no` makes it a two-way lane or track serve both
-- directions of a two-way road, so `cycleway:right=track` +
-- `cycleway:right:oneway=no` on a 30 mph road is LTS 1 and priced as a
-- protected facility. Upstream prices each direction from its own side
-- (`cycleway:right` forward, `cycleway:left` reverse) and never reads
-- `cycleway:<side>:oneway=no` on a two-way road, so the reverse was priced as a
-- road with no lane. Copying the side's value (after the facility rewrite) onto
-- the other side's key, where no key speaks for that side, changes the price and
-- nothing else: a two-way road is already open both ways. Read at the key the
-- value came from, only a painted lane or a track, only where
-- `lanes_may_move`, and never on a one-way (`M.side_two_way` handles that as
-- contraflow access). Where the other side's own key is tagged (`no`, say),
-- that key is left alone and upstream still prices that direction from it,
-- narrower than the classifier, which takes the two-way side as well.
M.OTHER_SIDE = { left = "right", right = "left" }

function M.split_two_way_side(tags, out)
  if not M.lanes_may_move(tags) or M.is_motor_oneway(tags) then return end
  for _, side in ipairs({ "left", "right" }) do
    local own = "cycleway:" .. side
    local other = "cycleway:" .. M.OTHER_SIDE[side]
    for _, key in ipairs(M.CYCLEWAY_SIDE_KEYS[side]) do
      local value = tags[key]
      if value ~= nil and value ~= "" then
        if key == own and (M.LANE_VALUES[value] or M.TRACK_VALUES[value])
          and tags[key .. ":oneway"] == "no"
          and tags[other] == nil and out[other] == nil then
          local now = written(tags, out, key)
          if now ~= nil then out[other] = now end
        end
        break
      end
    end
  end
end

return M
