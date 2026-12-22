# Map rebuild from v0.46.0 (2026-12-22): PC steps

Stephen pasted this prompt himself. It is his go for every step below, and only for these steps.
These steps need their own go and are not part of it: no staging import, no swap, no beta step
and no `--notes`. Do the steps in order. Stop at the first failure, say what failed, and wait.
Give times in America/New_York. Never read `.env` or key files. Measure disk and memory inside WSL.

Build: tag **v0.46.0 = 3d6fab0e**. Run name: **cloud-20261222-map**, on the **on-demand** box, with
`--beta` (Stephen's standing rule since 12-16) and `--census` (his yes on 12-22, about 2 GB of downloads).

Before any step that uses `$DATA_ROOT`, set it from the source of the rebuild container's `/data`
mount (`docker inspect`). Never read `.env` to get it. Then run `: "${DATA_ROOT:?}"` so an empty
value stops the step.

## 1. Checks (read-only). Report each as "Test N of Y: ... PASS/FAIL"

1. Nothing else is running a load, swap, import, install or rebuild: check tmux servers, `flock` on
   heavy.lock, and one-off `docker compose run` containers. The weekly rebuild is paused: check
   `WEEKLY_REBUILD_PAUSED` with `printenv` inside the container, never by reading `.env`.
2. Free space: the stage (`~/cloud-runs/cloud-20261222-map/in`) will hold `db.tar` plus tars of
   `$DATA_ROOT/reference`, `elevation` and `extracts`. Measure their sizes and the live database
   size. Require free space in WSL of at least that sum plus 5 GB. Also report C: free space
   (it had 8.7 GB this morning before the junction loads).
3. The live checkout's commit and the api's version. If they are not v0.46.0 (3d6fab0e), do step 2.
4. The ratings are today's. `send-inputs.sh` dumps the live database when it starts, so the build
   gets whatever is loaded then. Do **not** use the S3 dump `routemaker-ratings/junction-tables/20261222c/`;
   it was made before the wait backfill. Report these numbers. They are the starting point for
   step 3. The pins for the launch script are taken after steps 3 to 6.
   - JunctionRater: rows (nodes) and distinct junctions. Expect 1,399,205 junctions at 2,142,843
     nodes, as loaded at 7:33 AM. Rows with `cross_delay_s` set: the wait backfill (~8:13 AM) filled
     74,876 junctions. Report the junctions and nodes that have it.
   - Override: row count, max id, and rows created 12-20 to 12-22 by day. These are the Montgomery
     re-rate, the bus lane follow-up, the side path fixes, and the note and fact re-rates.
   If the junction numbers are lower than expected, stop and report.

**Freeze.** docs/OPERATIONS.md, "A run": from the dump until the swap, make no Change LTS edits,
override loads or suggestion approvals here, and run no rebuild here. The swap is not part of this
go, so the freeze outlasts this session. Tell Stephen when the dump has been taken.

## 2. Only if the PC is not on v0.46.0: update the live stack

Do it the same way as `~/cloud-runs/pc-update-044tag/`. First make a rollback branch and a rollback
file. Then check out tag v0.46.0, rebuild the images, and run the migrations (0082 is new). Check
health. Do not touch data tables. The box builds the commit this checkout is on, and the bus lanes
installer (`--ddot-bus-lanes`) only exists from v0.46.0 on.

## 3. Two junction patches (Stephen's paste is his go for both, and only these rows)

Files: fetch `origin claude/project-thread-fu5340` and `origin release/v0.47.0`. Take the files
with `git show <ref>:<path>` into `~/cloud-runs/junction-priority/patches-20261222/`. Do not check
out either branch. Check each file's sha256 and data row count (header not counted), and stop if any differs:
- `reports/rebuild-20261222/patch-rows.csv.gz` (branch claude/project-thread-fu5340):
  sha256 `938fdce306780126aa1f3becc4b6fb23c0c4439e3f7e0f76b838ab782c2fdefa`. It holds 4,086 `left`
  rows for 4,086 junctions, with `oneway_flag` empty on all of them. These are the trail junction
  lefts.
- `reports/rebuild-20261222/removed-rows.csv.gz` (same branch):
  sha256 `f28bedacb82d805c2062c95ef86a86ad16e07f3e5867b20330941f2da4c98999`. It holds 925 `cross`
  rows to remove at trail ends, each exactly as it stands now.
- `reports/flagged-waits-2026-12-22/cross-patch.csv` (release/v0.47.0, PR 1852):
  sha256 `e8d7ca67614dd0fe32dab8e08360e3855a09064d81266dbabf12fedaa0948500`. It holds 5,421 rows:
  `junction, old_cross_stress, new_cross_stress, old_cross_delay_s, new_cross_delay_s`.
  These are the flagged waits. On release/v0.47.0 the folder is `flagged-waits-2026-12-22` (with
  dashes). The sha256 matches the thread's copy.

The trail patch's own notes say to load it only after the next map swap. Loading it now is the
coordinator's plan, and Stephen's paste overrides that note. It is keyed to the same map as all of
today's junction loads. 16 junctions get a left from the trail patch and a new crossing from the
flagged waits. They change different columns, so this is not a conflict.

Before changing anything:
- `core_junctionrater` must hold 1,399,205 junctions in 2,142,843 rows. Stop if not.
- No junction may be in both the removed rows and the flagged waits (the files were made that way).
  Stop if any is.
- Save the undo file `~/cloud-runs/junction-priority/patches-20261222/undo.csv`. For every row of
  every junction named in the three files, it holds
  `junction, node, cross_stress, cross_delay_s, left_stress, left_delay_s`.

Then run one psql script with `ON_ERROR_STOP=1`, in a single transaction. This is the same pattern
as this morning's wait backfill.
1. Load the three files into temp tables (decompress first). Make the stress and delay columns
   `double precision`. Before any UPDATE, count the junctions where any row's `control` differs from
   the file's `control_tagged`, and stop if there are any.
2. Record the counts and `sum(col::numeric)` of `along_stress` and `along_delay_s`, the count of
   each `control` value, and the row and junction counts.
3. Lefts: `UPDATE core_junctionrater r SET left_stress = p.stress, left_delay_s = p.delay_s FROM <lefts> p
   WHERE r.junction = p.junction AND r.left_stress IS NULL AND r.left_delay_s IS NULL`.
4. Removed crossings: `SET cross_stress = NULL, cross_delay_s = NULL`, only where both stored values
   equal the file's `stress` and `delay_s` AND `r.left_stress IS NOT NULL`. All 925 get a left in
   step 3. Expect the count of `cross_delay_s` to drop by those junctions' rows.
5. Flagged waits: `SET cross_stress = new_cross_stress, cross_delay_s = new_cross_delay_s`, only
   where both stored values equal the old ones.
6. Check before COMMIT. For each of the three patches, count the skipped junctions: those with zero
   rows updated, missing junctions included. ROLLBACK if any of these is true:
   - more than 1% of a patch's junctions were skipped;
   - any junction had only some of its node rows updated;
   - any recorded count or sum changed;
   - any junction named in the files ends with all six stress and delay values NULL.
   Otherwise COMMIT.

Report the junctions and rows each patch changed, the skipped junctions with a few examples, and
the checks. Don't run `mark_all_way_stops` or `load_junction_raters`. Change nothing else.

## 4. DDOT bus lanes (PR 1822)

Follow docs/OPERATIONS.md, "DDOT bus lanes". Fetch with `scripts/fetch_agency_layer.py`, using the
command given there, into `~/rmdata/datasets`. Then copy it the way the DC-PCI recipe does:

```sh
sudo mkdir -p "$DATA_ROOT/reference/inputs/ddot-bus-lanes" && sudo chown 10001:10001 "$DATA_ROOT/reference/inputs/ddot-bus-lanes"
sudo cp ~/rmdata/datasets/ddot-bus-lanes/* "$DATA_ROOT/reference/inputs/ddot-bus-lanes/" && sudo chown -R 10001:10001 "$DATA_ROOT/reference/inputs/ddot-bus-lanes/" && sudo chmod 644 "$DATA_ROOT/reference/inputs/ddot-bus-lanes/"*
```

`chmod 644` applies to the files only, never the folder. Then run
`docker compose exec -T rebuild python3 scripts/install_reference_data.py --data-root /data --ddot-bus-lanes /data/reference/inputs/ddot-bus-lanes/ddot-bus-lanes.geojson`
with only that flag. Report the "wrote ... N bus lane records" line.
Stephen's paste confirms using this layer under the District's open data terms, as with DC-PCI.

## 5. Florida trail uses with surfaces (PR 1734)

Since #1734, `trail-uses.json` rows carry a surface, so reinstall it. First back up the current
`$DATA_ROOT/reference/trail-uses.json`. The input is the FL OGT Existing Trails GeoJSON: look under
`$DATA_ROOT/reference/inputs/` and `~/rmdata/datasets/`. If it isn't on the PC, stop and report. The container can't see host paths. If the file
isn't already under `$DATA_ROOT/reference/inputs/`, copy it there with the same recipe as step 4,
into `inputs/fl-ogt-existing-trails/`. Then run
`docker compose exec -T rebuild python3 scripts/install_reference_data.py --data-root /data --fl-trail-uses /data/reference/inputs/fl-ogt-existing-trails/fl-ogt-existing-trails.geojson`
with only that flag. Report the row count before and after, and how many rows have a surface.

A single-flag install writes only its own file. Each run also recopies `crossings.json` from its
fixture. That fixture hasn't changed since v0.22.0, so the recopy is harmless.

## 6. Baltimore walkers file (PR 1711; Stephen's 12-13 pick "Next rebuild")

The file is `reports/rebuild-20261222/2026-12-13-baltimore-shared-paths-walkers.json` on branch
claude/project-thread-fu5340, sha256 `433fd1ad57a82bf6dfd17a4943aa0ac6c8102a4f44f6836cd3bb2d24ab922de1`
(take it as in step 3):
114 ways with walker loads only. It changes no level. Check whether its rows are already in the
live override table. If they are not, dry-run it:
`docker compose exec -T api python manage.py load_access_overrides - --actor "$ACTOR" < <file>`,
with `ACTOR` set as in docs/OPERATIONS.md (the `Q()` helper near line 9732, the `ACTOR=` line near 9927). Show Stephen the dry run's counts. They
should be 114 ways, all creates, and no conflicts. Load with `--confirm` only after he types
"load walkers" in this session. If he types "skip walkers", go on without it.

## 7. Launch script

Write `~/cloud-runs/cloud-20261222-map/launch-map.sh`, modeled on `~/cloud-runs/cloud-20261213-va/launch-va-4.sh`
and the 12-18 wmp launch. It runs:

`scripts/cloud/launch.sh --run cloud-20261222-map --box on-demand --beta --census`

The script must:
- Ask for sudo first, before any test, so the password comes first.
- Run all its checks first, quietly: one "Test N of Y" line each. Print "ALL Y TESTS PASSED.
  You can walk away." only after the last check. Tool output goes to the log only.
- Re-check the pins right before sending: junction rows, `cross_delay_s` rows, override count and
  max id. Take all pins after steps 3 to 6. If any pin changed, stop.
- Check the commit is 3d6fab0e and that it is pushed.
- Leave the box's free-space check to box-rebuild.sh, which checks it on the box.
- Set `CLOUD_IMPORT=true`, so that no staging import runs at home. That needs its own go.
- Give the rebuild a 36 GB memory cap. launch.sh has no option for it: `--rebuild-memory` exists
  only on box-rebuild.sh, and it defaults to 26G. The 12-18 wmp run peaked at 28.4 GB under a
  36 GB cap, so 26G would likely run out of memory. Set the cap the same way the 12-18 run did:
  read `~/cloud-runs/cloud-20261218-wmp/` and the 12-13 launch-va-4.sh. If neither shows a way
  that keeps the checkout clean, stop and report. Never patch launch.sh in the checkout:
  send-inputs refuses a dirty tree. Conflation workers already default to 2.
- End with a PASSED or FAILED line and the log path. The tmux window stays open.

Do not use `--notes`, `--photon`, `--contours`, `--swap` or `--refire`.

## 8. Review, then start

1. Have a reviewer subagent check `launch-map.sh` and any other script you wrote today. It must not
   run them. Fix what it finds and get it checked again.
2. Give Stephen one start line to paste into his WSL terminal:
   `tmux -L map1222 new-session -s map1222 bash ~/cloud-runs/cloud-20261222-map/launch-map.sh \; set-option -w remain-on-exit on`
   He types the sudo password there.
3. When the box job fires, report the run URL, the build id and the job number.
4. Watch until `out/SHA256SUMS` is in S3, or until the run fails. A background watcher dies if this
   session restarts, so check again on resume.
5. Report the build time, peak memory, and the "DDOT bus lanes: N of M records matched" and
   Census lines from the box log.
