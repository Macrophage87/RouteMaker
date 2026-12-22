# Tier 1 and 2 junction ratings, 2026-12-22

`answers.jsonl.gz` is the `answers.jsonl` of `junction_batch` for the priority list of 2026-12-20:
all 91,368 tier 1 junctions, rated by Claude Opus 5.6 in Claude Code sessions, not by the API.

- 49,830 junctions were read one by one. The other 41,538 are twins: same layout (to 30
  degrees), lanes, speed, control and traffic count (to two figures) as one that was read, whose
  rating they share. In a test of 5,197 pairs of twins rated apart, every pair agreed within half
  a level.
- `first` rows are the first ratings. `review` rows (8,294) replace the ratings of 27 of the 501
  batches that came out harsher or milder than the rest, after a fresh rating came closer.
- Blind second ratings of about 2,100 junctions agreed within half a level on 94 to 100% of the rated
  movements in 20 of 21 batches. The other, of roads at 35 to 55 mph with no traffic count, agreed
  on about half (left and crossing); its first ratings match the other raters' and stand.

Tier 2 (2,076 busier junctions) was added the same day: 1,989 read, 87 twins. Three more blind
batches agreed within half a level on every movement both raters rated. They differed on which
turns exist where a road is still proposed or being built: those turns are left out here.

To use it: unpack it as `answers.jsonl` in the work folder beside that list's `items.jsonl.gz`,
`priority.tsv` and `junction-nodes.tsv`, then run `junction_batch export`
(docs/OPERATIONS.md, "Junction ratings through the API").
