# Map builds in pieces: the plan

The owner wants the map to grow toward the whole United States. Today every rebuild prepares the
whole map in one process, then builds the eight Valhalla graphs from it. Preparation's memory
grows with the map. This plan would prepare the map in pieces of similar size and join them before
one graph build, so routes cross every cut and riders never see one.

**When:** decided near 15 million OSM ways; the next map has about 3.8 million. The owner picked
"Slim first, decide later" on 2026-12-23, replacing "We'll build this after the WV and delmarva
map" from that morning. Only the groundwork at the end is built.

## First, a slimmer build

A comparison of ten approaches on 2026-12-23 found that memory goes to how each way is stored. One
whole-map rule, run on made-up ways, would need about 190 GB for the lower 48 as stored today and
about 16 GB reading flat files, in the same Python. A Rust rewrite alone would save only 1.7
times. With ways in flat files, one whole-map build of the lower 48 might take about 27 hours with
rating and closures on eight processors, or 44 on one, against about 24 in pieces. It needs no
join and no proof that pieces match, though some rules would run by map tile with a margin. All
are estimates. In order:

1. Record each step's highest memory, and cut the two rules that listed every node
   (`divided.median_uturns`, `sidewalks.trail_crossings`). Done for v0.48.0.
2. Read the numbers from the West Virginia and Delmarva build. If it fits, stop there for now.
3. Build the eight graphs as separate spot jobs, from the finished extracts.
4. Keep ways in flat files, and run rating and closures on several processors.
5. Then decide on pieces. They win if rating and closures still take over six hours on eight
   processors (our default).

## The pieces

**35 pieces cover the lower 48, 14 of them the East Coast**
([`chunked-build/pieces.json`](chunked-build/pieces.json)). Each is a group of whole counties with
1.4 to 1.6 million OSM ways to prepare, so any piece should fit the same machine
(an estimate).

- **Metros stay whole, across state lines** (the owner, 2026-12-23, proposed metro by metro).
  The one exception is Queen Anne's County, MD: its only direct link to Baltimore is the Bay
  Bridge, so it goes with the Delmarva.
- **Cuts go where few roads cross.** Counted from Census roads for DC, Pittsburgh, Virginia, West
  Virginia and the Delmarva: states cut 1,061 roads, single metros 2,444, groups of
  neighboring metros 701 (an earlier six-piece grouping; the 35 pieces cut 10,605 across the
  lower 48).
- **Law and agency data stay by state,** applied way by way, so a piece may span states.
- **Size is measured in OSM ways, not road miles.** Pieces of at most 75,000 road miles differed
  38 times in ways. The target of 1.5 million is our default: the smallest tested at which
  every metro fits whole.

Rules for changing the list:

1. A county never moves once its piece is built, and no later solve moves it. Until then the list
   is a plan; solve the pieces outside the East again before building there.
2. Today's areas and the next ones fall in six of the 35, most only in part. Each grows
   into its place.
3. Offline downloads should nest: one or more whole downloads in a piece, none across a piece's
   border. They can't be the same size: a phone loads a download whole (about 35 MB at most, our
   default), and DC-Baltimore needs several. Today's don't nest yet: Frederick to Cumberland
   crosses into the Pittsburgh piece.

## The three phases

**No strip of overlap, however wide, makes a piece exactly equal to the whole map.** Some rules
follow connected roads without limit, compare every way, or number rows in map order. Six such
rules run on small made-up inputs with a cut all gave a wrong answer. So the build has three phases.

1. **Before, whole map:** clip; way order; state outlines; route relations; closed gates and
   private paths; traffic-count matching (roads compete for a count); matching overrides to
   ways; hazard streets by name; trail names outside golf courses.
2. **Each piece, with its strip:** tags and geometry; urban share and Census counts; agency
   roads, pavement and ratings; state and stress of each way; overrides; closures, short links,
   sidewalks and stations; signals; roadside marks. A side path's level is sent from before
   `rate_side_paths` steps it, or it would be stepped twice.
3. **After, whole map:** `short_paths_to_hide`, `trail_link_sidewalks`, `street_links` and
   `side_path_crossings`; the federal traffic-count (HPMS) match, then the traffic estimates,
   which pool counted streets across states; the variant extracts; segment rows, in map order;
   minted ids; trail and calm runs, bridges, bikeshare corridors and the bike network; floors,
   checks and reports; the eight graphs. The join stops unless every way has exactly one answer
   per graph: a lost way would silently keep its plain OSM tags.

**The strip:** 5 km around the piece's own ways, whole ways only, plus 13 connected sidewalks
and every way beside an agency line one of its own ways touches. The longest stack of
distance-limited rules is about 2 km; 5 km is our default, unmeasured. Preparing one piece at
5 km and at 10 km must agree.

**Ownership:** the county holding a way's middle vertex owns it. On a shared line the lowest FIPS
code wins; outside every county, the nearest. Nodes and relations are never owned: they are
written once, from the source. Pieces are cut from the clipped file, never the merged one.

## A spot queue

Each piece is one job on a spot machine (the owner, 2026-12-23: similar memory "so they could be
rebuilt in a spot instance queue"). 32 GB is our default. Estimates until a piece is measured: 17
to 22 GB at peak, and about an hour with the database steps fixed in #1894. AWS advises against
spot jobs of an hour or more, so if interruptions hurt, save progress between stages.

- Inputs and results sit in S3, named by a hash of the inputs, the piece's county list and strip
  width, the reference data and the code. A result that exists is not made again. The "done" marker is written last.
- A machine taken back gets two minutes' notice, so its piece simply runs again.
- A weekly OSM refresh changes nearly every piece. Skipping helps a new area, a small fix or a
  retry.

## What this does not solve

**About half the work stays outside the queue,** on one machine that grows with the map. Scaled
straight up from the 2026-12-18 build, with #1894's expected saving, the lower 48 would need
roughly 30 hours for the before and after phases, 350 GB of memory between stages and about 550 GB
at peak if the after phase still held full ways, and 330 GB of disk for the eight graphs alone. So
the after phase must hold compact records, and the graph build must be measured at size, before the
map goes national. Graphs built apart do not join where regions touch: a grid cut in two and tiled
apart matched the whole in 0 of 29 tiles. Two islands with no road between them did match.

Splitting saves little time today: with the slow database steps fixed, perhaps half an hour.
Its gain is memory, and only once the after phase holds compact records. The West Virginia and
Delmarva build is counted at 3.8 million ways and should still fit one box.

## Steps, if the pieces are built

1. **Steady order:** fix the results that depend on row ids, group numbers or an unbroken tie, in
   their own release, since fixing them may change the map once.
2. **The three phases and their proof test,** on small made-up maps before any real one: the
   county list, way ownership, the strip, and the before and after passes. A map prepared whole
   and in pieces must match in every segment column, extract and report, and a strip of zero must
   fail. The test stays in the suite, so a new rule that reaches too far is caught.
3. **Florida apart from the rest:** no road joins them, so it tests the three phases without a cut.
4. **DC-Baltimore as one piece,** measured, and prepared with a 5 km and a 10 km strip, which must
   agree. Then real cuts, whole against split: the Potomac and the Pennsylvania line, which lie
   inside planned pieces and are cut only as tests, and one real border, DC-Baltimore against
   Roanoke-Knoxville. Zero differences allowed.
5. **Compact records** for the after phase, then the graph build measured over several states.
6. **The store and the queue.**
7. **Grow outward** from today's map: Pennsylvania and New York, New England, the Carolinas,
   Georgia and Florida, then west. A suggestion. Aim for level 2 first, in as many places as
   possible, and build up as warranted (the owner, 2026-12-23 and 2026-12-27; docs/OPERATIONS.md,
   "When the map grows to a new area"). Level 1 needs the state's law, road data, ratings, 311
   links and its trails' land managers; level 2 adds every transit timetable and docked bikeshare.

## Groundwork already built

`src/pipeline/chunks.py` dates from an earlier plan that made each state a piece. Nothing in it
changes a build: every rebuild is the whole map, slot 0.

- **State pieces** (`MERGED_CHUNKS`, `chunk_of`) are replaced by the county list in step 2.
- **Minted-id slots:** a county piece would take a slot from `SPLIT_CHUNK_SLOTS` (73 to 255), in a
  fixed table. Minting after the join, in slot 0, gives the same ids as today and needs none.
- **Floors** (`floors_for`) are checked on the joined map, as today.
