# Crossing waits of the flagged junctions, 2026-12-22

`cross-patch.csv`: new crossing stress and wait (`cross_stress`, `cross_delay_s`) for 5,422 of the
5,937 junctions the gap-wait backfill flagged as doubtful. Nothing else changes. A row applies only
where both stored values still equal the old ones. `reasons.csv` gives the rater's sentence for each
row. Where the row covers both sides of a divided road, the sentence may describe one side.

- **Rated by** Claude Opus 5.6, one by one, with the junction's facts, its old rating, the formula's
  wait and the reason for the doubt. Median wait 45 s before, 30 s now.
- **Levels** changed on 521 (388 up, 133 down), by a level or more on 172.
- **Divided roads.** The router charges a divided road once. In 1,816 junctions the other
  side is close (45 m or less, our default), so the rating covers both. The raters judged one side;
  its wait was doubled, less 3 s for stopping once, in 1,528. A rater judging both sides of 100
  such junctions agreed within 5 s or 1.5 times on 98%.
- **Checked** by blind second ratings of 800: levels within half a step on 95 to 100% of each batch,
  waits within 5 s or 1.5 times on 75 to 100%. 228 where raters differed or the level moved a lot
  got a third look, with the exact position of the rating.
- **Unchanged:** 288 where the crossing can't be ridden there or the record doesn't fit the point,
  225 whose rating came out the same, and 2 that the trail junction patch
  (`reports/trail-junction-left-20261222`) handles.
