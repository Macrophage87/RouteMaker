# Map builds in pieces: the plan

The owner wants the map to grow toward the whole United States. Today every rebuild prepares the
whole map in one process, then builds the eight Valhalla graphs from it. Preparation's memory
grows with the map. This plan prepares the map in pieces of similar size and joins them before
one graph build, so routes cross every cut and riders never see one.

**When:** after the West Virginia and Delmarva map (the owner, 2026-12-23: "We'll build this
after the WV and delmarva map"). Only the groundwork at the end is built.

## The pieces

**35 pieces cover the lower 48, 14 of them the East Coast**
([`chunked-build/pieces.json`](chunked-build/pieces.json)). Each is a group of whole counties with
1.4 to 1.6 million OSM ways to prepare, so any piece fits the same machine.

- **Metros stay whole, across state lines** (the owner, 2026-12-23, proposed metro by metro).
  The one exception is Queen Anne's County, MD: its only direct link to Baltimore is the Bay
  Bridge, so it goes with the Delmarva.
- **Cuts go where few roads cross.** Counted from Census roads for DC, Pittsburgh, Virginia, West
  Virginia and the Delmarva: states cut 1,061 roads, single metros 2,444, groups of
  neighboring metros 701.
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
   border. They can't be the same size, since a phone loads a download whole (about 35 MB at
   most) and DC-Baltimore alone is about two of them.

## The three phases

**No strip of overlap, however wide, makes a piece exactly equal to the whole map.** Some rules
follow connected roads without limit, compare every way, or number rows in map order. Six such
rules run on small made-up inputs with a cut all gave a wrong answer. So the build has three phases.

1. **Before, whole map:** clip; way order; state outlines; route relations; closed gates and
   private paths; traffic-count matching (roads compete for a count); matching overrides to
   ways; hazard streets by name; trail names outside golf courses.
2. **Each piece, with its strip:** tags and geometry; urban share and Census counts; agency
   roads, pavement and ratings; state and stress of each way; overrides; closures, short links,
   sidewalks and stations; signals; roadside marks.
3. **After, whole map:** `short_paths_to_hide`, `trail_link_sidewalks`, `street_links` and
   `side_path_crossings`; the variant extracts; segment rows, in map order; minted ids; trail and
   calm runs, bridges, bikeshare corridors and the bike network; floors, checks and reports; the
   eight graphs.

**The strip:** 5 km around the piece's own ways, whole ways only, plus six connected sidewalks
and every way beside an agency line one of its own ways touches. The longest stack of
distance-limited rules is about 2 km; 5 km is our default, unmeasured. Preparing one piece at
5 km and at 10 km must agree.

**Ownership:** the county holding a way's middle vertex owns it. On a shared line the lowest FIPS
code wins; outside every county, the nearest. Nodes and relations are never owned: they are
written once, from the source. Pieces are cut from the clipped file, never the merged one.

## A spot queue

Each piece is one job on a 32 GB spot machine (the owner, 2026-12-23: similar memory "so they
could be rebuilt in a spot instance queue"). Estimates until a piece is measured: 17 to 22 GB
at peak and about an hour.

- Inputs and results sit in S3, named by a hash of the inputs, reference data and code. A result
  that exists is not made again. The "done" marker is written last.
- A machine taken back gets two minutes' notice, so its piece simply runs again.
- A weekly OSM refresh changes nearly every piece. Skipping helps a new area, a small fix or a
  retry.

## What this does not solve

**About half the work stays outside the queue,** on one machine that grows with the map. Scaled
straight up from the 2026-12-18 build, the lower 48 would need about 30 hours, 350 GB of memory
and 330 GB of disk for the before and after phases. The after phase must hold compact records in place
of full ways, and the graph build must be measured at size, before the map goes national.
Graphs built apart do not join where regions touch: a grid cut in two and tiled apart
matched the whole in 0 of 29 tiles. Two islands with no road between them did match.

Splitting saves little time today: with the slow database steps fixed, perhaps half an hour.
Its gain is memory. The West Virginia and Delmarva build is counted at 3.8 million ways and should
still fit one box.

## Steps

1. **Measure:** peak memory and time per stage on the West Virginia and Delmarva build.
2. **Steady order:** fix the results that depend on row ids, group numbers or an unbroken tie, in
   their own release, since fixing them may change the map once.
3. **The proof test,** before any split: a small map prepared whole and in pieces must match in
   every segment column, extract and report. A strip of zero must fail. It stays in the suite,
   so a new rule that reaches too far is caught.
4. **Florida apart from the rest:** no road joins them, so it tests the three phases alone.
5. **DC-Baltimore as one piece,** measured, then the Potomac cut and the Pennsylvania line on real
   data. Zero differences allowed.
6. **The store and the queue.**
7. **Compact records** for the after phase, then the graph build measured over several states.
8. **Grow outward** from today's map: Pennsylvania and New York, New England, the Carolinas,
   Georgia and Florida, then west. A suggestion. Each area still needs its state law, road data,
   ratings, closure sources and 311 links.

## Groundwork already built

`src/pipeline/chunks.py` dates from an earlier plan that made each state a piece. Nothing in it
changes a build: every rebuild is the whole map, slot 0.

- **State pieces** (`MERGED_CHUNKS`, `chunk_of`) are replaced by the county list in step 4.
- **Minted-id slots:** a county piece would take a slot from `SPLIT_CHUNK_SLOTS` (73 to 255), in a
  fixed table. Minting after the join, in slot 0, gives the same ids as today and needs none.
- **Floors** (`floors_for`) are checked on the joined map, as today.
