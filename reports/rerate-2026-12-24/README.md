# Roads and junctions whose facts changed, 2026-12-24

The owner, 2026-12-24: "Were there any roads that needed to be rerated? Rerate those." and
"Junctions too". Not loaded yet: loading waits for the owner's go.

**Roads.** 33,490 ways whose lanes, speed, count or bike facility changed since they were rated, or
that gain a count at the next build. Claude Opus 5.6 rated them without seeing the old level; a
second blind rater took each one that moved, and the smaller move is used. A third look settled the
1,639 largest or most doubtful groups. 13,471 ways change level: 8,718 calmer, 4,753 harsher, 12,115
of them by half a level. The rest keep theirs with the new facts. Left out: 128 whose new count looks
like another road's, 8 that a rater called closed to bikes, and 18 with no rater note.

**Junctions.** 20,519 corners that touch a changed road, rated with the new road levels. A second
blind rater took the 4,588 that moved a level or more, or where it was unclear which turns exist; the
smaller move is used. Both raters agree within half a level on 98% of the turns both rated. A
half-level move against what changed is dropped. 16,010 corners change; the hardest turn gets easier
at 8,670 and harder at 2,255.

Ratings go on each corner's own nodes. Where that leaves a wide junction with different ratings, its
corners become junctions of their own (5,342 are split), as in the re-rate of 2026-12-04.

## Loading

1. Junctions: unpack the two `junction-*.csv.gz`, dry run `junction-load.sql`, then the real run. It
   skips a junction changed since and writes the undo files. Then `manage.py mark_all_way_stops`.
2. Roads: export the live rows and levels `complete.py` names, run it, then `load_overrides` its
   `final.json`, dry run first. That file then goes into `fixtures/overrides/` and its manifest, and
   the two `roads-*.gz` here are removed. Road levels show after the next map build.

`junction-undo.sql` and `complete.py`'s `undo.json` put the old ratings back. The loader refuses all
of `undo.json` if any of its ways was rated again since.
