# Chunked map builds: the plan

The owner wants the map to grow toward the whole United States. Today every rebuild prepares
the whole map in one process (every way of every area held at once) and then builds the seven
Valhalla graphs from it. Preparation, not Valhalla, is what grows with area, and its memory is
the sum of the areas. This plan prepares the map in chunks and keeps one joint graph build.

This document describes the design, the proof that a cut changes nothing, and the slices of
work. The first slice (groundwork) is done; nothing in it changes a rebuild's output.

## The design

1. **A chunk is a state by default.** States are merged into one chunk where a metro straddles
   a land border between them: DC and Maryland are one chunk (`dc-md`). Virginia is a chunk of
   its own, cut from DC and Maryland along the Potomac; Florida is a chunk of its own. A cut is
   best along a river, where few roads cross and every crossing is a bridge. The table is
   `pipeline.chunks.MERGED_CHUNKS`; every state it does not name is its own chunk, keyed by its
   code (`va`, `fl`, `wv`). No logic names a map area: a build's chunks are the chunks of its
   states (`pipeline.source.AREA_STATES`).
2. **Each chunk is prepared with an overlap strip of its neighbors.** Conflation, gated streets,
   through-networks, calm runs and long trails all follow roads across any line, so a chunk
   reads its neighbors' ways within a margin and keeps only the rows of its own ways. Which
   chunk owns a way that crosses the line must be a fixed rule (see "Remaining slices").
3. **Results are stored by content fingerprint.** A chunk's prepared result (its segment rows,
   its share of each variant extract, its reports) is keyed by a fingerprint of its inputs: its
   states' extracts clipped to the chunk and strip, its reference data, its override rows and
   the code. A chunk whose fingerprint matches a stored result is not prepared again.
4. **One joint Valhalla graph build over all chunks.** The chunks' extracts are merged and the
   seven graphs are built once, as today. Valhalla tiles built apart do not fit together where
   regions touch (measured, `reports/build-speed-2026-12-10/chunks.md`), so the graph stays one
   build; only preparation is split.

## Groundwork (this slice)

- **The chunk table** (`src/pipeline/chunks.py`): `chunk_of(state)`, `chunks_of(states)`, and
  `whole_map(states)`, the whole map as one chunk, which is what every rebuild is today.
- **A minted-id range per chunk.** Border-control nodes (`pipeline.borders`) and the median
  U-turn relations (`pipeline.run.median_restrictions`) take ids from a reserved range above
  every id OSM has issued, from 2**40, with one counter. Chunks prepared apart would mint the
  same ids, so each chunk now owns a slot of the range: `id_range(slot, floor)` is
  `floor + slot * 2**32` and 2**32 ids on. A chunk's slot is the smallest FIPS code of its
  states (`dc-md` 11, `fl` 12, `va` 51), which never changes and never repeats. 2**32 ids a
  slot is our default (unmeasured); a state's minted ids are in the thousands. 256 slots of
  2**32 fill exactly the node range from 2**40 to 2**41 - 1. The whole map is slot 0, which no
  FIPS code takes, so today's build mints exactly the ids it did.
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

## Remaining slices

1. **Per-stage timing and memory by chunk** (logging only): what each chunk costs, before any
   split, so the saving can be checked.
2. **Way ownership and the strip.** A fixed rule for which chunk owns a way that crosses a
   chunk's line (for example, the chunk of its first node's state), so a border node is minted
   once, by the owner; the strip's width per rule, from the Potomac test.
3. **Prepare one chunk.** Run FETCH_EXTRACT to VALIDATE_SEGMENTS for one chunk and its strip,
   with its own staging schema, its own slot and its own floors. Sentinels move per chunk too
   (the W&OD is Virginia's, the C&O and Wildlife Loop are `dc-md`'s).
4. **The Potomac proof test** above, on the box.
5. **The chunk store.** Wire `pipeline.checkpoint_store` in, keyed by each chunk's content
   fingerprint, with a manifest per chunk and a per-chunk line in the build id and MANIFEST.
6. **Merge and the joint graph build.** Load the chunks' rows into one staging schema, merge
   their variant extracts, build the seven graphs once, then VALIDATE_TILES, SWAP and
   RECONCILE as now.
7. **Chunks side by side.** Run chunk preparations in parallel on the box's idle cores, within
   the memory cap, once each chunk's peak is known.

Not in this plan: tiling adjoining regions separately, or a router per region (a route could
not cross the seam).
