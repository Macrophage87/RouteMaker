# Chunked map builds: the plan

The owner wants the map to grow toward the whole United States. Today every rebuild prepares
the whole map in one process (every way of every area held at once) and then builds the seven
Valhalla graphs from it. Preparation, not Valhalla, is what grows with area, and its memory is
the sum of the areas. This plan prepares the map in chunks and keeps one joint graph build.

This document describes the design, the proof that a cut changes nothing, and the slices of
work. The first slice (groundwork) is done; nothing in it changes a rebuild's output.

## The design

1. **A chunk is a state by default.** The table is `pipeline.chunks.MERGED_CHUNKS`; every
   state it does not name is its own chunk, keyed by its code (`va`, `fl`, `pa`, `wv`). No
   logic names a map area: a build's chunks are the chunks of its states
   (`pipeline.source.AREA_STATES`). Today's areas fall in five chunks: `dc-md`, `fl`, `pa`,
   `va` and `wv`. Western Maryland and Pittsburgh (`western-md-pittsburgh`, states MD, PA, WV)
   spans three of them: its Maryland counties are prepared with DC, Pennsylvania and West
   Virginia (Monongalia) alone, cut along the Mason-Dixon line and the PA/WV line, both land
   borders that the Great Allegheny Passage and many roads cross.
2. **Each chunk is prepared with an overlap strip of its neighbors, and that strip is the
   general answer for any cut.** Conflation, gated streets, through-networks, calm runs and
   long trails all follow roads across any line, so a chunk reads its neighbors' ways within a
   margin and keeps only the rows of its own ways. The strip works the same along a river or a
   land border, so a metro across a state line does not by itself call for a merge: across the
   US most large metros cross one (New York over NY, NJ and CT; Philadelphia over PA, NJ and
   DE; Chicago over IL and IN; St. Louis over MO and IL; Kansas City over MO and KS), and
   merging each would chain states into chunks the size of regions. A merge is the rare
   exception, for a state too small to be worth a chunk of its own: DC is merged with Maryland
   because DC is tiny and every side of it is Maryland but the Potomac. A cut along a river
   needs the narrowest strip, since every crossing is a bridge; a land-border cut is proved the
   same way (see "The land-border proof test"). Which chunk owns a way that crosses the line
   must be a fixed rule (see "Remaining slices").
3. **Results are stored by content fingerprint.** A chunk's prepared result (its segment rows,
   its share of each variant extract, its reports) is keyed by a fingerprint of its inputs: its
   states' extracts clipped to the chunk and strip, its reference data, its override rows and
   the code. A chunk whose fingerprint matches a stored result is not prepared again.
4. **One joint Valhalla graph build over all chunks.** The chunks' extracts are merged and the
   seven graphs are built once, as today. Valhalla tiles built apart do not fit together where
   regions touch, so the graph stays one build; only preparation is split. Measured on
   Valhalla 3.9.3 with synthetic road grids: one connected grid split at a line into west and
   east and tiled apart, against the same grid tiled whole, gave 0 of 29 tiles matching, with 7
   tile paths in both halves holding different content and tiles far from the line differing
   in hundreds of bytes; two islands with no road between them, tiled apart and copied
   together, matched the joint build tile for tile but for a two-byte per-build stamp, and 800
   of 800 routes were identical.
5. **The joint graph build's cost at multi-state and US size is unmeasured.** Today it builds
   DC, Maryland, Virginia, West Virginia and Florida's areas. Valhalla does build the whole
   planet in one run, but on machines with far more memory than the owner's PC, whose rebuild
   is capped at 8G. How the joint build's memory and time grow with more states, and whether
   a US build fits the PC or only the cloud box, is not known. A slice (below) measures it
   before more chunks are added.

## Groundwork (this slice)

- **The chunk table** (`src/pipeline/chunks.py`): `chunk_of(state)`, `chunks_of(states)`, and
  `whole_map(states)`, the whole map as one chunk, which is what every rebuild is today.
- **A minted-id range per chunk.** Border-control nodes (`pipeline.borders`) and the median
  U-turn relations (`pipeline.run.median_restrictions`) take ids from a reserved range above
  every id OSM has issued, from 2**40, with one counter. Chunks prepared apart would mint the
  same ids, so each chunk now owns a slot of the range: `id_range(slot, floor)` is
  `floor + slot * 2**32` and 2**32 ids on. A chunk's slot is the smallest FIPS code of its
  states (`dc-md` 11, `fl` 12, `pa` 42, `va` 51, `wv` 54), which never changes and never
  repeats. 2**32 ids a slot is our default (unmeasured); a state's minted ids are in the
  thousands. 256 slots of 2**32 fill exactly the node range from 2**40 to 2**41 - 1. The whole
  map is slot 0, which no FIPS code takes, so today's build mints exactly the ids it did.
- **Slots for split states.** FIPS codes take slots 1 to 72. Slots 73 to 255
  (`chunks.SPLIT_CHUNK_SLOTS`) are reserved for a state too large to prepare at once
  (California, Texas) and split into several chunks. Each split chunk's slot comes from a fixed
  table written once beside `MERGED_CHUNKS`, never from order, so it is the same in every
  build. A split chunk's key is the state's code and a part name (`ca-north`, `tx-houston`),
  and its floors are keyed by that key like any other chunk's. No state is split yet.
- **Floors per chunk.** `REBUILD_CALM_RUN_FLOORS` and `REBUILD_LONG_TRAIL_FLOORS` are whole-map
  counts. `chunks.floors_for(setting, chunk key)` reads either today's one pair (the whole map's
  floors, applied to the whole map only) or a mapping of chunk key to pair. A whole-map pair is
  never applied to one chunk, and a chunk with no floors of its own is refused, so a chunk is
  measured before it is built. VALIDATE_SEGMENTS reads the whole map's floors through it, with
  today's values.

How output is proved unchanged: `tests/test_chunks.py` holds slot 0's node and relation ids to
the old counter's (`SYNTHETIC_NODE_ID_FLOOR + i`, `SYNTHETIC_RELATION_ID_FLOOR + i`), the border
pass to the same nodes, and the floors read through the chunk lookup to the settings' own
values, (15000, 1200) and (6000, 2200). The only other behavior change is the node allocator's
exhaustion point for slot 0, at 2**32 ids instead of 2**40, which no build reaches.

## The Potomac proof test

Before any chunk is prepared apart for real, one test on the cloud box proves the cut changes
no rating:

1. Prepare Virginia (`va`) alone, with its overlap strip, and DC with Maryland (`dc-md`) alone,
   with its strip; merge the two results as the joint build would.
2. Prepare DC, Maryland and Virginia together, as today.
3. Compare every rating and every extract:
   - `staging.segment` ordered by `(osm_way_id, ordinal)`, every column but `id` (a bigserial
     that differs between builds), as one hash, and row by row where the hashes differ;
   - each variant extract, way by way: tags, node lists (minted ids compared by what they
     mean, the crossings table, since the chunks' slots differ from slot 0) and the relations;
   - the reports (closures, singletrack, overrides) as sorted text.
4. Expect zero differences. Any difference names a rule that reaches across the Potomac
   further than the strip, which widens the strip or moves that rule after the merge.

A route test on the joint graphs (the same requests before and after) confirms it end to end.

## The land-border proof test

The Potomac is the easy cut: every crossing is a bridge. Most cuts across the US are land
borders, where farm lanes, streets and trails cross anywhere. So the same test is run once on a
land border before any land-border cut is prepared apart for real: Pennsylvania (`pa`) beside
DC with Maryland (`dc-md`), cut along the Mason-Dixon line, which `western-md-pittsburgh`
already spans (the Great Allegheny Passage, US 219 and many local roads cross it). Steps 1 to 4 as above, with `pa` and `dc-md` and the strip each needs. Any
difference names a rule the strip must widen for, and the width that passes is the strip's
width for land borders.

## Remaining slices

1. **Per-stage timing and memory by chunk** (logging only): what each chunk costs, before any
   split, so the saving can be checked.
2. **Measure the joint graph build at size, before more chunks are added.** Build the seven
   graphs over several whole states (for example DC, MD, VA, WV and PA in full) on the box and
   record peak memory and time per graph; from that, estimate a US build and whether it fits
   the PC's 8G cap, the box, or neither. Until this is measured, no chunk is added beyond the
   areas already planned. Needs no split: it runs on today's whole-map build.
3. **Way ownership and the strip.** A fixed rule for which chunk owns a way that crosses a
   chunk's line (for example, the chunk of its first node's state), so everything the rebuild
   mints at the line is minted once, by the owner: the border-control nodes, and the median
   U-turn relations, whose from way, via node and to way can lie in two chunks (the owner of
   the via node's way mints it, say). The strip's width per rule, from the Potomac and
   land-border tests.
4. **Prepare one chunk.** Run FETCH_EXTRACT to VALIDATE_SEGMENTS for one chunk and its strip,
   with its own staging schema, its own slot and its own floors. Sentinels move per chunk too
   (the W&OD is Virginia's, the C&O and Wildlife Loop are `dc-md`'s).
5. **The Potomac and land-border proof tests** above, on the box.
6. **The chunk store.** Wire `pipeline.checkpoint_store` in, keyed by each chunk's content
   fingerprint, with a manifest per chunk and a per-chunk line in the build id and MANIFEST.
   The fingerprint includes the chunk table itself (`MERGED_CHUNKS`, the split table and the
   chunk's slot), since a change to which states a chunk holds or which slot it mints from
   changes its result even where no extract changed.
7. **Merge and the joint graph build.** Load the chunks' rows into one staging schema, merge
   their variant extracts, build the seven graphs once, then VALIDATE_TILES, SWAP and
   RECONCILE as now.
8. **Chunks side by side.** Run chunk preparations in parallel on the box's idle cores, within
   the memory cap, once each chunk's peak is known.

Not in this plan: tiling adjoining regions separately, or a router per region (a route could
not cross the seam).
