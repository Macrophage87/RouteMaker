# Roads and junctions whose facts changed, 2026-12-24

The owner, 2026-12-24: "Were there any roads that needed to be rerated? Rerate those." and
"Junctions too". Roads: loaded on the PC 2026-12-24 ("load the roads"), 33,336 ways, in
`fixtures/overrides/2026-12-24-facts-changed-rerate.json`. Junctions: loaded on the PC
2026-12-24 ("load the junctions"), 2,845 corners; `junction-waits-fix.sql` then corrected 24 rows
whose wait was first calculated on the old facts ("fix the waits"); the patch file here has them right. 31 split corners whose old
id has recorded facts have none under the new one, so the changed-facts check may miss them.

**Roads.** 33,490 ways whose lanes, speed, count or bike facility changed since they were rated, or
that gain a count at the next build. Claude Opus 5.6 rated them without seeing the old level; a
second blind rater took each one that moved, and the smaller move is used. A third look settled the
1,639 largest or most doubtful groups. 13,471 ways change level: 8,718 calmer, 4,753 harsher, 12,115
of them by half a level. The rest keep theirs with the new facts. Left out: 128 whose new count looks
like another road's, 8 that a rater called closed to bikes, and 18 with no rater note.

**Junctions.** 20,519 corners that touch a changed road, rated with the new road levels; a second
blind rater took the 4,588 that moved a level or more, or where it was unclear which turns exist, and
the smaller move is used. Only 2,845 corners change: 2,492 get an easier turn. A turn changes only if it
moves a full level or more and not against what changed. No turn is added or dropped.

**Are the raters just milder?** The same raters rated 540 junctions and 598 road pieces whose facts
did not change, drawn to match the changed ones.

| | Easier | Harder | A level or more |
|---|---|---|---|
| Junctions, same facts (hardest turn) | 34% | 15% | 6% |
| Junctions, new facts, before the cut | 41% | 12% | 19% |
| Roads, same facts | 18% | 11% | 1.5% |
| Roads, new facts | 26% | 14% | 4% |

So half-level junction moves are mostly the raters, and were cut. So was going straight along
getting a level harder, as common with the same facts (5.0%) as with new ones (4.4%). Under the final
rule 5% of the same-facts junctions would change, against 14% here. For roads the average drift is
0.03 of a level, but many half-level moves are still ordinary disagreement between raters.

Ratings go on each corner's own nodes. Where that leaves a wide junction with different ratings, its
corners become junctions of their own (1,028 are split), as in the re-rate of 2026-12-04.

Crossing waits: 1,542 rows (359 junctions) hold a wait calculated on 2026-12-22 (`gap_wait.item_gap_wait_s`)
in place of the rater's. Where the crossing keeps its level the wait stays; where it moves, the wait is
calculated again on the new facts, or is the rater's where none can be calculated.

## Loading

Junctions: unpack the two `junction-*.csv.gz`, dry run `junction-load.sql`, then the real run. It
skips a junction changed since and writes the undo files. Then `manage.py mark_all_way_stops`.
`junction-undo.sql` puts the old ratings back.
