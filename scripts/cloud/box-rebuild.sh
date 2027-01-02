#!/usr/bin/env bash
# Runs one rebuild on the cloud box and sends the result back to S3. Run ON THE BOX, as
# the ubuntu user, from any checkout of this repository. Pairs with
# scripts/cloud/send-inputs.sh (before) and scripts/cloud/import-result.sh (after);
# docs/OPERATIONS.md, "Rebuilding on the cloud box".
#
#   scripts/cloud/box-rebuild.sh [options] RUN_URL
#
#   RUN_URL   the same s3://<bucket>/rebuild-checkpoints/transfer/<run> send-inputs.sh used
#
# Steps, each recorded in ~/cloud-runs/<run>/state/ once done, so running the same command
# again (after a spot reclaim stopped the box, or after fixing a failure) carries on where
# it stopped instead of starting over:
#
#   (check)   first, every check the box can make, each a numbered PASS or FAIL (--preflight-only
#             makes them alone and changes nothing): no other copy running; the bucket's
#             MANIFEST.txt and SHA256SUMS whole, and the same as the box's copy; MANIFEST's commit
#             the one this run started with; the database free for this run (no other run's build
#             waiting for its upload); room for four times the inputs, counting what
#             prune-early and the restore free; each extra's scratch (--contours, --photon,
#             --census; one without room is skipped); the rebuild's own disk gate (pipeline.tiles,
#             with the disk as it will be at the gate); the memory cap beside PostGIS's 4G; with
#             --census, the Census files reachable. The timezone database (fetched after the
#             images) and the pipeline's own checks (manage.py rebuild_preflight, where the build
#             has it; the Census files once step census made them) are the last two, just before
#             the fire
#   prune-early  each OLDER finished run's bulk on the box (its inputs' tars but its dump, its
#             out/, beta/, after/ and extras/; all in S3), and the inputs' tars (never the dump) of
#             an unfinished run no newer than this one (fetched again from S3 if it is carried on;
#             never of one built but not uploaded: the checks stop a new run while there is one),
#             and the earlier runs' graphs under DATA_ROOT/tiles (not after this run has fired;
#             their size kept in tiles/deleted-set-bytes for the rebuild's gate), deleted before
#             this run fetches; the dumps wait for step prune
#   fetch     RUN_URL/in/ to ~/cloud-runs/<run>/in, every file checked against SHA256SUMS
#   checkout  the commit in MANIFEST.txt, in --build-dir (a clone kept apart from the
#             checkout this script runs from, so it never rewrites itself while running)
#   env       the box's own .env, fresh random secrets, never sent anywhere, and the
#             rebuild's budget per attempt (REBUILD_TIMEOUT_S, the whole --deadline-hours);
#             plus compose.override.yaml giving the rebuild the box's memory and PostGIS
#             settings sized from what the box has left beside it
#   data      prepare_data_root.sh, then reference/, elevation/ and extracts/ unpacked
#   images    docker compose build api rebuild, then the timezone database fetched into
#             DATA_ROOT/rebuild/cache (python -m pipeline.tiles fetch-timezones; a FAIL fires nothing)
#   extras    only with --contours, --photon or --basemap: each starts as a background job
#             (scripts/cloud/box-extra.sh) beside the rebuild, its output under
#             ~/cloud-runs/<run>/extras/. A job a reboot stopped, or one that failed, is
#             started again when the run carries on (three starts at most); a failure is a
#             warning. To try one again by hand: delete state/<job>.rc and state/<job>.tries
#   census    only with --census: the Census blocks and LODES jobs files of every state of the
#             run's areas (scripts/cloud/census_files.py), downloaded into ~/cloud-runs/.census
#             (kept, each checked against its SHA256SUMS there, so a later run fetches nothing
#             again; also kept in s3://<bucket>/rebuild-checkpoints/cache/census, pulled first and
#             topped up after, SHA256SUMS last, a failure there a warning), before the fire. That
#             folder is mounted read-only at /census in the rebuild (compose.override.yaml, with
#             REBUILD_CENSUS_DIR=/census), which counts people, homes and jobs around every road it
#             built, from its own fresh extract of every area, before LOAD_REFERENCE_DATA
#             (pipeline.census_setting), and writes DATA_ROOT/rebuild/setting.json; that is sent
#             home in out/. A failure is a warning: the map is built without it (the Setting line
#             says urban or rural alone)
#   restore   send-inputs.sh's db.tar (ship-data.sh's db part: no accounts, Homes or audit
#             log) into the database a fresh postgis volume starts with, one pg_restore job
#             per vCPU up to 4, the tables shipped with their person columns blanked loaded after it,
#             as receive-data.sh does on the beta
#   fire      migrate and the rebuild worker started, run_rebuild_now --run-key <run>:
#             --fresh the first time (and with --refire --fresh); after --refire alone the
#             new job resumes the failed job's checkpoints where every input they depend
#             on is unchanged (the furthest save point, then each finished graph), and builds
#             the rest. On a box that does not hold this run's progress while RUN_URL/progress/
#             does (step progress, scripts/cloud/box_progress.py restore), that is put here first,
#             every byte checked, and the first job resumes it. Progress that is damaged is one
#             line, and the run starts fresh; one that cannot be picked up now (S3, the database,
#             the disk) ends the run before the fire, the progress left in the bucket
#   wait      until that job succeeds; beside it each new save point and finished graph is copied
#             to RUN_URL/progress/ (box_progress.py push; a failure is one WARNING, tried again
#             at a later poll), and removed once the result is uploaded; a failed job stops here (and the box, see below).
#             A job left `doing` by a worker that died (a spot reclaim) is put back with
#             unwedge_job, which changes nothing while the worker is alive: tried only when
#             this script resumes, twice. These end the run as failed at the next poll: an
#             out-of-memory kill in the rebuild container (its memory.events), a restart of that
#             container, and a job that failed twice (each attempt REBUILD_MAX_ATTEMPTS=2 allows).
#             A job that failed after its swap (its swap journal closed, one build named, its eight
#             graphs whole) is a WARNING: its build is exported, and out/MANIFEST.txt says so
#             (job_status=, job_reason=)
#   after     the after-build files, from the new table while it is still `live`: build_climbs,
#             build_intervals, noteless_ratings (the rated stretches a rider can read about with
#             no note of ours, with their facts, and the notes a rider cannot read: hidden or
#             proposed; on in every run, no downloads), with --rate-areas what there is to rate
#             in those areas (rating_export, junction_export), the streets and junctions our AI
#             raters have rated, for the rating model to learn from (rating_export --rated,
#             junction_export --rated; every run), and
#             scripts/refresh_places.py (places, restricted sites, beaches,
#             the barrier snapshot; scripts/cloud/box-places.sh), which reads only the extract:
#             started in step wait once the extract is fetched, collected here, and made here
#             where that failed or read another extract. It holds the map for 120 minutes at
#             most, both tries together (CLOUD_PLACES_LIMIT_S), then is stopped. A failure here
#             is a warning, as for beta: the run goes on without that file
#   report    the change report (scripts/cloud/box-report.sh): the old map against the new one and
#             a fixed set of test routes, one HTML file for the owner to read on his phone. In the
#             background beside after and beta; the export waits for it for 30 minutes at most
#             (CLOUD_REPORT_WAIT_S), less when it is done sooner, then stops it and takes the page
#             it makes from what it has. A failure is a warning. With a beta bundle, the export
#             adds the bundle's approval code (auto-release.sh ship-held --go), and where no
#             report was made sends a page that says so beside the code
#   beta      only with --beta-bundle: the beta server's data bundle (tiles and database,
#             the parts a "New data only" update takes), staged by scripts/beta/ship-data.sh
#             from this box's stack as it is staged at home, with the elevation tiles, and with
#             the base map when --basemap fetched it (waited for, 30 minutes at most). A failure here is a
#             warning: the run goes on to the export, so home's result never waits on it
#   export    first waits for the extras' jobs (6 hours at most); then a room check
#             (python -m pipeline.tiles export-room; a FAIL names how much); then
#             the new segment schema renamed to `staging` and dumped, each graph's build
#             directory tarred (tiles.tar, not the loose tiles/ it was packed from), the rebuild's reports tarred (reports.tar, kept for
#             reading; the import does not use it), the clipped OSM extract the build read
#             (extract.tar), the elevation tiles the rebuild fetched that in/elevation.tar
#             lacks (elevation-new.tar), the after step's files (after-build.tar, and
#             noteless-ratings.jsonl.gz with noteless-ratings-summary.json and
#             unshown-notes.jsonl.gz), the change report (change-report.html),
#             the extras' contours.pmtiles and photon.tar, --census's setting.json (the
#             rebuild's),
#             MANIFEST.txt and SHA256SUMS
#   upload    to RUN_URL/out/, SHA256SUMS last; with --beta-bundle the beta's bundle to
#             RUN_URL/beta/ too, SHA256SUMS and MANIFEST.txt last (import-result.sh --beta)
#   notes     only with --notes, after the upload, so the map never waits on it: Claude writes
#             a public note for each stretch on the noteless ratings list (manage.py note_batch
#             run in the worker image: submit, collect until no batch is running or
#             CLOUD_NOTES_WAIT_S [3 hours] has passed, ask the flagged ones again, export),
#             signed in as the box itself (scripts/cloud/box-anthropic-token.sh mints the
#             identity token from the instance role into a tmpfs folder, rewritten every 10
#             minutes; the refresher stopped and the token deleted however the step ends).
#             Its state is ~/cloud-runs/<run>/notes/state.json, so a run carried on after a
#             reclaim sends nothing twice. Sent to RUN_URL/notes/: noteless-notes.json (the
#             override file to read, then load at home), notes-flagged.jsonl, notes-cost.txt
#             and notes-work.tar (the work folder, for a later collect), SHA256SUMS after
#             them, then notes.done last however the step went (launch.sh waits for it). The
#             month's spend starts from the larger of s3://<bucket>/rebuild-checkpoints/cache/
#             notes/spend.json and --notes-spent-usd, and is kept there again. A failure is a
#             warning
#   keep      only with --keep: the finished map copied inside S3 to s3://<bucket>/kept-maps/<run>/,
#             which the 14-day rule does not reach (scripts/cloud/keep_map.py), then RUN_URL/kept.done
#             however the copy went (launch.sh waits for it). A failure is a warning
#   prune     once this run has finished and uploaded, the database dumps of each OLDER run
#             (its MANIFEST.txt read_at before this run's) that has itself finished (its
#             result uploaded; a failed run keeps its inputs for --refire) are deleted, on the box
#             (~/cloud-runs/<other>/in) and in S3 (<other>/in/): this run's db.tar is kept in
#             both places (the owner's choice, 2026-10-16), and so is a newer run's, or one
#             whose inputs wait to be built. On the box such an older run's in/*.tar, out/
#             and beta/ are deleted too (in S3 only its dump). A failure here is a warning
#
# While it runs, RUN_URL/status.txt holds one line (the time, the step, the disk), sent every
# 10 minutes and at each step; a failure sends RUN_URL/failed/REASON.txt (step=, reason=, hint=)
# before the power-off. A finished build whose upload fails is kept on the box with its @reboot
# line: starting the box carries the upload on (never --refire, which builds it again).
#
# Then the box powers itself off (with the launch template's "Shutdown behavior: Stop" that
# is a stop, which costs only the disk). It powers off after a failed rebuild too, with the
# rebuild's log saved under ~/cloud-runs/<run>/ and uploaded to RUN_URL/failed/, and after --deadline-hours with the job
# still unfinished; --no-stop keeps it running. To try a failed rebuild again, run the
# same command with --refire: it fires a new job and carries on from there, resuming the
# failed job's checkpoints when their inputs are unchanged (add --fresh to start over).
#
# The box carries a run on by itself after a spot reclaim: while a run is under way, the
# ubuntu user's crontab holds an @reboot line (marked `# rm-box-rebuild`) that runs this
# same command again when the box comes back, so nothing at home has to be watching (the
# owner, 2026-11-30: a reclaimed box twice sat idle all night because no watcher was
# started). The line goes when the run ends on its own: done, failed, given up, or stopped
# by a mistake before the fire; a SIGTERM leaves it in place (a reclaim's shutdown, and
# also a `kill` by hand), and is not read as a failed rebuild; nor is a step that fails while
# AWS is taking the box back (Docker stopped under it). The box's own dead-man power-off
# coming due ends the run as failed. One box at a time works on a run:
# RUN_URL/owner.txt names it, and one whose @reboot line finds another there drops the line
# and powers off. To drop it by hand:
# crontab -l | grep -v '# rm-box-rebuild' | crontab -
#
# A run started by a queue (scripts/cloud/queue.sh) tells box-queue.sh how it ended: after a
# success the box stays up for the next run, and a failure ends the queue and powers off.
#
# Run it so that it outlives the Session Manager window, e.g.
#   nohup scripts/cloud/box-rebuild.sh RUN_URL >>~/cloud-rebuild.log 2>&1 &
# and follow it with `tail -f ~/cloud-rebuild.log`.
#
# EVERYTHING here is the box's own: it replaces the box's database and DATA_ROOT
# subdirectories. Never run it on a host that serves anything.
#
# Options:
#   --build-dir DIR        the clone the stack runs from [~/rm-build]
#   --repo-url URL         cloned into --build-dir when it is missing
#                          [https://github.com/Macrophage87/RouteMaker.git]
#   --data-root DIR        the box's DATA_ROOT [/srv/routemaker/data]
#   --rebuild-memory SIZE  the rebuild container's memory cap [44G]: 2026-12-23's build stages
#                          peaked at 23.2 GB, and the next map has about 1.4 times the
#                          roads; the pre-flight refuses a cap that leaves PostGIS less
#                          than its 4G and the system 2G
#   --tile-threads N       REBUILD_TILE_CONCURRENCY [4]
#   --graph-parallelism N  REBUILD_GRAPH_PARALLELISM
#   --conflation-workers N REBUILD_CONFLATION_WORKERS
#   --extract-writers N    REBUILD_EXTRACT_WRITERS
#                          [sized from --rebuild-memory and the vCPUs: docs/OPERATIONS.md, "The
#                          rebuild's parallel stages"]. Lower them for a map that is large for its
#                          memory. Only the box sets them: unset anywhere else, each is 1
#   --deadline-hours N     give up on the job after N hours of waiting, 1 to 720 [24]; also
#                          each attempt's budget (REBUILD_TIMEOUT_S), as the box has no
#                          nightly backup to end before. Past 24, the box's own
#                          power-off is set again to N + 6 hours, past the launcher's
#   --places-limit-min N   stop the places files after N minutes [120] (CLOUD_PLACES_LIMIT_S)
#   --report-wait-min N    wait N minutes at most for the change report [30], and give its
#                          comparison of the two maps as long, an hour at least
#   --disk-gb N            refuse at the start a box with under N GB free (what prune-early
#                          frees counted), whatever the inputs' size says. No default
#   --rate-areas LIST      also write what there is to rate in these areas of the build (comma-
#                          separated) to out/: the roads (manage.py rating_export) and the
#                          junctions (junction_export --unrated). No level is in the roads' files.
#                          Remembered for the run
#   --refire               fire a new rebuild job even though one was fired already. It
#                          resumes what the failed job checkpointed, if unchanged
#   --fresh                with --refire: delete the checkpoints, so the new job starts over
#   --beta-bundle          also make the beta server's data bundle (step beta). Remembered for
#                          the run, so a resume makes it without being told again
#   --pack-graphs          with --beta-bundle: its graphs packed in one shared store in place of
#                          the eight tiles.tar files, about a third of the size (ship-data.sh
#                          --pack-graphs; docs/OPERATIONS.md, "A map shipped packed"). Only a
#                          beta set up for it installs such a bundle. Needs python3 and, while it
#                          runs, room for half the graphs beside the export's; where packing
#                          fails, the bundle is made with the files, with a WARNING. home's
#                          result (out/) always has the files. Remembered for the run
#   --contours             also build the topo lines (scripts/build_contours.py) beside the
#                          rebuild, about 16 GB of scratch; capped at --contours-memory
#   --contours-memory SIZE the topo lines' memory cap, at least 2G [auto: what the box has
#                          left after the rebuild's cap, PostGIS's 4G, the system's 2G and
#                          Photon's 3G, at most 16G]; goes with --contours. Each cap must fit
#                          beside the others, or the pre-flight refuses. Figures:
#                          docs/OPERATIONS.md, "Topo lines and place search on the box"
#   --photon               also download GraphHopper's dump and build the place search index
#                          (scripts/import_photon.sh), capped at 3 GB, about 25 GB of scratch;
#                          only after the owner's yes (docs/DEPLOYMENT.md, "Photon").
#                          Both are remembered for the run; PostGIS's cap drops by theirs
#   --basemap              also fetch the base map of the run's areas into DATA_ROOT/basemap
#                          (scripts/fetch_basemap.sh), about 6 GB of disk (our guess), and put it
#                          in the beta's bundle: needed when the map has a new area. Remembered
#   --census               also make setting.json (step census, then the rebuild itself;
#                          about 2 GB of downloads the first time); only after the owner's yes
#                          to those downloads.
#                          Remembered for the run
#   --notes                also write the noteless ratings' notes (step notes), billed to the
#                          owner's Claude organization (month cap $20, our default); only after
#                          the owner's yes. Needs the box's federation rule (docs/OPERATIONS.md,
#                          "Notes for the noteless ratings on the box"), named by:
#   --notes-rule ID        the federation rule (fdrl_...)
#   --notes-org ID         the organization (its UUID)
#   --notes-workspace ID   the workspace (wrkspc_...): needed when the rule covers more than one
#   --notes-service-account ID  the service account (svac_...), optional
#   --notes-spent-usd USD  this month's spend so far as home last saw it (launch.sh passes it
#                          from the newest notes-cost.txt under ~/cloud-runs): the cap starts
#                          from the larger of it and the bucket's spend.json, which expires
#                          with rebuild-checkpoints/ after 14 days
#                          None is secret. All are remembered for the run
#   --keep                 keep the finished map past the bucket's 14 days (step keep). Off unless
#                          given, a trial's too. Remembered for the run
#   --no-stop              leave the box running at the end
#   --preflight-only       make the checks only (numbered, the same options as the real run) and
#                          end with "BOX PREFLIGHT: ALL N PASSED"; changes nothing on the box
#   -h, --help
#
# A test session on the box (scripts/cloud/box-test.sh) is ended first; while a simulation runs
# there this refuses.
# Environment (for tests): CLOUD_AWS [aws], CLOUD_DOCKER [docker], CLOUD_SUDO [sudo],
# CLOUD_GIT [git], CLOUD_POLL_S [60], CLOUD_POWEROFF [sudo poweroff], CLOUD_RUNS [~/cloud-runs],
# CLOUD_DEADLINE_S [--deadline-hours in seconds], CLOUD_SHIP_DATA [<build-dir>/scripts/beta/ship-data.sh],
# CLOUD_CRONTAB [crontab], CLOUD_BOOT_WAIT_S [600], CLOUD_BOOT_GRACE_S [300],
# CLOUD_LAUNCH_MARKER [/var/lib/routemaker-launch/current], CLOUD_IMDS [http://169.254.169.254],
# CLOUD_SHUTDOWN_SCHEDULED [/run/systemd/shutdown/scheduled], CLOUD_FREE_FACTOR [4],
# CLOUD_MEMINFO [/proc/meminfo], CLOUD_NPROC [nproc], CLOUD_BOX_EXTRA [box-extra.sh beside this],
# CLOUD_CONTOURS_GB [16], CLOUD_PHOTON_GB [25], CLOUD_BASEMAP_GB [6], CLOUD_CENSUS_GB [3],
# CLOUD_EXTRAS_WAIT_S [21600], CLOUD_BASEMAP_WAIT_S [1800],
# CLOUD_CURL [curl], CLOUD_CENSUS_S3 [s3://<bucket>/rebuild-checkpoints/cache/census],
# CLOUD_NOTES_S3 [s3://<bucket>/rebuild-checkpoints/cache/notes], CLOUD_NOTES_WAIT_S [10800],
# CLOUD_BOX_REPORT [box-report.sh beside this], CLOUD_REPORT_WAIT_S [1800],
# CLOUD_REPORT_GRACE_S [60], CLOUD_PLACES_LIMIT_S [7200],
# CLOUD_REPORT_S3 [s3://<bucket>/rebuild-checkpoints/cache/test-routes],
# CLOUD_TOKEN_DIR [/dev/shm/routemaker-anthropic-<uid>], CLOUD_TOKEN_SCRIPT
# [box-anthropic-token.sh beside this], CLOUD_DF [df], CLOUD_STATUS_S [600], CLOUD_RETRY_S [30],
# CLOUD_UNWEDGE_S [600], CLOUD_BOX_ID [the instance id, from its metadata], CLOUD_LAUNCHED [now:
# when this run was asked for on this box, in Unix seconds; launch.sh passes it],
# CLOUD_KEEP [keep_map.py beside this], CLOUD_KEEP_LIMIT_S [7200],
# CLOUD_PROGRESS_S [60], CLOUD_PROGRESS_DUMP_S [1800, at least this long between two copies of the
# staging schema for one save point], CLOUD_PROGRESS_FLOOR_GB [20, left free on the disk].
set -Eeuo pipefail

# shellcheck source=scripts/lib/script-format.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib/script-format.sh"
die() { sf_fail_open; echo "box-rebuild: $*" >&2; exit 2; }
box_extra=${CLOUD_BOX_EXTRA:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box-extra.sh}
box_test=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box-test.sh
census_files=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/census_files.py
keep_map=${CLOUD_KEEP:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/keep_map.py}
note() { echo "box-rebuild: $(date -u +%H:%M:%SZ) $*"; }

orig_args=("$@")
build_dir="$HOME/rm-build"
repo_url=https://github.com/Macrophage87/RouteMaker.git
data_root=/srv/routemaker/data
# Empty: sized from the box (`workers_for`).
graph_parallelism="" conflation_workers="" extract_writers=""
rebuild_memory=44G tile_threads=4 stop=1 url="" deadline_hours=24 refire=0 beta_bundle=0
from_boot=0 preflight_only=0 disk_gb=0 rate_areas=""
pack_graphs=0 keep=0
fresh=0 contours=0 photon=0 basemap=0 census=0 notes=0 contours_memory=auto
notes_ids=()
while [ $# -gt 0 ]; do
	case "$1" in
		--build-dir) [ $# -ge 2 ] || die "$1 needs a value"; build_dir=$2; shift 2 ;;
		--repo-url) [ $# -ge 2 ] || die "$1 needs a value"; repo_url=$2; shift 2 ;;
		--data-root) [ $# -ge 2 ] || die "$1 needs a value"; data_root=$2; shift 2 ;;
		--rebuild-memory) [ $# -ge 2 ] || die "$1 needs a value"; rebuild_memory=$2; shift 2 ;;
		--contours-memory) [ $# -ge 2 ] || die "$1 needs a value"; contours_memory=$2; shift 2 ;;
		--tile-threads) [ $# -ge 2 ] || die "$1 needs a value"; tile_threads=$2; shift 2 ;;
		--graph-parallelism) [ $# -ge 2 ] || die "$1 needs a value"; graph_parallelism=$2; shift 2 ;;
		--conflation-workers) [ $# -ge 2 ] || die "$1 needs a value"; conflation_workers=$2; shift 2 ;;
		--extract-writers) [ $# -ge 2 ] || die "$1 needs a value"; extract_writers=$2; shift 2 ;;
		--deadline-hours) [ $# -ge 2 ] || die "$1 needs a value"; deadline_hours=$2; shift 2 ;;
		--places-limit-min | --report-wait-min | --disk-gb)
			[[ "${2:-}" =~ ^[1-9][0-9]{0,3}$ ]] || die "$1 must be a whole number from 1 to 9999"
			case "$1" in
				--places-limit-min) export CLOUD_PLACES_LIMIT_S=$(($2 * 60)) ;; # box-places.sh reads it
				--report-wait-min)
					CLOUD_REPORT_WAIT_S=$(($2 * 60))
					export CLOUD_REPORT_FACTS_S=$((CLOUD_REPORT_WAIT_S > 3600 ? CLOUD_REPORT_WAIT_S : 3600)) ;;
				*) disk_gb=$2 ;;
			esac
			shift 2 ;;
		--rate-areas)
			[[ "${2:-}" =~ ^[a-z]+(-[a-z]+)*(,[a-z]+(-[a-z]+)*)*$ ]] || die "$1 takes area names, comma-separated"
			rate_areas=$2; shift 2 ;;
		--refire) refire=1; shift ;;
		--fresh) fresh=1; shift ;;
		--beta-bundle) beta_bundle=1; shift ;;
		--pack-graphs) pack_graphs=1; shift ;;
		--contours) contours=1; shift ;;
		--photon) photon=1; shift ;;
		--basemap) basemap=1; shift ;;
		--census) census=1; shift ;;
		--keep) keep=1; shift ;;
		--notes) notes=1; shift ;;
		--notes-rule | --notes-org | --notes-workspace | --notes-service-account)
			[ $# -ge 2 ] || die "$1 needs a value"
			[[ "$2" =~ ^[A-Za-z0-9_-]+$ ]] || die "$1 takes an id of letters, digits, - and _, not $2"
			case "$1" in
				--notes-rule) notes_ids+=("ANTHROPIC_FEDERATION_RULE_ID=$2") ;;
				--notes-org) notes_ids+=("ANTHROPIC_ORGANIZATION_ID=$2") ;;
				--notes-workspace) notes_ids+=("ANTHROPIC_WORKSPACE_ID=$2") ;;
				*) notes_ids+=("ANTHROPIC_SERVICE_ACCOUNT_ID=$2") ;;
			esac
			shift 2 ;;
		--notes-spent-usd)
			[ $# -ge 2 ] || die "$1 needs a value"
			[[ "$2" =~ ^[0-9]{1,6}(\.[0-9]{1,4})?$ ]] || die "$1 takes an amount in dollars like 7.25, not $2"
			# Home's figure is this month's: the month it was given in goes with it.
			notes_ids+=("NOTES_SPENT=$(date -u +%Y-%m) $2")
			shift 2 ;;
		--no-stop) stop=0; shift ;;
		--preflight-only) preflight_only=1; shift ;;
		--from-boot) from_boot=1; shift ;; # internal: the @reboot line's run
		-h | --help) sed -n '2,/^set -E/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
		-*) die "unknown option $1" ;;
		*) [ -z "$url" ] || die "one RUN_URL only"; url=$1; shift ;;
	esac
done
[ -n "$url" ] || die "usage: box-rebuild.sh [options] s3://<bucket>/rebuild-checkpoints/transfer/<run>"
[ "$fresh" = 0 ] || [ "$refire" = 1 ] || die "--fresh goes with --refire (a run's first job always starts fresh)"
[ "$preflight_only" = 0 ] || [ "$from_boot" = 0 ] || die "--preflight-only is never the @reboot line's"
url=${url%/}
case "$url" in s3://?*/?*) ;; *) die "RUN_URL must be s3://<bucket>/.../<run>, not $url" ;; esac
run=${url##*/}
[[ "$run" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "the run name '$run' must be lowercase letters, digits and hyphens"
case "$build_dir" in /?*) ;; *) die "--build-dir must be an absolute path, not $build_dir" ;; esac
case "$data_root" in /?*/?*) ;; *) die "--data-root must be an absolute path at least two levels deep, not $data_root" ;; esac
[[ "$data_root" =~ ^[A-Za-z0-9._/-]+$ ]] || die "--data-root has a character .env should not carry"
[[ "$rebuild_memory" =~ ^[0-9]+[MG]$ ]] || die "--rebuild-memory must look like 44G"
[ "$contours_memory" = auto ] || [[ "$contours_memory" =~ ^[1-9][0-9]{0,5}[MG]$ ]] ||
	die "--contours-memory must look like 12G, or be auto"
mib_of() { case "$1" in *G) echo $((${1%G} * 1024)) ;; *M) echo "${1%M}" ;; esac; }
[ "$contours_memory" = auto ] || [ "$(mib_of "$contours_memory")" -ge 2048 ] ||
	die "--contours-memory must be at least 2G; 2G was already too little on the Blue Ridge"
[[ "$tile_threads" =~ ^[1-9][0-9]?$ ]] || die "--tile-threads must be a whole number of at least 1"
[[ "${graph_parallelism:-2}" =~ ^[1-9][0-9]?$ ]] || die "--graph-parallelism must be a whole number of at least 1"
[[ "${conflation_workers:-2}" =~ ^[1-9][0-9]?$ ]] || die "--conflation-workers must be a whole number of at least 1"
[[ "${extract_writers:-2}" =~ ^[1-9][0-9]?$ ]] || die "--extract-writers must be a whole number of at least 1"
[[ "$deadline_hours" =~ ^[1-9][0-9]{0,2}$ ]] && [ "$deadline_hours" -le 720 ] ||
	die "--deadline-hours must be a whole number from 1 to 720"

AWS=${CLOUD_AWS:-aws}
DOCKER=${CLOUD_DOCKER:-docker}
SUDO=${CLOUD_SUDO-sudo}
GIT=${CLOUD_GIT:-git}
POLL_S=${CLOUD_POLL_S:-60}
POWEROFF=${CLOUD_POWEROFF:-sudo poweroff}
work="${CLOUD_RUNS:-$HOME/cloud-runs}/$run"
state="$work/state"
# --preflight-only writes nothing on the box; its scratch (the bucket's MANIFEST.txt, other runs'
# MANIFEST.txt) is a temporary folder, gone at the end, as for every run.
tmp=$(mktemp -d)
[ "$preflight_only" = 1 ] || mkdir -p "$work/in" "$work/out" "$state"
if [ "$from_boot" = 1 ]; then
	# A launch of another run starts this box too, and its own command arrives over SSM a
	# minute or two after the boot: give it time to name its run, then leave the box to it.
	sleep "${CLOUD_BOOT_GRACE_S:-300}"
	marker=${CLOUD_LAUNCH_MARKER:-/var/lib/routemaker-launch/current}
	current=$(cut -d' ' -f2 "$marker" 2>/dev/null || true)
	if [ -n "$current" ] && [ "${current%/}" != "$url" ]; then
		# That launch's own copy has put its @reboot line in place of this one; leave it.
		echo "box-rebuild: the box came back for ${current%/}, not $url; leaving it to that run"
		exit 0
	fi
fi
# One copy at a time on the box, whatever its run: a second (a launch attached twice, a
# command SSM ran again, a hand-started one beside the launcher's) would restore the
# database and fire under the first. The lock goes when this process ends.
lock_file="${work%/*}/.box-rebuild.lock"
holder_file="${work%/*}/.box-rebuild.run"
if [ "$preflight_only" = 1 ]; then
	: # a test below: it never takes the lock
elif exec 9>"$lock_file" && ! flock -n 9; then
	holder=$(cat "$holder_file" 2>/dev/null || true)
	# A copy of this same run already carries it on (the @reboot line's, after a reclaim):
	# a launcher's command waits for it instead of failing and stopping the box under it.
	# The @reboot copy itself just leaves.
	if [ "$holder" = "$url" ] && [ "$from_boot" = 0 ]; then
		note "this run is already being carried on by another copy on the box; waiting for it to end"
		flock 9
		# That copy ended the run: nothing to carry on, and no @reboot line to put back.
		if [ -e "$state/upload.done" ]; then note "the other copy finished this run"; exit 0; fi
		if [ -e "$state/failed.done" ]; then note "the other copy ended this run as failed"; exit 1; fi
	else
		die "another box-rebuild.sh is already running on this box; follow it with tail -f ~/cloud-rebuild.log (or launch.sh --attach RUN_URL at home)"
	fi
fi
# A queue's run, back after a reclaim: not if the queue was stopped meanwhile (box-queue.sh, which
# then drops the @reboot line and powers off).
queue_dir="${work%/*}/.queue"
if [ "$from_boot" = 1 ] && [ -f "$queue_dir/box-queue.sh" ]; then
	bash "$queue_dir/box-queue.sh" carry-on "$url" 9>&- || exit 0
fi
# A test session (box-test.sh) gives way before anything here is read or changed: its containers
# go and the database is as the export left it. It refuses while a simulation runs.
if [ "$preflight_only" = 0 ] && [ -d "${work%/*}/.box-test" ]; then
	CLOUD_BUILD_DIR=$build_dir bash "$box_test" yield "$url" 8>&- 9>&- || die "the test box is in use (above); nothing was changed"
fi
[ "$preflight_only" = 1 ] || echo "$url" >"$holder_file"
CRONTAB=${CLOUD_CRONTAB:-crontab}
# Back from a reclaim, Docker and the network may still be starting: wait for Docker
# before anything asks it, so a slow boot is never read as a failed rebuild.
if [ "$from_boot" = 1 ]; then
	note "the box came back up; carrying run $run on"
	boot_wait=${CLOUD_BOOT_WAIT_S:-600}
	until "$DOCKER" info >/dev/null 2>&1; do
		if [ "$boot_wait" -le 0 ]; then
			# Off rather than idle and billed; the @reboot line tries again at the next start.
			echo "box-rebuild: Docker did not start within ${CLOUD_BOOT_WAIT_S:-600}s of the boot; powering off" >&2
			[ "$stop" = 0 ] || $POWEROFF || true
			exit 2
		fi
		sleep 5
		boot_wait=$((boot_wait - 5))
	done
fi
# The @reboot line that carries this run on after a reclaim: the same command, never
# --refire (that would fire a second job after every reboot), nor its --fresh.
boot_line() {
	local arg args=() self
	self=$(readlink -f "$0")
	for arg in "${orig_args[@]}"; do
		case "$arg" in --refire | --fresh | --from-boot) ;; *) args+=("$arg") ;; esac
	done
	printf '@reboot PATH=%q' "$PATH"
	[ -z "${AWS_REGION:-}" ] || printf ' AWS_REGION=%q' "$AWS_REGION"
	[ -z "${AWS_DEFAULT_REGION:-}" ] || printf ' AWS_DEFAULT_REGION=%q' "$AWS_DEFAULT_REGION"
	printf ' nohup bash %q --from-boot' "$self"
	printf ' %q' "${args[@]}"
	printf ' >>%q 2>&1 # rm-box-rebuild\n' "$HOME/cloud-rebuild.log"
}
set_boot_line() {
	local line
	line=$(boot_line)
	# cron reads % as a line break.
	case "$line" in *%*)
		note "WARNING: the command has a %, which cron cannot carry; after a spot reclaim, rerun this command"
		return 0 ;;
	esac
	local others
	others=$(other_cron_lines)
	{ [ -z "$others" ] || echo "$others"; echo "$line"; } | "$CRONTAB" - ||
		note "WARNING: could not add the @reboot line; after a spot reclaim, rerun this command"
}
# The crontab's other lines, read in full before it is written again.
other_cron_lines() {
	local tab
	tab=$("$CRONTAB" -l 2>/dev/null) || return 0
	grep -v '# rm-box-rebuild' <<<"$tab" || true
}
drop_boot_line() {
	local others
	"$CRONTAB" -l >/dev/null 2>&1 || return 0
	others=$(other_cron_lines)
	{ [ -z "$others" ] || echo "$others"; } | "$CRONTAB" - || true
}
if [ "$refire" = 1 ] && [ "$preflight_only" = 0 ]; then
	# Whether the new job may resume: kept in the state, not only in this process, so an
	# @reboot copy (which never has --refire or --fresh) fires the way this one would have.
	# A run fired before these files existed has fire.done: it counts as fired.
	# Its page too: the new bundle's approval code must never go on the first build's report.
	rm -f "$state/report.done" "$work/report"/change-report.html*
	[ ! -e "$state/fire.done" ] || touch "$state/fired-before"
	if [ "$fresh" = 1 ]; then touch "$state/fresh-wanted"; else rm -f "$state/fresh-wanted"; fi
	rm -f "$state/fire.done" "$state/job" "$state/failed-after-swap" "$state/wait.done" "$state/after.done" "$state/notes.done" "$state/notes-sent.done" "$state/keep.done" "$state/beta.done" "$state/export.done" "$state/map-sent.done" "$state/upload.done" "$state/prune.done" "$state/failed.done"
fi
# --notes and its ids (none secret), remembered for the run like the extras.
if [ "$notes" = 1 ]; then
	printf '%s\n' ${notes_ids[@]+"${notes_ids[@]}"} >"$tmp/notes.env"
	grep -q '^ANTHROPIC_FEDERATION_RULE_ID=' "$tmp/notes.env" &&
		grep -q '^ANTHROPIC_ORGANIZATION_ID=' "$tmp/notes.env" ||
		die "--notes needs --notes-rule and --notes-org (docs/OPERATIONS.md, \"Notes for the noteless ratings on the box\")"
fi
[ "$pack_graphs" = 0 ] || [ "$beta_bundle" = 1 ] || [ -e "$state/beta-wanted" ] || die "--pack-graphs goes with --beta-bundle"
if [ "$preflight_only" = 0 ]; then
	if [ "$beta_bundle" = 1 ]; then touch "$state/beta-wanted"; elif [ -e "$state/beta-wanted" ]; then beta_bundle=1; fi
	if [ "$pack_graphs" = 1 ]; then touch "$state/pack-wanted"; elif [ -e "$state/pack-wanted" ]; then pack_graphs=1; fi
	# The extras asked for, remembered for the run like the beta bundle.
	[ "$contours" = 0 ] || touch "$state/contours-wanted"
	[ "$photon" = 0 ] || touch "$state/photon-wanted"
	[ "$basemap" = 0 ] || touch "$state/basemap-wanted"
	[ "$census" = 0 ] || touch "$state/census-wanted"
	[ "$keep" = 0 ] || touch "$state/keep-wanted"
	if [ "$notes" = 1 ]; then cp "$tmp/notes.env" "$state/notes.env" && touch "$state/notes-wanted"; fi
fi
wanted=()
for x in contours photon basemap census; do
	if [ -e "$state/$x-wanted" ] || [ "${!x}" = 1 ]; then wanted+=("$x"); fi
done
# Checked against wanted, not the flag, so a resume of a --contours run may name it alone.
if [ "$contours_memory" != auto ] && [[ " ${wanted[*]-} " != *" contours "* ]]; then
	die "--contours-memory goes with --contours"
fi
# The AWS CLI wants a region; on the box it is the box's own, from the instance metadata.
if [ -z "${AWS_DEFAULT_REGION:-}${AWS_REGION:-}" ]; then
	token=$(curl -sf -m 5 -X PUT http://169.254.169.254/latest/api/token \
		-H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null) &&
		AWS_DEFAULT_REGION=$(curl -sf -m 5 -H "X-aws-ec2-metadata-token: $token" \
			http://169.254.169.254/latest/meta-data/placement/region 2>/dev/null) &&
		export AWS_DEFAULT_REGION || true
fi

# Once the rebuild is fired nobody is watching, so from then on the box powers off when
# this script ends, however it ends (unless --no-stop). Before that a failure is a typo
# or a missing file, and the box stays up for you to fix it.
unattended=0
# A run its queue started (box-queue.sh, whose copy outlives the checkouts): told how the run
# ended, it says whether the box goes on with the next one. Nobody is watching a queue either.
queued=0
if [ "$preflight_only" = 0 ] && [ -f "$queue_dir/box-queue.sh" ] &&
	[ "$(cat "$queue_dir/running" 2>/dev/null)" = "$url" ]; then
	queued=1
fi
queue_ended() { # RC: 0 when the queue goes on, so the box stays up
	[ "$queued" = 1 ] || return 1
	queued=0
	bash "$queue_dir/box-queue.sh" ended "$url" "$1" 9>&-
}
# Back after a reclaim nobody is watching, even before the fire: a failure powers off.
[ "$from_boot$queued" = 00 ] || unattended=1
powered_off=0
power_off() {
	[ "$stop" = 1 ] && [ "$powered_off" = 0 ] || return 0
	powered_off=1
	note "powering off; start the box again to look, or rerun this command to carry on"
	$POWEROFF || true
}
# Whether this box's own power-off has come due: the dead-man shutdown (`shutdown -P +N`, set
# by the launcher and again below) is the run's time being up, so that shutdown ends the run as
# failed rather than leaving it to come back.
own_power_off_due() {
	local scheduled=${CLOUD_SHUTDOWN_SCHEDULED:-/run/systemd/shutdown/scheduled} usec
	[ -r "$scheduled" ] || return 1
	usec=$(sed -n 's/^USEC=//p' "$scheduled" 2>/dev/null)
	[[ $usec =~ ^[0-9]+$ ]] || return 1
	[ "$((usec / 1000000))" -le "$(date +%s)" ]
}
# Whether AWS is taking the box back now (a spot reclaim). On Ubuntu the units this script runs
# under (cron's, the SSM agent's) stop with KillMode=process, so at a shutdown it is often not
# signalled at all: Docker stops first and a step fails. Asked before any exit is taken for a
# failure. Only the reclaim notice counts: any other shutdown (the box's own power-off, a stop
# by hand) ends the run as it stands.
going_down() {
	own_power_off_due && return 1
	local imds=${CLOUD_IMDS:-http://169.254.169.254} token
	token=$(curl -sf --connect-timeout 1 -m 2 -X PUT "$imds/latest/api/token" \
		-H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null) || return 1
	# The spot interruption notice: there only while AWS is taking the box back.
	curl -sf --connect-timeout 1 -m 2 -H "X-aws-ec2-metadata-token: $token" \
		"$imds/latest/meta-data/spot/instance-action" >/dev/null 2>&1
}
# What failed, for RUN_URL/failed/REASON.txt: the step (step(), below), the reason (die's
# message, or the wait's), and what to do next.
cur_step=start fail_reason="" fail_hint="" keep_boot_line=0 status_pid=""
die() {
	sf_fail_open
	echo "box-rebuild: $*" >&2
	[ -n "$fail_reason" ] || fail_reason=$*
	exit 2
}
send_reason() {
	[ "$preflight_only" = 0 ] && [ -d "$work" ] || return 0
	[ -n "$fail_hint" ] || fail_hint="read the end of ~/cloud-rebuild.log (in this folder), fix the cause and run the same command again; it carries on from step $cur_step"
	printf 'step=%s\nreason=%s\nhint=%s\n' "$cur_step" "${fail_reason:-exited with an error in step $cur_step}" "$fail_hint" >"$work/REASON.txt"
	timeout 120 "$AWS" s3 cp "$work/REASON.txt" "$url/failed/REASON.txt" --only-show-errors >/dev/null 2>&1 ||
		note "WARNING: could not send failed/REASON.txt"
}
# shellcheck disable=SC2329 # invoked by the trap below
on_exit() {
	local rc=$?
	rm -rf "$tmp"
	if [ -n "$status_pid" ]; then kill "$status_pid" 2>/dev/null || true; fi
	if [ "$preflight_only" = 1 ]; then
		sf_fail_open
		# shellcheck disable=SC2154 # sf_total: scripts/lib/script-format.sh's
		if [ "$rc" = 0 ]; then echo "BOX PREFLIGHT: ALL $sf_total PASSED"; else echo "BOX PREFLIGHT: FAILED" >&2; fi
		return 0
	fi
	# The notes step's token refresher and token, whatever ended this script in that step.
	if declare -F notes_token_drop >/dev/null; then notes_token_drop; fi
	# The places files being made: a run that carries on starts them again.
	if declare -F places_stop >/dev/null; then places_stop; fi
	if declare -F progress_stop >/dev/null; then progress_stop; fi
	# The run is another box's: no reason or log of this one's in its folder.
	if [ "$stood_down" = 1 ]; then
		queue_ended 3 || true
		power_off
		return 0
	fi
	# A shutdown (a spot reclaim) is not the run's end: the @reboot line carries it on, from
	# the step it was in (a step is marked done only once it has finished).
	if [ "$signalled" = 1 ] && ! own_power_off_due; then return 0; fi
	if [ "$rc" != 0 ] && going_down; then
		echo "box-rebuild: AWS is taking the box back (a spot reclaim): not a failed run; it carries on from this step when the box is back" >&2
		return 0
	fi
	# A failed upload (keep_boot_line) is not the queue's end: the next start carries both on.
	[ "$rc" = 0 ] || [ "$keep_boot_line" = 1 ] || queue_ended "$rc" || true
	[ "$keep_boot_line" = 1 ] || drop_boot_line
	# Unattended, send_failed_logs (below) sends it with the logs.
	if [ "$rc" != 0 ] && [ "$unattended" = 0 ]; then send_reason; fi
	# The last line goes before a power-off, so it reaches the log.
	[ "$finished" = 1 ] || sf_finish "$rc"
	if [ "$rc" != 0 ] && [ "$unattended" = 1 ]; then
		# Not there yet when a check failed: then only the reason goes.
		if declare -F send_failed_logs >/dev/null; then send_failed_logs; else send_reason; fi
		power_off
	fi
}
signalled=0 finished=0 failed_sent=0 stood_down=0
trap on_exit EXIT
trap 'signalled=1; exit 143' TERM

# --- one box at a time on a run ----------------------------------------------------------
# RUN_URL/owner.txt names the box that has the run (box=<instance id>) and when that was asked
# for (claimed=). A command from home or by hand takes the run for this box; the @reboot line
# never does, nor a command older than the last claim (SSM can run one again after a restart).
# So a spot box that AWS starts again by itself after the run has moved stands down: its @reboot
# line goes and it powers off. Asked at the start, before the fire, at every poll's copy of the
# progress (box_progress.py) and before each upload.
box_id=${CLOUD_BOX_ID:-}
if [ -z "$box_id" ] && [ "$preflight_only" = 0 ]; then
	imds=${CLOUD_IMDS:-http://169.254.169.254} box_id_file="${work%/*}/.box-id"
	instance_id=$(token=$(curl -sf --connect-timeout 2 -m 5 -X PUT "$imds/latest/api/token" \
		-H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null) &&
		curl -sf --connect-timeout 2 -m 5 -H "X-aws-ec2-metadata-token: $token" \
			"$imds/latest/meta-data/instance-id" 2>/dev/null) || instance_id=""
	# The first name a box claims a run under stays its name, whatever the metadata says later:
	# with another, it would take its own claim for another box's. An instance's id never changes,
	# so one instance id recorded and another answering is a disk copied to another box.
	box_id=$(cat "$box_id_file" 2>/dev/null) || box_id=""
	if [ -z "$box_id" ] || { [[ "$box_id $instance_id" == i-*" i-"* ]] && [ "$box_id" != "$instance_id" ]; }; then
		box_id=${instance_id:-box-$(od -An -N8 -tx8 /dev/urandom | tr -d ' ')}
		echo "$box_id" >"$box_id_file"
	fi
fi
owner_box="" owner_at=0
# 0 read, 1 there is none, 2 S3 did not say or it names no box: unknown, never another's.
read_owner() {
	local rc=0
	owner_box="" owner_at=0
	if timeout 120 "$AWS" s3 cp "$url/owner.txt" "$tmp/owner.txt" --only-show-errors >/dev/null 2>&1; then
		owner_box=$(sed -n 's/^box=//p' "$tmp/owner.txt" | tail -n1)
		owner_at=$(sed -n 's/^claimed=//p' "$tmp/owner.txt" | tail -n1)
		[[ "$owner_at" =~ ^[0-9]{1,12}$ ]] || owner_at=0
		[ -n "$owner_box" ] || return 2
		return 0
	fi
	timeout 120 "$AWS" s3 ls "$url/owner.txt" >/dev/null 2>&1 || rc=$?
	[ "$rc" = 1 ] || return 2
	return 1
}
claim_run() { # WHEN
	{ printf 'box=%s\nclaimed=%s\n' "$box_id" "$1" >"$tmp/claim.txt" &&
		timeout 120 "$AWS" s3 cp "$tmp/claim.txt" "$url/owner.txt" --only-show-errors >/dev/null 2>&1; } ||
		note "WARNING: could not write $url/owner.txt; make sure no other box works on this run"
}
# Nothing is sent to RUN_URL: it is the other box's now.
stand_down() {
	stood_down=1
	note "run $run is on another box now ($owner_box): this one drops its @reboot line and stops"
	if declare -F progress_stop >/dev/null; then progress_stop; fi
	drop_boot_line
	if [ "$stop" = 0 ] && declare -F compose >/dev/null; then compose stop rebuild >/dev/null 2>&1 || true; fi
	exit 3
}
# Before what only the run's own box may do. No answer from S3 is not another owner.
still_ours() {
	local rc=0
	read_owner || rc=$?
	if [ "$rc" = 0 ] && [ "$owner_box" != "$box_id" ]; then stand_down; fi
}
if [ "$preflight_only" = 0 ]; then
	owner_rc=0 claim_at=${CLOUD_LAUNCHED:-$(date +%s)}
	[[ "$claim_at" =~ ^[0-9]{1,12}$ ]] || claim_at=$(date +%s)
	for ((try = 1; try <= 3; try++)); do
		owner_rc=0
		read_owner || owner_rc=$?
		[ "$owner_rc" = 2 ] || break
		[ "$try" = 3 ] || sleep "${CLOUD_RETRY_S:-30}"
	done
	[ "$owner_rc" != 2 ] || note "WARNING: cannot read $url/owner.txt now; asked again before anything is sent"
	if [ "$owner_rc" = 0 ] && [ "$owner_box" != "$box_id" ] &&
		{ [ "$from_boot" = 1 ] || [ "$claim_at" -le "$owner_at" ]; }; then
		stand_down
	fi
	if [ "$from_boot" = 0 ]; then
		if [ "$claim_at" -gt "$owner_at" ]; then claim_run "$claim_at"; fi
	elif [ "$owner_rc" = 1 ]; then
		claim_run 0 # a run begun before owner.txt existed
	fi
fi
[ "$preflight_only" = 1 ] || set_boot_line
# A reboot loses the launcher's dead-man power-off; set one again, the wait's own deadline
# plus six hours for the steps before it. A deadline past a day re-arms it on every start
# too: the launcher's own power-off comes at its --timeout-hours plus one (48 hours at most),
# which would cut a longer run off. A new `shutdown -P` replaces the one scheduled before.
if [ "$preflight_only" = 0 ] && [ "$stop" = 1 ] && { [ "$from_boot" = 1 ] || [ "$deadline_hours" -gt 24 ]; }; then
	$SUDO shutdown -P "+$(((deadline_hours + 6) * 60))" "RouteMaker box-rebuild: the run's time is up" >/dev/null 2>&1 ||
		note "WARNING: could not schedule the dead-man power-off"
fi
finish() {
	[ "$1" = 0 ] || [ "$failed_sent" = 1 ] || send_reason
	# The queue's own @reboot line has replaced this run's by then.
	if queue_ended "$1"; then keep_boot_line=1 stop=0; else drop_boot_line; fi
	# The last line before the power-off, which could cut it off.
	sf_finish "$1"
	finished=1
	power_off
	exit "$1"
}

done_already() { [ -e "$state/$1.done" ]; }
mark() { date -u +%Y%m%dT%H%M%SZ >"$state/$1.done"; }
compose() { (cd "$build_dir" && "$DOCKER" compose "$@"); }
env_value() { sed -n "s/^$1=//p" "$build_dir/.env" | tail -n1; }
psql_() { compose exec -T postgis psql -U "$pguser" -d "$pgdb" -AtX -v ON_ERROR_STOP=1 -c "$1" </dev/null; }
manifest_file="$work/in/MANIFEST.txt"
manifest() { sed -n "s/^$1=//p" "$manifest_file" | tail -n1; }

# Whose data the data root and its database hold: the box has one of each, shared by its runs.
# A run carried on or refired after another used the box unpacks, restores and builds again from
# its own inputs, as a new run does (what it had built there is gone). One already exported
# has only its upload left, which reads none of it.
data_owner_file="$data_root/.cloud-run"
# The run's name alone, on a box last used before that record: read until this one is written.
older_owner_file="${work%/*}/.box-rebuild.db"
claim_data() { echo "$url" | $SUDO tee "$data_owner_file" >/dev/null && rm -f "$older_owner_file"; }
data_owner=$(cat "$data_owner_file" 2>/dev/null || sed "s|^|${url%/*}/|" "$older_owner_file" 2>/dev/null || true)
data_replaced=0
# --- progress kept in the bucket (scripts/cloud/box_progress.py) ----------------------------
progress_script=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box_progress.py
progress_dir="$work/progress" progress_pid="" progress_last=0 progress_warned=0
# As root: the rebuild's files are its container's user's. Nice: the build comes first.
progress_py() { # ACTION [OPTION...]
	local action=$1
	shift
	mkdir -p "$progress_dir/tmp"
	$SUDO env PATH="$PATH" AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-${AWS_REGION:-}}" \
		nice -n 19 python3 -I "$progress_script" "$action" --run-url "$url" --data-root "$data_root" \
		--box "$box_id" --aws "$AWS" --docker "$DOCKER" --build-dir "$build_dir" \
		--record "$progress_dir/record.json" --scratch "$progress_dir/tmp" --pid-file "$progress_dir/pid" \
		--retry-s "${CLOUD_RETRY_S:-30}" --min-free "$((${CLOUD_PROGRESS_FLOOR_GB:-20} * 1073741824))" "$@"
}
if [ -n "$data_owner" ] && [ "$data_owner" != "$url" ] && ! done_already export &&
	{ done_already data || done_already restore || done_already fire; }; then
	data_replaced=1
fi
# Whether another box of this run got further than what this one holds: then this one unpacks and
# restores as a new box does, and step fire picks that progress up. This box's own is as new when
# no other box worked on the run since. Not once its build is done, nor after --refire --fresh.
takeover=0
if [ "$preflight_only" = 0 ] && ! done_already wait && ! done_already export && [ ! -e "$state/fresh-wanted" ]; then
	holds=()
	if [ "$data_replaced" = 0 ] && { done_already fire || [ -e "$state/fired-before" ]; }; then
		holds=(--holds)
	fi
	if ! peeked=$(progress_py peek ${holds[@]+"${holds[@]}"} 2>&1); then
		if [ "${#holds[@]}" = 0 ]; then
			takeover=1 # firing without it would start fresh over it: step progress finds out
		else
			note "WARNING: cannot tell whether $url/progress/ is newer than this box's own progress ($(tail -n1 <<<"$peeked")); going on with its own"
		fi
	elif [ "$peeked" = take ]; then
		takeover=1
		note "$url/progress/ has progress of this run that this box does not hold; it is picked up before the fire"
	fi
fi
if [ "$preflight_only" = 0 ] && { [ "$data_replaced" = 1 ] || [ "$takeover" = 1 ]; }; then
	[ "$data_replaced" = 0 ] ||
		note "$data_root and its database hold another run's data ($data_owner); this run unpacks, restores and builds again from its own inputs"
	for x in data restore census fire wait after beta failed; do rm -f "$state/$x.done"; done
	rm -f "$state/job" "$state/fired-before" "$state/fresh-wanted" "$state/failed-after-swap"
	for f in reference.tar elevation.tar extracts.tar "$(manifest backup 2>/dev/null || true)"; do
		[ -f "$work/in/$f" ] || rm -f "$state/fetch.done"
	done
fi
G=1073741824
# Size, used and free bytes of the volume a path is on (its nearest folder that exists).
DF=${CLOUD_DF:-df}
disk_of() {
	local d=$1
	until [ -e "$d" ]; do d=$(dirname "$d"); done
	"$DF" -B1 --output=size,used,avail "$d" | tail -n1 | awk '{ print $1, $2, $3 }'
}
# Tries a command three times, waiting CLOUD_RETRY_S (30) seconds, then twice that: for the
# bucket's copies, which a dropped connection ends after the CLI's own retries.
retry3() {
	local try
	for try in 1 2 3; do
		"$@" && return 0
		[ "$try" = 3 ] || {
			note "that failed (try $try of 3); trying again in $((${CLOUD_RETRY_S:-30} * try))s"
			sleep $((${CLOUD_RETRY_S:-30} * try))
		}
	done
	return 1
}

# --- status ------------------------------------------------------------------------------
# One line in RUN_URL/status.txt, for launch.sh --attach at home: at each step, and every
# CLOUD_STATUS_S (600) seconds from a background loop that reads the step from the state.
step() {
	cur_step=$1
	[ "$preflight_only" = 0 ] || return 0
	echo "$*" >"$state/step"
	send_status
}
send_status() {
	local pct
	pct=$(disk_of "$work" 2>/dev/null | awk '$1 > 0 { printf "%d%%", 100 * $2 / $1 }')
	echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) run=$run step=$(cat "$state/step" 2>/dev/null) disk=${pct:-unknown}" >"$state/status.txt" &&
		timeout 120 "$AWS" s3 cp "$state/status.txt" "$url/status.txt" --only-show-errors >/dev/null 2>&1 || true
}
status_loop() {
	while sleep "${CLOUD_STATUS_S:-600}"; do
		kill -0 "$1" 2>/dev/null || exit 0
		send_status
	done
}
if [ "$preflight_only" = 0 ]; then
	status_loop "$$" </dev/null >/dev/null 2>&1 9>&- &
	status_pid=$!
fi

# --- what prune-early deletes ------------------------------------------------------------
# The older finished runs' bulk on this box (a result, a beta bundle and inputs' tars, tens of
# GB, every byte of it in S3), an unfinished run's inputs' tars (a copy of S3's), and the
# earlier runs' graphs go before this run fetches: the disk is fullest mid-run, and
# 2026-12-18's run ended at 105.8 of 155 GB with the next build ~40% larger (the build memory
# review, 2026-12-22). Worked out first, so the pre-flight counts the room they free; the
# dumps stay until step prune, as before.
parent=${url%/*}
prune_warn() { note "WARNING: $*; delete it by hand (docs/OPERATIONS.md, \"Rebuilding on the cloud box\")"; }
other_read_at() {
	local m="${work%/*}/$1/in/MANIFEST.txt"
	if ! [ -s "$m" ]; then
		m="$tmp/other-MANIFEST.txt"
		rm -f "$m"
		"$AWS" s3 cp "$parent/$1/in/MANIFEST.txt" "$m" --only-show-errors 2>/dev/null || return 0
	fi
	sed -n 's/^read_at=//p' "$m" | tail -n1
}
# Finished means its result is uploaded. A failed run is not: `--refire` builds it again from
# the same inputs, so they stay (in S3; on the box only its dump, see stale_inputs).
other_finished() {
	[ -e "${work%/*}/$1/state/upload.done" ] ||
		"$AWS" s3 ls "$parent/$1/out/SHA256SUMS" >/dev/null 2>&1
}
prunable() {
	local at
	at=$(other_read_at "$1")
	if ! [[ "$at" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || ! [[ "$at" < "$read_at" ]]; then
		note "keeping run $1's dump: it is not older than this run (read_at ${at:-unknown})"
		return 1
	fi
	{ ! built_not_sent "$1" && other_finished "$1"; } || {
		note "keeping run $1's dump: that run has no uploaded result (not built yet, or failed)"
		return 1
	}
}
# A finished run's bulk may go once this run is no older: runs made from one dump (send-inputs.sh
# --restamp, as a queue's often are) share its read_at. Its dump still waits for prunable.
bulk_prunable() {
	local at
	at=$(other_read_at "$1")
	[[ "$at" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] && ! [[ "$at" > "$read_at" ]] &&
		! built_not_sent "$1" && other_finished "$1"
}
# Built, its result or its beta bundle not uploaded: this disk holds the only copy, so its files
# stay, and the graphs the bundle links to.
built_not_sent() {
	local st="${work%/*}/$1/state"
	if [ -e "$st/map-sent.done" ] && [ -e "$st/beta.done" ] && [ ! -e "$st/upload.done" ]; then return 0; fi
	{ [ -e "$st/wait.done" ] || [ -e "$st/export.done" ]; } && [ ! -e "$st/map-sent.done" ] &&
		! other_finished "$1"
}
# An unfinished run no newer than this one (a failed run, yesterday's among them): this run's
# restore replaces the database it built from, so its inputs' tars on the box are only a copy of
# S3's. They go, and it fetches them again if it is ever carried on.
stale_inputs() {
	local at
	! built_not_sent "$1" || return 1
	at=$(other_read_at "$1")
	[[ "$at" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] && ! [[ "$at" > "$read_at" ]] && ! other_finished "$1"
}
# On the box, a finished older run's bulk: its inputs' tars, its result, beta bundle, after-build
# files and extras' output, all in S3 (its result was uploaded), so the disk does not fill run by
# run. Its MANIFEST.txt, state and logs stay. Its dump (db.tar, routemaker-*.dump) is the end-of-
# run prune's alone, after this run has finished (the owner's rule, 2026-10-16).
box_bulk() {
	local f
	for f in "$1/in"/*.tar "$1/out" "$1/beta" "$1/after" "$1/extras"; do
		if [ -e "$f" ] && [ "$f" != "$1/in/db.tar" ]; then echo "$f"; fi
	done
}
prune_box_bulk() {
	local f
	while IFS= read -r f; do
		[ -n "$f" ] || continue
		note "deleting an older finished run's files on the box: $f"
		rm -rf "$f" || prune_warn "could not delete $f"
	done <<<"$(box_bulk "$1")"
}
# The earlier runs' graphs go with their database: the box serves nothing, their results are in
# S3, and this run's first fire is --fresh, which deletes the checkpoints that could have resumed
# them. Left, the last run's set (17.5 GB on 2026-12-18) stayed through this whole run as
# `current` and then `previous`. Never once this run has fired (a --refire resumes the graphs it
# finished) or restored. Only the graph folders: tiles/transit/ and tiles/offline-packs/ are what
# the beta step (ship-data.sh) stages the schedule and the maps for no signal from.
graphs_go() {
	[ ! -e "$state/fired-before" ] && ! done_already fire && ! done_already restore
}
early_prune_paths() {
	local other variant f
	for other in "${work%/*}"/*/; do
		other=${other%/}
		[ "$other" != "$work" ] && [ -d "$other/in" ] || continue
		if bulk_prunable "${other##*/}"; then
			box_bulk "$other"
		elif stale_inputs "${other##*/}"; then
			for f in "$other/in"/*.tar; do
				if [ -e "$f" ] && [ "$f" != "$other/in/db.tar" ]; then echo "$f"; fi
			done
		fi
	done
	if graphs_go; then
		for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
			if [ -e "$data_root/tiles/$variant" ]; then echo "$data_root/tiles/$variant"; fi
		done
	fi
}

# --- pre-flight --------------------------------------------------------------------------
# Every check the box can make before it changes anything, numbered in the owner's format
# (PASSED or FAILED with the log at the end; --preflight-only: "BOX PREFLIGHT: ALL N PASSED").
# The last, the pipeline's own (rebuild_preflight), needs the stack: it runs just before the fire.
census_wanted=0
for x in ${wanted[@]+"${wanted[@]}"}; do [ "$x" != census ] || census_wanted=1; done
sf_begin box-rebuild $((9 + ${#wanted[@]} + census_wanted + (disk_gb > 0)))
# shellcheck disable=SC2034 # read by sf_finish (scripts/lib/script-format.sh)
[ "$preflight_only" = 1 ] || sf_log="$HOME/cloud-rebuild.log"
step preflight

sf_test "no other box-rebuild.sh is running on this box"
if [ "$preflight_only" = 1 ] && [ -d "${work%/*}/.box-test" ]; then
	CLOUD_BUILD_DIR=$build_dir bash "$box_test" yield --check "$url" || die "the test box is in use (above)"
fi
if [ "$preflight_only" = 1 ] && [ -e "$lock_file" ] && ! flock -n "$lock_file" true; then
	holder=$(cat "$holder_file" 2>/dev/null || true)
	[ "$holder" = "$url" ] ||
		die "box-rebuild.sh for ${holder:-another run} is running on this box; follow it with tail -f ~/cloud-rebuild.log"
	sf_skip "this run is being carried on by the copy already running"
else
	sf_pass
fi

sf_test "the run's inputs in the bucket are whole, and the same as the box's copy"
if ! "$AWS" s3 cp "$url/in/SHA256SUMS" "$tmp/SHA256SUMS" --only-show-errors >/dev/null 2>&1; then
	if done_already fetch; then
		# Where the bucket cannot be read now, the inputs already fetched are what the run builds.
		sf_skip "WARNING: cannot read $url/in/ now; the run builds what it fetched"
	elif ! "$AWS" s3 ls "$url/in/" >/dev/null 2>&1; then
		die "cannot list $url/in/: were the inputs sent?"
	else
		die "$url/in/ has no SHA256SUMS: send-inputs.sh did not finish. Run it again at home"
	fi
elif done_already fetch; then
	# A run carried on after send-inputs.sh sent other inputs to the same folder would build
	# what was fetched before and report it as this run: refuse instead (review pipeline-7).
	cmp -s "$tmp/SHA256SUMS" "$work/in/SHA256SUMS" ||
		die "$url/in/ has other inputs than this run fetched (SHA256SUMS differs); send them to a new run name, or remove $state to start this one again"
	sf_pass
else
	"$AWS" s3 cp "$url/in/MANIFEST.txt" "$tmp/MANIFEST.txt" --only-show-errors >/dev/null 2>&1 ||
		die "$url/in/ has no MANIFEST.txt; send the inputs again"
	(cd "$tmp" && grep ' [*]\{0,1\}MANIFEST\.txt$' SHA256SUMS | sha256sum --quiet --strict -c -) >/dev/null 2>&1 ||
		die "$url/in/MANIFEST.txt does not match its line in SHA256SUMS; send the inputs again"
	manifest_file="$tmp/MANIFEST.txt"
	sf_pass
fi
commit=$(manifest commit)
read_at=$(manifest read_at)
# The home deployment's map areas; a run sent before areas existed builds the home area.
areas=$(manifest areas)
areas=${areas:-dc-baltimore}
case "$areas" in *[!a-z,-]*) die "MANIFEST.txt names areas that are not area names: $areas" ;; esac
if [ -z "$rate_areas" ]; then
	rate_areas=$(cat "$state/rate-areas" 2>/dev/null || true)
elif [ "$preflight_only" = 0 ]; then
	echo "$rate_areas" >"$state/rate-areas"
fi
for x in ${rate_areas//,/ }; do
	[[ ",$areas," = *",$x,"* ]] || die "--rate-areas names $x, which this run does not build ($areas)"
done
backup=$(manifest backup)
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || die "MANIFEST.txt names no commit"
[[ "$read_at" =~ ^[0-9]{8}T[0-9]{6}Z$ ]] || die "MANIFEST.txt names no read_at"

sf_test "MANIFEST.txt's commit is the one this run started with"
started=$(cat "$state/commit" 2>/dev/null || true)
[ -z "$started" ] || [ "$started" = "$commit" ] ||
	die "this run was started at commit $started and MANIFEST.txt names $commit; send the inputs to a new run name, or remove $state to start this run again"
sf_pass

# One database serves every run on the box, and each restore replaces it. So a run that is to
# restore (a new one, or one whose data a later run replaced) stops while another's build may be
# only here.
sf_test "Docker is there, and the box's database is free for this run"
"$DOCKER" compose version >/dev/null 2>&1 ||
	die "Docker or its Compose is not installed: the box was probably first stopped before its user data had finished. Install it (docs/OPERATIONS.md, \"One-time setup\"), then run this again"
if [ "$data_replaced" = 1 ] || ! done_already restore; then
	for other in "${work%/*}"/*/; do
		other=$(basename "$other")
		[ "$other" != "$run" ] && built_not_sent "$other" || continue
		# Not exported, and its database replaced since: nothing is left to save.
		[ -e "${work%/*}/$other/state/export.done" ] || [ "${data_owner##*/}" = "$other" ] || [ -z "$data_owner" ] || continue
		die "run $other is built and its result is not seen in S3 (or its beta bundle is not). To keep it, start the box: it finishes the upload by itself. If it does not, run on the box: box-rebuild.sh $parent/$other. To give it up, delete its @reboot line (crontab -e), then ${work%/*}/$other"
	done
fi
sf_pass

sf_test "room on the box's disk for this run (its inputs, unpacked, and its result)"
read -r _ _ free <<<"$(disk_of "$work")"
[[ "$free" =~ ^[0-9]+$ ]] || die "cannot read the free space under ${work%/*}"
early_paths=$(early_prune_paths)
freed=0
if [ -n "$early_paths" ]; then
	mapfile -t early_list <<<"$early_paths"
	freed=$($SUDO du -scb -- "${early_list[@]}" 2>/dev/null | tail -n1 | cut -f1) || true
	[[ "$freed" =~ ^[0-9]+$ ]] || freed=0
fi
# What step prune-early frees counts: it runs before the fetch.
room=$((free + freed))
need=0 inputs=0
if ! done_already fetch; then
	listing=$("$AWS" s3 ls "$url/in/" 2>/dev/null) || die "cannot list $url/in/: were the inputs sent?"
	inputs=$(awk 'NF >= 4 && $3 ~ /^[0-9]+$/ { s += $3 } END { print s + 0 }' <<<"$listing")
	need=$((inputs * ${CLOUD_FREE_FACTOR:-4}))
	[ "$room" -ge "$need" ] ||
		die "the box has $((room / G)) GB free under ${work%/*} (with the $((freed / G)) GB step prune-early frees) and this run needs about $((need / G)) GB (${CLOUD_FREE_FACTOR:-4} times its $((inputs / G)) GB of inputs). Older runs' files: du -sh ${work%/*}/*; delete those of finished runs (their results are in S3)"
	sf_pass
else
	sf_skip "its inputs were fetched before; carrying the run on"
fi
if [ "$disk_gb" != 0 ]; then
	sf_test "the box's disk has the $disk_gb GB this launch asked for (--disk-gb)"
	if done_already fetch; then
		sf_skip "the run has begun to fill it"
	else
		[ "$room" -ge $((disk_gb * G)) ] ||
			die "the box has $((room / G)) GB free (with what step prune-early frees) and this run was launched with $disk_gb GB (--disk-gb); grow its volume first (an online resize)"
		sf_pass
	fi
fi
# Each extra's scratch on top (our guesses from the PC's runs: contours 16 GB for four areas;
# Photon the 5.1 GB dump, the 5 GB trimmed file and the index). Decided once per run: `go` or
# `skipped` in the state. A short disk skips the extra, never the run.
extra_label() { case "$1" in contours) echo "the topo lines (--contours)" ;; photon) echo "the place search index (--photon)" ;; basemap) echo "the base map (--basemap)" ;; census) echo "the Census setting file (--census)" ;; esac; }
# The Census files: our guess, about 2 GB for six states (Florida's and Pennsylvania's block
# zips are 353 and 409 MB, 2026-12-21) and the output.
extra_gb() { case "$1" in contours) echo "${CLOUD_CONTOURS_GB:-16}" ;; photon) echo "${CLOUD_PHOTON_GB:-25}" ;; basemap) echo "${CLOUD_BASEMAP_GB:-6}" ;; census) echo "${CLOUD_CENSUS_GB:-3}" ;; esac; }
on=()
for x in ${wanted[@]+"${wanted[@]}"}; do
	sf_test "room for $(extra_label "$x"), about $(extra_gb "$x") GB more"
	if [ -e "$state/$x.go" ]; then
		sf_skip "started before; carrying it on"
		on+=("$x")
	elif [ -e "$state/$x.skipped" ]; then
		sf_skip "WARNING: skipped earlier in this run for want of room"
	elif [ -e "$state/fetch.done" ]; then
		# Its room is only known before the run's own files are on the disk.
		sf_skip "WARNING: asked for after this run started; this run goes without it"
	elif [ "$room" -ge $((need + $(extra_gb "$x") * G)) ]; then
		need=$((need + $(extra_gb "$x") * G))
		[ "$preflight_only" = 1 ] || touch "$state/$x.go"
		on+=("$x")
		sf_pass
	else
		[ "$preflight_only" = 1 ] || touch "$state/$x.skipped"
		sf_skip "WARNING: $((room / G)) GB free and the run needs about $((need / G)); skipped, the map is built without it"
	fi
done
# The Census step is no background job: it runs in its turn, before the fire.
census_on=0 jobs_on=()
for x in ${on[@]+"${on[@]}"}; do
	if [ "$x" = census ]; then census_on=1; else jobs_on+=("$x"); fi
done
on=(${jobs_on[@]+"${jobs_on[@]}"})

# The rebuild's own gate (pipeline.tiles.disk_gate, the arithmetic of the gate run.py makes
# before its download), on the disk as it will be then, so a refusal ~12 minutes into the job
# (2026-12-22: 96% > 80%) is this line instead. Our guesses for what comes before the gate: the
# inputs fetched, 3 GB of new image layers, the Census files; the unpacked inputs and the
# restored database replace the last run's. The set it reserves is the one served now, or the
# one prune-early deletes (it records its size in tiles/deleted-set-bytes for the gate).
src_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/src
tiles_py() { $SUDO env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$src_dir" python3 -m pipeline.tiles "$@"; }
fired_now=0 refiring=0
if done_already fire && [ "$refire" = 0 ]; then fired_now=1; fi
if [ -e "$state/fired-before" ] || { [ "$refire" = 1 ] && done_already fire; }; then refiring=1; fi
sf_test "the rebuild's disk gate will pass (pipeline.tiles, the disk as it will be then)"
if [ "$fired_now" = 1 ]; then
	sf_skip "the rebuild was fired before"
elif [ "$refiring" = 1 ] && [ "$fresh" = 0 ] && [ ! -e "$state/fresh-wanted" ]; then
	sf_skip "a refire resumes its checkpoints; the rebuild's resume gate decides"
else
	read -r g_total g_used _ <<<"$(disk_of "$data_root")"
	at_gate=$((g_used - freed))
	done_already fetch || at_gate=$((at_gate + inputs))
	done_already images || at_gate=$((at_gate + 3 * G))
	if [ "$census_on" = 1 ] && ! done_already census; then at_gate=$((at_gate + $(extra_gb census) * G)); fi
	extract_now=$(tar -tvf "$work/in/extracts.tar" 2>/dev/null | awk '$NF ~ /source\.osm\.pbf$/ { print $3; exit }') ||
		true # none fetched yet: the estimate stands
	source_est=$(PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$src_dir" python3 -c \
		'import sys; from pipeline.source import estimated_bytes as b, geofabrik_extracts as g; print(b(g([a.strip() for a in sys.argv[1].split(",")])))' "$areas")
	set_now=$(tiles_py set-bytes "$data_root/tiles" 2>/dev/null) || set_now=0
	set_gone=$(cat "$data_root/tiles/deleted-set-bytes" 2>/dev/null) || set_gone=0
	[[ "$set_gone" =~ ^[0-9]+$ ]] && [ "$set_gone" -gt "$set_now" ] && set_now=$set_gone
	gate_fraction=${DISK_GATE_FRACTION:-$(env_value DISK_GATE_FRACTION 2>/dev/null || true)}
	gate_floor=${REBUILD_MIN_FREE_BYTES:-$(env_value REBUILD_MIN_FREE_BYTES 2>/dev/null || true)}
	gate_rc=0
	gate=$(tiles_py gate --total "$g_total" --used "$at_gate" --free $((g_total - at_gate)) \
		--set "$set_now" --source $((${extract_now:-0} > source_est ? ${extract_now:-0} : source_est)) \
		--min-free "${gate_floor:-$((20 * G))}" --fraction "${gate_fraction:-0.8}" 2>&1) || gate_rc=$?
	case "$gate_rc" in
		0) sf_pass ;;
		1) die "the rebuild would refuse at its disk gate: $gate (at the gate: $((at_gate / G)) of $((g_total / G)) GB used, after prune-early). Biggest folders: du -sh ${work%/*}/* $data_root/*" ;;
		*) die "could not work out the rebuild's disk gate: $(tail -n 3 <<<"$gate")" ;;
	esac
fi

sf_test "the rebuild's memory cap ($rebuild_memory) leaves PostGIS its 4G and the system 2G"
box_mib=$(awk '/^MemTotal:/ { print int($2 / 1024) }' "${CLOUD_MEMINFO:-/proc/meminfo}" 2>/dev/null || true)
[[ "$box_mib" =~ ^[1-9][0-9]*$ ]] || die "cannot read the box's memory from ${CLOUD_MEMINFO:-/proc/meminfo}"
# The extras' jobs run beside it with caps of their own: Photon 3 GiB, the topo lines
# --contours-memory. Auto is what is left after the rest, 16 GiB at most (so PostGIS keeps any
# more) and 2 GiB at least (less fails the test below); with it, PostGIS keeps only its 4 GiB.
# The measured figures: docs/OPERATIONS.md, "Topo lines and place search on the box".
photon_mib=0 contours_mib=0 contours_low=0
for x in ${on[@]+"${on[@]}"}; do [ "$x" != photon ] || photon_mib=3072; done
for x in ${on[@]+"${on[@]}"}; do
	[ "$x" = contours ] || continue
	if [ "$contours_memory" = auto ]; then
		contours_mib=$((box_mib - $(mib_of "$rebuild_memory") - 4096 - 2048 - photon_mib))
		[ "$contours_mib" -le 16384 ] || contours_mib=16384
		[ "$contours_mib" -ge 2048 ] || contours_mib=2048
		[ "$contours_mib" -ge 12288 ] || contours_low=1
	else
		contours_mib=$(mib_of "$contours_memory")
	fi
done
jobs_mib=$((photon_mib + contours_mib))
box_cpus=${CLOUD_NPROC:-$(nproc)}
[[ "$box_cpus" =~ ^[1-9][0-9]*$ ]] || die "cannot count the box's vCPUs ($box_cpus)"
[ $(($(mib_of "$rebuild_memory") + 4096 + 2048 + jobs_mib)) -le "$box_mib" ] ||
	die "the box has $box_mib MiB: the rebuild's $rebuild_memory, PostGIS's 4096 MiB, the system's 2048 MiB and the extras' $jobs_mib MiB do not fit. Give a smaller --rebuild-memory or --contours-memory, or use a larger box"
sf_pass
[ "$contours_low" = 0 ] ||
	note "WARNING: the topo lines get $contours_mib MiB (--contours-memory auto); the 2026-12-26 run peaked at 9,471 MB; pass --rebuild-memory 40G or a larger box"

census_bucket=${url#s3://}
census_s3=${CLOUD_CENSUS_S3:-s3://${census_bucket%%/*}/rebuild-checkpoints/cache/census}
# Each Census file not kept on the box or in the bucket answers its first byte: a census.gov
# that is down shows here, not as a run without its Setting line.
census_reach() {
	local list kind file name dir="${work%/*}/.census"
	list=$(python3 -I "$census_files" "$areas" 2>&1) || { echo "could not name the Census files for $areas"; return 1; }
	"$AWS" s3 cp "$census_s3/SHA256SUMS" "$tmp/census-SHA256SUMS" --only-show-errors >/dev/null 2>&1 ||
		: >"$tmp/census-SHA256SUMS"
	while read -r kind file; do
		name=${file##*/}
		if { cat "$dir/SHA256SUMS" 2>/dev/null || true; cat "$tmp/census-SHA256SUMS"; } | awk -v n="$name" '$2 == n || $2 == "*" n { f = 1 } END { exit !f }'; then
			continue
		fi
		"${CLOUD_CURL:-curl}" -fsS -o /dev/null -r 0-0 --connect-timeout 10 --max-time 30 "$file" >/dev/null 2>&1 ||
			{ echo "cannot reach $file ($kind)"; return 1; }
	done <<<"$list"
}
if [ "$census_wanted" = 1 ]; then
	sf_test "the Census files can be fetched (--census)"
	if [ "$census_on" = 0 ]; then
		sf_skip "the Census setting file is skipped in this run"
	elif done_already census || [ "$fired_now" = 1 ]; then
		sf_skip "fetched before"
	elif reach=$(census_reach); then
		sf_pass
	elif [ "$preflight_only" = 1 ]; then
		die "$reach. Try again later, or launch without --census to build without the Setting line"
	else
		# The owner's choice: the map is built without it, with the warning in the census step.
		sf_skip "WARNING: $reach; the census step tries again and the map is built without it if that fails"
	fi
fi

# The timezone database the tile build copies (tiles.TIMEZONE_CACHE under the rebuild's work
# folder, which cached_timezone_db reads): fetched after the images, before the fire, so a GitHub
# outage fails here and not hours in at the tile build.
tz_test="the timezone database is fetched (pipeline.tiles fetch-timezones)"
if [ "$fired_now" = 1 ]; then
	sf_test "$tz_test"
	sf_skip "the rebuild was fired before"
elif [ "$preflight_only" = 1 ]; then
	sf_test "$tz_test"
	sf_skip "fetched on the box just before the fire"
fi

# The pipeline's own checks of every input its later stages read (manage.py rebuild_preflight,
# where this build has it): 0 passed, 1 failed (its end on stderr), 2 none to run here. The
# Census files are checked only once the census step has made them (state/census.ok).
pipeline_preflight() {
	local out census_arg=--no-census
	[ ! -e "$state/census.ok" ] || census_arg=""
	compose exec -T rebuild ./manage.py rebuild_preflight --help </dev/null >/dev/null 2>&1 || return 2
	out=$(compose exec -T rebuild ./manage.py rebuild_preflight $census_arg </dev/null 2>&1) && return 0
	fail_reason="manage.py rebuild_preflight failed: $(grep -m1 FAIL <<<"$out" || tail -n1 <<<"$out")"
	tail -n 20 <<<"$out" >&2
	return 1
}
pipeline_test="the pipeline's own checks of this run's inputs (manage.py rebuild_preflight)"
if [ "$fired_now" = 1 ]; then
	sf_test "$pipeline_test"
	sf_skip "the rebuild was fired before"
elif [ "$preflight_only" = 1 ]; then
	sf_test "$pipeline_test"
	pf_rc=2
	if [ "$(cat "$state/commit" 2>/dev/null)" = "$commit" ]; then
		pf_rc=0
		pipeline_preflight || pf_rc=$?
	fi
	case "$pf_rc" in
		0) sf_pass ;;
		1) die "$fail_reason" ;;
		*) sf_skip "the rebuild's stack is not up yet; this test runs on the box just before the fire" ;;
	esac
fi
[ "$preflight_only" = 0 ] || exit 0

# --- prune-early -------------------------------------------------------------------------
step prune-early
# The graphs below may be another run's: from here on the data root is this one's.
if [ -d "$data_root" ] && ! done_already data; then claim_data; fi
# The served set's size, before its graphs go: the rebuild's gate reserves it (tiles.py).
if graphs_go && [ -d "$data_root/tiles" ]; then
	set_bytes=$(tiles_py set-bytes "$data_root/tiles" 2>/dev/null) || set_bytes=0
	if [[ "$set_bytes" =~ ^[0-9]+$ ]] && [ "$set_bytes" -gt 0 ]; then
		echo "$set_bytes" | $SUDO tee "$data_root/tiles/deleted-set-bytes" >/dev/null ||
			note "WARNING: could not record the deleted set's size; the rebuild's gate falls to its floor"
	fi
fi
while IFS= read -r f; do
	[ -n "$f" ] || continue
	note "deleting an earlier run's files on the box (its result or inputs are in S3): $f"
	if [[ "$f" == "$data_root"/* ]]; then
		$SUDO rm -rf "$f" || prune_warn "could not delete $f"
	else
		rm -rf "$f" || prune_warn "could not delete $f"
	fi
	# A run whose inputs went fetches them again if it is ever carried on.
	case "$f" in */in/*.tar) rm -f "${f%/in/*}/state/fetch.done" ;; esac
done <<<"$early_paths"
mark prune-early

# --- fetch -------------------------------------------------------------------------------
step fetch
if ! done_already fetch; then
	note "fetching $url/in/"
	rm -f "$work/in/SHA256SUMS"
	retry3 "$AWS" s3 cp "$url/in/" "$work/in/" --recursive --only-show-errors ||
		die "could not fetch $url/in/ after 3 tries; run the same command again (the box keeps what arrived)"
	[ -s "$work/in/SHA256SUMS" ] || die "$url/in/ has no SHA256SUMS: send-inputs.sh did not finish. Run it again at home"
	(cd "$work/in" && sha256sum --quiet -c SHA256SUMS) || die "a file in $work/in does not match SHA256SUMS; send it again"
	mark fetch
fi
manifest_file="$work/in/MANIFEST.txt"
[ "$(manifest commit)" = "$commit" ] || die "$work/in/MANIFEST.txt names another commit than the bucket's"
done_already restore || [ -f "$work/in/$backup" ] || die "MANIFEST.txt names $backup, which is not in $work/in"

# --- checkout ----------------------------------------------------------------------------
step checkout
# The clone is the box's, shared by its runs: one another run moved is checked out again, and
# its images built again.
if done_already checkout && [ "$("$GIT" -C "$build_dir" rev-parse HEAD 2>/dev/null)" != "$commit" ]; then
	note "$build_dir is no longer at $commit (another run checked out its own); checking it out again"
	rm -f "$state/checkout.done" "$state/images.done"
fi
if ! done_already checkout; then
	if [ ! -d "$build_dir/.git" ]; then
		note "cloning into $build_dir"
		"$GIT" clone --quiet "$repo_url" "$build_dir"
	fi
	[ -z "$("$GIT" -C "$build_dir" status --porcelain --untracked-files=no)" ] ||
		die "$build_dir has local changes; it is the box's build clone and should have none"
	"$GIT" -C "$build_dir" fetch --quiet --tags origin
	"$GIT" -C "$build_dir" checkout --quiet --detach "$commit"
	echo "$commit" >"$state/commit"
	mark checkout
fi
note "building commit $commit in $build_dir"

# --- env ---------------------------------------------------------------------------------
step env
set_env() {
	local key=$1 value=$2
	if grep -q "^$key=" "$build_dir/.env"; then
		sed -i "s|^$key=.*|$key=$value|" "$build_dir/.env"
	else
		printf '%s=%s\n' "$key" "$value" >>"$build_dir/.env"
	fi
}
if [ ! -f "$build_dir/.env" ]; then
	# Fresh secrets that never leave the box: it serves nobody, signs nobody in and
	# sends nothing, so nothing from home's .env is needed here.
	(umask 077 && cp "$build_dir/.env.example" "$build_dir/.env")
	for key in DJANGO_SECRET_KEY PGPASSWORD KEY_ENCRYPTION_KEY BOT_INTERNAL_SECRET; do
		set_env "$key" "$(openssl rand -hex 32)"
	done
fi
set_env TAG cloud
set_env DATA_ROOT "$data_root"
set_env COMPOSE_PROJECT_NAME routemaker
set_env RM_COVERAGE_AREAS "$areas"
# A Tuesday tick on a box left running records a pause instead of building;
# run_rebuild_now ignores it.
set_env WEEKLY_REBUILD_PAUSED 1
set_env REBUILD_TILE_CONCURRENCY "$tile_threads"
# The rebuild's parallel stages, turned up on the box only (docs/OPERATIONS.md, "The rebuild's
# parallel stages"). Each stays 1, the serial path, wherever this script does not run.
workers_for() { # <GiB of the rebuild's cap for each> <vCPUs for each>
	local n=$(($(mib_of "$rebuild_memory") / 1024 / $1))
	[ "$n" -le $((box_cpus / $2)) ] || n=$((box_cpus / $2))
	[ "$n" -ge 2 ] || n=2
	echo "$n"
}
set_env REBUILD_GRAPH_PARALLELISM "${graph_parallelism:-$(workers_for 22 4)}"
set_env REBUILD_CONFLATION_WORKERS "${conflation_workers:-$(workers_for 48 2)}"
set_env REBUILD_EXTRACT_WRITERS "${extract_writers:-$(workers_for 48 4)}"
# The rebuild's budget per attempt. Unset it is 8 hours, and a prep that runs past that is
# abandoned with no checkpoint. The beta's 23-hour ceiling is the nightly backup's window,
# which the box does not have (REBUILD_ON_CLOUD_BOX lifts it; config.settings), so an
# attempt here may run as long as this script waits for it: a build of many chunks is not
# assumed to fit in a day.
set_env REBUILD_ON_CLOUD_BOX 1
set_env REBUILD_TIMEOUT_S "$((deadline_hours * 3600))"

# PostGIS on the box, sized from the box's memory at run time so the same lines fit any
# instance. Our default (unmeasured), every value: what is left beside the rebuild's cap and
# 2 GiB for the system is PostGIS's cap (never under the 4G compose.yaml gives it); a quarter
# of that is shared_buffers (at most 8 GiB) and a sixteenth maintenance_work_mem (at most
# 2 GiB; autovacuum's three workers may each take as much), so half the cap is left for its
# own work and the file cache. Each changes how fast PostgreSQL works, not what a query
# returns: no planner setting (work_mem, the parallel query workers, effective_cache_size)
# is touched, since a different plan may hand rows over in another order. The asynchronous
# commit and the larger WAL suit a throwaway build database; fsync stays on, so a reclaim or
# a crash loses at most the last moment's commits, never the database.
# docs/OPERATIONS.md, "Rebuilding on the cloud box".
# box_mib, box_cpus and the extras' jobs_mib: read in the pre-flight's memory test.
pg_mib=$((box_mib - $(mib_of "$rebuild_memory") - 2048 - jobs_mib))
[ "$pg_mib" -ge 4096 ] || pg_mib=4096
pg_shared=$((pg_mib / 4))
[ "$pg_shared" -le 8192 ] || pg_shared=8192
pg_maintenance=$((pg_mib / 16))
[ "$pg_maintenance" -le 2048 ] || pg_maintenance=2048
# pg_restore's jobs: one per vCPU, at most 4 (our default, unmeasured). Each job building an
# index takes up to maintenance_work_mem of its own, so 4 jobs at 2 GiB is 8 GiB at most.
restore_jobs=$box_cpus
[ "$restore_jobs" -le 4 ] || restore_jobs=4
pg_parallel=$((box_cpus / 2))
[ "$pg_parallel" -le 4 ] || pg_parallel=4
[ "$pg_parallel" -ge 1 ] || pg_parallel=1
# --census: the downloads (step census) and this run's copy of the rebuild's setting.json.
census_dir="${work%/*}/.census"
census_out="$work/census"
census_rebuild="" census_env=""
if [ "$census_on" = 1 ]; then
	mkdir -p "$census_dir"
	# The rebuild counts its own roads from them (pipeline.census_setting); it warns and goes
	# on without them when a state's file is missing.
	census_env="
      REBUILD_CENSUS_DIR: /census"
	census_rebuild="    volumes:
      - \"$census_dir:/census:ro\""
fi
# REBUILD_MAX_ATTEMPTS: two runs of the job at most (config.procrastinate), so a failure that
# repeats ends the run in hours, not after five retries with waits up to 2.2 hours between.
cat >"$build_dir/compose.override.yaml" <<EOF
# Written by scripts/cloud/box-rebuild.sh on the cloud box only; never committed.
# A box of $box_mib MiB and $box_cpus vCPUs. The PostGIS values: our default (unmeasured).
services:
  rebuild:
    deploy:
      resources:
        limits: { memory: $rebuild_memory }
    environment:
      REBUILD_MAX_ATTEMPTS: "2"$census_env
$census_rebuild
  # refresh_places.py beside the build (box-places.sh). A service of its own, so that whatever finds
  # the build's container by its compose service (a memory sampler) never takes this one for it.
  # Its cap is our default: 7.0 GB was the most seen, cache included (2026-12-23). First to go if the box
  # itself runs out of memory.
  places:
    extends: { file: compose.yaml, service: rebuild }
    profiles: [places]
    oom_score_adj: 1000
    deploy:
      resources:
        limits: { memory: 8G }
  postgis:
    # compose.yaml's four logging settings first: this list replaces that one.
    command:
      - postgres
      - -c
      - log_min_error_statement=panic
      - -c
      - log_error_verbosity=terse
      - -c
      - log_statement=none
      - -c
      - log_min_duration_statement=-1
      - -c
      - shared_buffers=${pg_shared}MB
      - -c
      - maintenance_work_mem=${pg_maintenance}MB
      - -c
      - max_parallel_maintenance_workers=$pg_parallel
      - -c
      - synchronous_commit=off
      - -c
      - max_wal_size=8GB
      - -c
      - checkpoint_timeout=30min
    shm_size: 1g
    # The run's unpacked inputs, read-only: pg_restore reads the dump from there, with no
    # second copy inside the container.
    volumes:
      - "$work/in:/cloud-in:ro"
    deploy:
      resources:
        limits: { memory: ${pg_mib}M, cpus: "$box_cpus" }
EOF
pguser=$(env_value PGUSER); pguser=${pguser:-routemaker}
pgdb=$(env_value PGDATABASE); pgdb=${pgdb:-routemaker}

# --- data --------------------------------------------------------------------------------
step data
if ! done_already data; then
	note "preparing $data_root and unpacking the inputs"
	(cd "$build_dir" && $SUDO sh scripts/prepare_data_root.sh --env-file ./.env)
	claim_data
	for part in reference elevation extracts; do
		$SUDO rm -rf "${data_root:?}/$part"
		$SUDO tar -C "$data_root" --numeric-owner -xf "$work/in/$part.tar"
	done
	mark data
fi

# --- images ------------------------------------------------------------------------------
step images
if ! done_already images; then
	note "building the api and pipeline images (the first time takes a while)"
	compose build api rebuild
	mark images
fi
if ! done_already fire; then
	sf_test "$tz_test"
	tz_out=$(compose run --rm --no-deps -T rebuild python3 -m pipeline.tiles fetch-timezones \
		/data/rebuild/cache/tz_world.sqlite </dev/null 2>&1) ||
		die "$(tail -n1 <<<"$tz_out"); nothing was fired. Run the same command again later"
	sf_pass
fi

# --- extras ------------------------------------------------------------------------------
# Each a background job: `setsid nohup`, so it outlives a closed Session Manager window, and it
# holds state/<job>.lock while it runs (a lock goes with its process, so a reboot frees it) and
# writes its exit code to state/<job>.rc at the end. No rc and a free lock is a job a reboot
# stopped: it is started again. It never holds this script's lock (fd 9).
extras_dir="$work/extras"
job_state() {
	if [ -e "$state/$1.rc" ]; then
		if [ "$(cat "$state/$1.rc")" = 0 ]; then echo "done"; else echo failed; fi
	elif flock -n "$state/$1.lock" true; then
		echo gone
	else
		echo running
	fi
}
# Started at most three times in a run: a job a shutdown stopped may have ended `failed` (Docker
# stopped under it) rather than gone, so a failed one is tried again when the run carries on.
job_start() {
	local tries
	tries=$(cat "$state/$1.tries" 2>/dev/null || echo 0)
	case "$(job_state "$1")" in
		gone) ;;
		failed) [ "$tries" -lt 3 ] || return 0; rm -f "$state/$1.rc" ;;
		*) return 0 ;;
	esac
	[ "$tries" -lt 3 ] || { note "WARNING: $(extra_label "$1") was started 3 times; not again"; return 0; }
	echo $((tries + 1)) >"$state/$1.tries"
	mkdir -p "$extras_dir"
	note "starting $(extra_label "$1") in the background; its log is $extras_dir/$1.log"
	(
		exec 7>"$state/$1.lock" 8>&- 9>&-
		flock -n 7 || exit 0
		# shellcheck disable=SC2016 # the inner shell's
		CLOUD_CONTOURS_MIB=$contours_mib CLOUD_DATA_ROOT=$data_root setsid nohup bash -c '"$@"; rc=$?; echo "$rc" >"$0.part" && mv "$0.part" "$0"' \
			"$state/$1.rc" bash "$box_extra" "$1" "$build_dir" "$areas" "$extras_dir/$1" \
			</dev/null >>"$extras_dir/$1.log" 2>&1 &
	)
}
if ! done_already export; then
	for x in ${on[@]+"${on[@]}"}; do job_start "$x"; done
fi

# --- census ------------------------------------------------------------------------------
step census
# People, homes and jobs within half a mile of each road (routemaker.setting): the Census files
# of every state of the run's areas, downloaded before the fire. The rebuild counts them against
# the ways it reads from its own extract (pipeline.census_setting), not against the extract the
# PC sent, which held the home box alone (2026-12-22: no Setting west of it, Triumph Rd in
# Greene County PA among them).
# The downloads are also kept in the bucket, for a later run on a new box or disk: under
# rebuild-checkpoints/ (all the box's role reaches) but outside transfer/, so prune never
# touches them. The bucket's 14-day rule on rebuild-checkpoints/ expires them unless the owner
# narrows it to transfer/ (docs/OPERATIONS.md); an expired copy is downloaded again.
census_warn() { note "WARNING: no setting.json from this run: $*; the Setting line says urban or rural alone"; }
# The rebuild's own file, written at LOAD_REFERENCE_DATA.
census_made="$data_root/rebuild/setting.json"
census_s3_warn() { note "WARNING: census: $* ($census_s3; the run goes on)"; }
# The last line of checksum file $1 for file name $2 exactly (its filename field, never a pattern).
census_sum() { awk -v n="$2" '$2 == n || $2 == "*" n { line = $0 } END { if (line != "") print line }' "$1" 2>/dev/null; }
# A kept download is used when its checksum, logged when it was fetched, still matches.
census_have() {
	local line
	[ -s "$census_dir/$1" ] && line=$(census_sum "$census_dir/SHA256SUMS" "$1") && [ -n "$line" ] &&
		(cd "$census_dir" && echo "$line" | sha256sum --quiet -c - >/dev/null 2>&1)
}
# Logs a file's checksum in the local SHA256SUMS (its old line replaced).
census_log_sum() {
	{ awk -v n="$1" '$2 != n && $2 != "*" n' "$census_dir/SHA256SUMS" 2>/dev/null || true
		(cd "$census_dir" && sha256sum "$1"); } >"$census_dir/SHA256SUMS.part" &&
		mv "$census_dir/SHA256SUMS.part" "$census_dir/SHA256SUMS"
}
# The bucket's copy of one file, when the bucket's SHA256SUMS lists it and it still matches.
census_pull() {
	local sum
	sum=$(census_sum "$census_dir/SHA256SUMS.s3" "$1") && [ -n "$sum" ] || return 1
	if ! "$AWS" s3 cp "$census_s3/$1" "$census_dir/$1.part" --only-show-errors >/dev/null 2>&1; then
		rm -f "$census_dir/$1.part"
		census_s3_warn "could not fetch $1 from the bucket; downloading it"
		return 1
	fi
	if ! (cd "$census_dir" && echo "${sum%% *}  $1.part" | sha256sum --quiet -c - >/dev/null 2>&1); then
		rm -f "$census_dir/$1.part"
		census_s3_warn "the bucket's $1 fails its checksum; downloading it again"
		return 1
	fi
	mv "$census_dir/$1.part" "$census_dir/$1" && census_log_sum "$1"
}
# Sends the run's files the bucket lacks (or holds with another checksum), then SHA256SUMS last:
# the bucket's own lines for other files, and the local lines for the files it now holds.
census_push() {
	local name line pushed=0 ok=()
	for name in "$@"; do
		line=$(census_sum "$census_dir/SHA256SUMS" "$name")
		if grep -qxF "$line" "$census_dir/SHA256SUMS.s3" 2>/dev/null; then
			ok+=("$name")
		elif "$AWS" s3 cp "$census_dir/$name" "$census_s3/$name" --only-show-errors >/dev/null 2>&1; then
			ok+=("$name") pushed=$((pushed + 1))
		else
			census_s3_warn "could not keep $name in the bucket"
		fi
	done
	[ "$pushed" -gt 0 ] || return 0
	printf '%s\n' "${ok[@]}" >"$census_dir/SHA256SUMS.ok"
	awk 'NR == FNR { ok[$1] = 1; next }
		FILENAME ~ /\.s3$/ { if (!($2 in ok)) print; next }
		$2 in ok' "$census_dir/SHA256SUMS.ok" "$census_dir/SHA256SUMS.s3" "$census_dir/SHA256SUMS" \
		>"$census_dir/SHA256SUMS.push" || return 0
	if "$AWS" s3 cp "$census_dir/SHA256SUMS.push" "$census_s3/SHA256SUMS" --only-show-errors >/dev/null 2>&1; then
		note "census: $pushed file(s) kept in $census_s3"
	else
		census_s3_warn "could not send SHA256SUMS; the files sent are fetched again next time"
	fi
	rm -f "$census_dir/SHA256SUMS.ok" "$census_dir/SHA256SUMS.push"
}
census_make() {
	local list kind file name names=()
	if ! list=$(python3 -I "$census_files" "$areas"); then
		census_warn "could not name the Census files for $areas"
		return 2
	fi
	mkdir -p "$census_dir"
	rm -f "$census_dir/SHA256SUMS.s3"
	if ! "$AWS" s3 cp "$census_s3/SHA256SUMS" "$census_dir/SHA256SUMS.s3" --only-show-errors >/dev/null 2>&1; then
		: >"$census_dir/SHA256SUMS.s3"
		note "census: none kept in $census_s3 yet"
	fi
	while read -r kind file; do
		name=${file##*/}
		if census_have "$name"; then
			note "census: $name kept from an earlier run"
		elif census_pull "$name"; then
			note "census: $name fetched from $census_s3"
		else
			note "census: downloading $file"
			# A stalled transfer gives up (under 50 kB/s for 2 minutes) instead of holding the
			# run before its fire for as long as the SSM command lives.
			if ! "${CLOUD_CURL:-curl}" -fsSL --retry 5 --retry-all-errors --connect-timeout 30 \
				--speed-limit 50000 --speed-time 120 -o "$census_dir/$name.part" "$file"; then
				rm -f "$census_dir/$name.part"
				census_push ${names[@]+"${names[@]}"}
				census_warn "could not download $file"
				return 2
			fi
			mv "$census_dir/$name.part" "$census_dir/$name"
			census_log_sum "$name"
		fi
		names+=("$name")
		note "census: $kind $(census_sum "$census_dir/SHA256SUMS" "$name")"
	done <<<"$list"
	census_push "${names[@]}"
	rm -f "$census_dir/SHA256SUMS.s3"
	note "census: ${#names[@]} files for $areas in $census_dir; the rebuild counts its roads from them"
}
if [ "$census_on" = 1 ] && ! done_already census; then
	if done_already fire; then
		census_warn "the rebuild was fired before it"
	else
		note "fetching the Census files for the setting file (people, homes and jobs near each road)"
		# 0 made (the pipeline's pre-flight checks the files), 2 warned already.
		rm -f "$state/census.ok"
		census_rc=0
		census_make || census_rc=$?
		case "$census_rc" in
			0) touch "$state/census.ok" ;;
			2) ;;
			*) census_warn "the step stopped" ;;
		esac
	fi
	mark census
fi
# Never an earlier run's file: what is there after the build is this rebuild's. Before a fresh
# fire, and before the bucket's progress brings its own; never before a job that resumes a save
# point, which lists it.
census_drop() {
	[ "$census_on" = 1 ] || return 0
	$SUDO rm -f "$census_made" "$census_out/setting.json" ||
		note "WARNING: could not delete an earlier $census_made"
}

# --- restore -----------------------------------------------------------------------------
step restore
if ! done_already restore; then
	note "restoring $backup into a fresh database"
	compose down
	$SUDO rm -rf "${data_root:?}/postgres"
	# The earlier runs' graphs went at step prune-early; prepare_data_root.sh puts
	# tiles/<variant>/current back.
	(cd "$build_dir" && $SUDO sh scripts/prepare_data_root.sh --env-file ./.env)
	compose up -d --wait postgis
	rm -rf "$work/in/db" && (umask 077 && tar -C "$work/in" -xf "$work/in/$backup")
	[ -s "$work/in/db/routemaker.dump" ] || die "$backup holds no db/routemaker.dump"
	# The dump names schema `public`, which the fresh database already has (with the postgis
	# extensions the image creates): restored from a table of contents without that one line,
	# as receive-data.sh restores it on the beta.
	compose exec -T postgis pg_restore --list <"$work/in/db/routemaker.dump" >"$work/in/db/toc" ||
		die "could not read the table of contents of $backup"
	sed -i '/ SCHEMA - public /d' "$work/in/db/toc"
	compose exec -T postgis sh -c 'cat > /tmp/cloud.use' <"$work/in/db/toc"
	# One job per vCPU, at most 4 (restore_jobs). A parallel restore reads the dump from a
	# file, not from stdin: the same items and the same rows, only spread across the jobs.
	# The file is the one unpacked above, which compose.override.yaml mounts read-only at
	# /cloud-in (the whole in/ folder, so unpacking db.tar again needs no restart).
	compose exec -T postgis test -s /cloud-in/db/routemaker.dump </dev/null ||
		die "the postgis container does not see $work/in/db/routemaker.dump at /cloud-in; was it started before compose.override.yaml was written?"
	compose exec -T postgis pg_restore --no-owner --no-privileges -U "$pguser" -d "$pgdb" -L /tmp/cloud.use \
		-j "$restore_jobs" /cloud-in/db/routemaker.dump </dev/null ||
		die "pg_restore did not exit 0; the database is not a clean copy. Rerun this command to restore again"
	# The tables shipped with their person columns blanked (override, the junction ratings and
	# the Avoid junctions), each moving its id sequence past the loaded rows.
	for copy in "$work/in/db/blanked"/*.copy; do
		[ -f "$copy" ] || continue
		t=$(basename "$copy" .copy)
		header=$(head -n 1 "$copy" | tr -d '\r' | tr '\t' ',')
		case "$t$header" in *[!a-z0-9_,]*) die "db/blanked/$t.copy has an odd name or header" ;; esac
		{
			printf 'COPY public.%s (%s) FROM stdin WITH (FORMAT text, HEADER true);\n' "$t" "$header"
			cat "$copy"
			printf '\\.\n'
			printf "SELECT setval(pg_get_serial_sequence('public.%s', 'id'), coalesce(max(id), 1), max(id) IS NOT NULL) FROM public.%s;\n" "$t" "$t"
		} | compose exec -T postgis psql -U "$pguser" -d "$pgdb" -q -1 -v ON_ERROR_STOP=1 >/dev/null ||
			die "loading db/blanked/$t.copy failed. Rerun this command to restore again"
	done
	# ship-data.sh leaves the home stack's job queue out; should a copy ever carry it, nothing
	# here may run it: a queued Tuesday rebuild would start the moment the rebuild worker
	# does, and a job home was running would make run_rebuild_now refuse.
	psql_ "UPDATE procrastinate_jobs SET status = 'cancelled' WHERE status IN ('todo', 'doing')" >/dev/null
	# synchronous_commit is off on the box, so the last commits could still be lost to a
	# reclaim: a checkpoint makes the whole restore durable before it is marked done, so a
	# restart never skips a restore it lost.
	# Which map the run was sent, and its table's schema: a rename keeps the oid, so the change
	# report can tell this map from an earlier try's of the same run in live_old.
	psql_ "SELECT 'live'::regnamespace::oid || ' ' || max(build_id) FROM valhalla_upstream" \
		>"$state/old-map" 2>/dev/null || rm -f "$state/old-map"
	psql_ "CHECKPOINT" >/dev/null || die "the checkpoint after the restore failed. Rerun this command to restore again"
	mark restore
fi
# The unpacked copy goes once restored; db.tar itself is kept until a newer run succeeds
# (step prune).
rm -rf "${work:?}/in/db"

# --- failure logs ------------------------------------------------------------------------
save_log() {
	saved_log="$work/rebuild-$(date -u +%Y%m%dT%H%M%SZ).log.gz"
	compose logs --no-color rebuild 2>&1 | gzip >"$saved_log" || true
}
# A failed run's logs go to RUN_URL/failed/ before the box powers off, so they can be read
# from home without starting the box (launch.sh prints where, and the rebuild log's tail):
# the rebuild's own log, and the end of this script's (~/cloud-rebuild.log) when there is one.
send_failed_logs() {
	[ "$failed_sent" = 0 ] || return 0
	failed_sent=1
	send_reason
	mark failed
	[ -n "${saved_log:-}" ] || save_log
	if "$AWS" s3 cp "$saved_log" "$url/failed/${saved_log##*/}" --only-show-errors; then
		note "the rebuild's log is at $url/failed/${saved_log##*/}"
	else
		note "WARNING: could not upload the rebuild's log; it stays at $saved_log on the box"
	fi
	if [ -s "$HOME/cloud-rebuild.log" ]; then
		local own
		own="$work/box-rebuild-$(date -u +%Y%m%dT%H%M%SZ).log.gz"
		tail -n 400 "$HOME/cloud-rebuild.log" | gzip >"$own" || true
		"$AWS" s3 cp "$own" "$url/failed/${own##*/}" --only-show-errors ||
			note "WARNING: could not upload the end of ~/cloud-rebuild.log"
	fi
}
# Ended by its own pid (sudo runs it as root), asked again while it starts up; ten seconds at most.
progress_stop() {
	local pid try
	for ((try = 0; try < 50; try++)); do
		pid=$(cat "$progress_dir/pid" 2>/dev/null) || pid=""
		if [[ "$pid" =~ ^[0-9]+$ ]] && [[ "$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null)" == *box_progress* ]]; then
			$SUDO kill -TERM "$pid" 2>/dev/null || true
		elif [ -z "$progress_pid" ] || ! kill -0 "$progress_pid" 2>/dev/null; then
			break
		fi
		sleep 0.2
	done
	progress_pid=""
	$SUDO rm -rf "${progress_dir:?}/tmp" "$progress_dir/pid"
}
# The bucket's progress, PROGRESS.json (which names the rest) first, and this box's record of it.
progress_clear() {
	"$AWS" s3 rm "$url/progress/PROGRESS.json" --only-show-errors >/dev/null 2>&1 || true
	"$AWS" s3 rm "$url/progress/" --recursive --only-show-errors >/dev/null 2>&1 || true
	$SUDO rm -f "$progress_dir/record.json"
}
served_build() { psql_ "SELECT count(DISTINCT build_id) || ' ' || max(build_id) FROM valhalla_upstream"; }
# --- fire --------------------------------------------------------------------------------
step fire
resumed=0
if ! done_already fire; then
	note "starting migrate and the rebuild worker, and firing the rebuild"
	still_ours
	compose up -d rebuild
	# Another box's progress on this run, put here now that migrate has run: the files with their
	# own times, the staging schema with its token. Once that is done, the job that follows is a
	# refire of the run (fired-before). Only progress that is itself no good starts the run fresh.
	if [ "$takeover" = 1 ]; then
		step progress
		census_drop
		progress_rc=0
		progress_py restore --pguser "$pguser" --pgdb "$pgdb" --jobs "$restore_jobs" --dump-dir "$work/in" \
			2>&1 | tee "$progress_dir/restore.log" || progress_rc=$?
		case "$progress_rc" in
			0) touch "$state/fired-before" ;;
			4) note "starting fresh: the progress in the bucket cannot be used ($(tail -n1 "$progress_dir/restore.log"))" ;;
			*)
				# Nobody watches a download of hours of work: the box powers off, not idles.
				unattended=1
				fail_hint="the progress is still in $url/progress/: run the same command again, here or on another box, to pick it up; with --refire --fresh the run starts over without it"
				die "the progress in the bucket could not be picked up ($(tail -n1 "$progress_dir/restore.log")); nothing was fired" ;;
		esac
		step fire
	fi
	# The run's name is the run key every job of this run is queued with. The first job
	# starts fresh; a refired one resumes the checkpoints an earlier job of the run left,
	# where the rebuild measures every input they depend on as unchanged (it starts fresh
	# where not), unless --fresh was asked for.
	fire_args=(--run-key "$run")
	if [ -e "$state/fresh-wanted" ]; then
		fire_args=(--fresh "${fire_args[@]}")
		progress_clear
	elif [ ! -e "$state/fired-before" ]; then
		fire_args=(--fresh "${fire_args[@]}")
	else
		note "run $run goes on: the new job resumes its checkpoints where their inputs are unchanged (--refire --fresh starts over)"
	fi
	# A build commit older than run keys has no --run-key: it fires fresh, as it always did.
	# Only a --help that ran and printed its options says so: one that failed (the
	# container still starting, a slow migrate) is asked again, and a run whose probe
	# never works stops here rather than throwing away its checkpoints by firing fresh.
	fire_help="" probe_tries=${CLOUD_FIRE_PROBE_TRIES:-5}
	for ((try = 1; ; try++)); do
		if fire_help=$(compose exec -T rebuild ./manage.py run_rebuild_now --help </dev/null 2>&1) &&
			grep -q -- '--fresh' <<<"$fire_help"; then
			break
		fi
		[ "$try" -lt "$probe_tries" ] ||
			die "run_rebuild_now --help failed $probe_tries times, so whether this build can resume is unknown; nothing was fired. Last output: $(tail -n 5 <<<"$fire_help")"
		note "run_rebuild_now --help failed (try $try of $probe_tries); asking again in ${CLOUD_FIRE_PROBE_WAIT_S:-20}s"
		sleep "${CLOUD_FIRE_PROBE_WAIT_S:-20}"
	done
	if ! grep -q -- '--run-key' <<<"$fire_help"; then
		note "this build's run_rebuild_now has no --run-key; firing fresh"
		fire_args=(--fresh)
	fi
	# The pre-flight's last test, now that the stack is up: nothing is fired when it fails.
	sf_test "$pipeline_test"
	pf_rc=0
	pipeline_preflight || pf_rc=$?
	case "$pf_rc" in
		0) sf_pass ;;
		1) die "$fail_reason; nothing was fired. Fix the inputs and send them again" ;;
		*) sf_skip "this build has no rebuild_preflight" ;;
	esac
	[[ " ${fire_args[*]} " != *" --fresh "* ]] || census_drop
	out=$(compose exec -T rebuild ./manage.py run_rebuild_now "${fire_args[@]}" </dev/null)
	echo "$out"
	job=$(sed -n 's/.*as job \([0-9][0-9]*\) .*/\1/p' <<<"$out" | head -n1)
	[ -n "$job" ] || die "run_rebuild_now named no job"
	echo "$job" >"$state/job"
	touch "$state/fired-before"
	rm -f "$state/fresh-wanted"
	mark fire
else
	resumed=1
	compose up -d rebuild
fi
unattended=1
job=$(cat "$state/job")

# --- wait --------------------------------------------------------------------------------
# Fails fast, at the next poll, rather than at the deadline: an out-of-memory kill in the
# rebuild container (its cgroup's memory.events), a restart of that container (its worker died),
# or a job that failed its two attempts.
rebuild_oom_kills() {
	compose exec -T rebuild cat /sys/fs/cgroup/memory.events </dev/null 2>/dev/null |
		awk '$1 == "oom_kill" { print $2 }'
}
rebuild_restarts() {
	local id
	id=$(compose ps -q rebuild 2>/dev/null | head -n1)
	[ -n "$id" ] || return 0
	"$DOCKER" inspect -f '{{.RestartCount}} {{.State.OOMKilled}}' "$id" 2>/dev/null || true
}
rebuild_started() { # when the container last started: a restarted Docker leaves RestartCount as it was
	local id
	id=$(compose ps -q rebuild 2>/dev/null | head -n1)
	[ -z "$id" ] || "$DOCKER" inspect -f '{{.State.StartedAt}}' "$id" 2>/dev/null || true
}
# --- places beside the build --------------------------------------------------------------
# refresh_places.py reads only the clipped extract, so it runs beside the build (box-places.sh)
# instead of after it, where it took 43 minutes (2026-12-23). Nothing here can end the run: step
# after takes the files only when they came from the extract the map was built from, and makes
# them itself otherwise.
box_places=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box-places.sh
places_dir="$work/places" places_pid="" places_for=""
extract_id() { stat -c '%i %s %y' "$data_root/extracts/source.osm.pbf" 2>/dev/null; }
places_made() { [ "$(cat "$places_dir/made" 2>/dev/null)" = "$1" ]; }
places_start() { # SERVICE EXTRACT_ID
	setsid bash "$box_places" "$build_dir" "$commit" "$data_root" "$places_dir" "$1" \
		</dev/null >>"$places_dir.log" 2>&1 9>&- &
	places_pid=$! places_for=$2
}
places_stop() {
	[ -n "$places_pid" ] || return 0
	# Its whole session (docker's client and git), then the container the client leaves.
	if kill -0 "$places_pid" 2>/dev/null; then
		pkill -KILL -s "$places_pid" 2>/dev/null || true
		kill -KILL "$places_pid" 2>/dev/null || true
		timeout -k 5 30 "$DOCKER" rm -f rm-box-places >/dev/null 2>&1 || true
	fi
	wait "$places_pid" 2>/dev/null || true
	places_pid=""
}
# Whether an attempt of this job has finished its fetch (pipeline.stage_timing): until then the
# extract there may be an earlier one.
extract_fetched() {
	$SUDO cat "$data_root/rebuild/reports/stage-timings.json" 2>/dev/null |
		python3 -I -c 'import json, sys
sys.exit(not any(str(run.get("job_id")) == sys.argv[1] and stage["stage"] == "fetch_extract"
                 and stage["outcome"] == "completed"
                 for run in json.load(sys.stdin)["runs"] for stage in run["stages"]))' "$job" 2>/dev/null
}
# At each poll while the job runs: started once the extract is there, and again when a retry
# replaced it. One that failed is not tried again before step after. A copy of this script that
# carries on after a reclaim keeps finished files, and starts again where there are none.
places_tick() {
	local id
	id=$(extract_id) || return 0
	if [ -n "$places_pid" ]; then
		[ "$places_for" != "$id" ] || return 0
		note "a retry replaced the extract; making the places files again from the new one"
		places_stop
	fi
	! places_made "$id" && extract_fetched || return 0
	places_start places "$id"
	note "making the places files beside the build; the log is $places_dir.log"
}
# --- progress copied off the box ------------------------------------------------------------
# At each poll of the wait, unless the last copy is still going: whatever save point or finished
# graph is new goes to RUN_URL/progress/ (box_progress.py), so another box can carry the run on
# if AWS does not give this one back. Beside the build, never in its way: a failure is one
# WARNING, and the next try is CLOUD_PROGRESS_S (60) seconds later.
progress_tick() {
	local rc=0 now
	if [ -n "$progress_pid" ]; then
		! kill -0 "$progress_pid" 2>/dev/null || return 0
		wait "$progress_pid" || rc=$?
		progress_pid=""
		case "$rc" in
			0) progress_warned=0 ;;
			10)
				progress_warned=0
				note "progress kept in the bucket: $(tail -n1 "$progress_dir/push.log")" ;;
			3)
				read_owner || true
				[ -z "$owner_box" ] || [ "$owner_box" = "$box_id" ] || stand_down ;;
			*)
				[ "$progress_warned" = 1 ] ||
					note "WARNING: progress not copied to the bucket, trying again: $(tail -n1 "$progress_dir/push.log")"
				progress_warned=1 ;;
		esac
	fi
	now=$(date +%s)
	[ $((now - progress_last)) -ge "${CLOUD_PROGRESS_S:-60}" ] || return 0
	progress_last=$now
	# A shell of this user's around it: kill -0 may not ask after a process of root's.
	(
		rc=0
		progress_py push --pguser "$pguser" --pgdb "$pgdb" --elevation-tar "$work/in/elevation.tar" \
			--dump-every-s "${CLOUD_PROGRESS_DUMP_S:-1800}" || rc=$?
		exit "$rc"
	) </dev/null >>"$progress_dir/push.log" 2>&1 9>&- &
	progress_pid=$!
}
mem_hint="refire with more memory: the same command with --refire --rebuild-memory <more than $rebuild_memory> (the box has $box_mib MiB)"
wait_fail() {
	fail_reason=$1 fail_hint=$2
	places_stop
	note "rebuild job $job: $1; its log is saved under $work"
	save_log
	send_failed_logs
	finish 1
}
# A job that failed after its swap (a later stage, the drift report say) left a whole build: the
# swap journal says this job's swap finished (pipeline.promotion; "swapping" is one still open or
# half undone), the settings rows name one build, and its eight graphs are there. Prints it.
swapped_build() {
	local builds variant
	$SUDO cat "$data_root/tiles/swap-journal.json" 2>/dev/null |
		python3 -c 'import json, sys; j = json.load(sys.stdin); sys.exit(j.get("state") != "swapped" or str(j.get("job_id")) != sys.argv[1])' "$job" 2>/dev/null ||
		return 1
	builds=$(served_build 2>/dev/null) || return 1
	[ "${builds%% *}" = 1 ] || return 1
	for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
		$SUDO test -f "$data_root/tiles/$variant/${builds#* }/tiles.tar" || return 1
	done
	echo "${builds#* }"
}
if ! done_already wait; then
	step wait "job $job"
	progress_stop # one that a killed copy of this script left
	mkdir -p "$progress_dir"
	note "waiting for rebuild job $job (hours; this checks every ${POLL_S}s)"
	# On a resume the first `doing` is tried at once, and once more after ten minutes, in case
	# the dead worker's last heartbeat was still fresh. Never on a first start: a worker whose
	# heartbeat stopped can still be building (2026-12-25), and one that dies restarts its
	# container, which ends the run below. Docker itself restarting is tried like a resume.
	unwedges_left=0 last_unwedge=0
	[ "$resumed" != 1 ] || unwedges_left=2
	deadline=$(($(date +%s) + ${CLOUD_DEADLINE_S:-$((deadline_hours * 3600))}))
	last_report=0 retry_noted=0 attempts=""
	oom_base=$(rebuild_oom_kills) restart_base=$(rebuild_restarts)
	restart_base=${restart_base%% *} started_base=$(rebuild_started)
	while :; do
		# A database still starting after a reboot is not an answer; ask again.
		status=$(psql_ "SELECT status FROM procrastinate_jobs WHERE id = $job" 2>/dev/null) ||
			status=unreachable
		case "$status" in
			unreachable) ;;
			succeeded) break ;;
			todo)
				# A failed attempt the queue retries: the second is the last
				# (REBUILD_MAX_ATTEMPTS=2; a build older than it retries five times).
				attempts=$(psql_ "SELECT attempts FROM procrastinate_jobs WHERE id = $job" 2>/dev/null || true)
				if [[ "$attempts" =~ ^[0-9]+$ ]] && [ "$attempts" -ge 1 ]; then
					[ "$attempts" -lt 2 ] ||
						wait_fail "failed $attempts times (its retries are spent)" \
							"read the rebuild log in failed/; fix the cause, then the same command with --refire"
					if [ "$retry_noted" = 0 ]; then
						note "WARNING: rebuild job $job failed once; the queue runs it again (the last attempt)"
						retry_noted=1
					fi
				fi ;;
			doing)
				# Back from a spot reclaim: the worker that held the job died with the box,
				# so the row says `doing` with nothing behind it. unwedge_job puts it back
				# to `todo` and the rebuild resumes from its checkpoints; it refuses, and
				# changes nothing, when the worker is alive.
				if [ "$unwedges_left" -gt 0 ] && [ $(($(date +%s) - last_unwedge)) -ge "${CLOUD_UNWEDGE_S:-600}" ]; then
					[ "$last_unwedge" != 0 ] || sleep "$POLL_S"
					last_unwedge=$(date +%s) unwedges_left=$((unwedges_left - 1))
					if compose exec -T rebuild ./manage.py unwedge_job "$job" </dev/null >/dev/null 2>&1; then
						unwedges_left=0
						note "job $job had lost its worker; it is queued again and resumes from its checkpoints"
					fi
				fi ;;
			failed)
				if swapped=$(swapped_build); then
					note "WARNING: rebuild job $job failed after its swap; build $swapped is whole, so it is exported (the rebuild log says what failed)"
					# For out/MANIFEST.txt, so home is told (import-result.sh).
					compose logs --no-color rebuild 2>/dev/null | grep -o 'RebuildAbandoned: .*' |
						tail -n1 | cut -c1-300 >"$state/failed-after-swap" || true
					break
				fi
				wait_fail "ended failed" "read the rebuild log in failed/; fix the cause, then the same command with --refire" ;;
			*)
				wait_fail "ended $status" "read the rebuild log in failed/; fix the cause, then the same command with --refire" ;;
		esac
		oom=$(rebuild_oom_kills)
		if [[ "$oom" =~ ^[0-9]+$ ]] && [ "$oom" -gt "${oom_base:-0}" ]; then
			wait_fail "ran out of memory: the kernel killed a process in the rebuild container (cap $rebuild_memory)" "$mem_hint"
		fi
		restarts=$(rebuild_restarts)
		if [[ "${restarts%% *}" =~ ^[0-9]+$ ]] && [[ "$restart_base" =~ ^[0-9]+$ ]] && [ "${restarts%% *}" -gt "$restart_base" ]; then
			if [ "${restarts#* }" = true ]; then
				wait_fail "ran out of memory: the rebuild container was OOM-killed (cap $rebuild_memory) and restarted" "$mem_hint"
			fi
			wait_fail "the rebuild container restarted (its worker died)" "$mem_hint"
		fi
		started=$(rebuild_started)
		if [ -n "$started" ] && [ "$started" != "$started_base" ]; then
			started_base=$started unwedges_left=2 last_unwedge=0
		fi
		now=$(date +%s)
		if [ "$now" -ge "$deadline" ]; then
			wait_fail "still $status after $deadline_hours hours; giving up" \
				"read the rebuild log in failed/; the same command with --refire --deadline-hours <more> resumes it"
		fi
		if [ $((now - last_report)) -ge 600 ]; then
			note "job $job is $status: $(compose logs --no-color --tail=1 rebuild 2>/dev/null | tail -n1)"
			step wait "job $job $status${attempts:+, $attempts failed attempt(s)}"
			last_report=$now
		fi
		if [ "$status" = doing ]; then places_tick || true; fi
		progress_tick || true
		sleep "$POLL_S"
	done
	progress_stop
	save_log
	mark wait
fi

step after
# --- after -------------------------------------------------------------------------------
# The files home used to build after the swap, built here from the new table while it is still
# `live` and from the extract the map was built from. Each is a warning when it fails: the
# graphs never wait on them. Collected in $work/after; the export tars them as after-build.tar.
after="$work/after"
after_warn() { note "WARNING: no $1 from this run: $2"; }
after_climbs_intervals() {
	local what
	for what in climbs intervals; do
		$SUDO rm -f "$data_root/rebuild/$what.json"
		if ! compose exec -T rebuild ./manage.py "build_$what" --schema live </dev/null; then
			after_warn "$what.json" "build_$what failed (its message is above)"
		elif ! $SUDO cat "$data_root/rebuild/$what.json" >"$after/$what.json"; then
			rm -f "$after/$what.json"
			after_warn "$what.json" "build_$what wrote no $data_root/rebuild/$what.json"
		fi
	done
}
# The rated stretches a rider can read about with no note of ours, with the facts a note would
# rest on (manage.py noteless_ratings; the owner, 2026-12-21: the Why line "needs to be more").
# Reads only the table and the extract: no downloads, so it is on in every run. Sent home in
# out/ beside the graphs, not in after-build.tar, for whatever writes the notes.
noteless="$work/noteless"
noteless_files=(noteless-ratings.jsonl.gz noteless-ratings-summary.json unshown-notes.jsonl.gz)
after_noteless() {
	local f pbf=()
	rm -rf "$noteless" && mkdir -p "$noteless"
	$SUDO rm -rf "$data_root/rebuild/noteless"
	[ ! -f "$data_root/extracts/source.osm.pbf" ] || pbf=(--pbf /data/extracts/source.osm.pbf)
	if ! compose exec -T rebuild ./manage.py noteless_ratings --schema live \
		--out /data/rebuild/noteless ${pbf[@]+"${pbf[@]}"} </dev/null; then
		after_warn "noteless ratings list" "noteless_ratings failed (its message is above)"
		return 0
	fi
	for f in "${noteless_files[@]}"; do
		if ! $SUDO cat "$data_root/rebuild/noteless/$f" >"$noteless/$f"; then
			rm -rf "$noteless" && mkdir -p "$noteless"
			after_warn "noteless ratings list" "noteless_ratings wrote no $data_root/rebuild/noteless/$f"
			return 0
		fi
	done
	$SUDO rm -rf "$data_root/rebuild/noteless"
}
# The streets, and a share of the junctions, our AI raters have rated on this map, with their levels: what the rating model learns
# from after each build (the owner, 2026-12-28; docs/stress/rating-model.md). Sent in out/.
rated="$work/rated"
after_rated() {
	rm -rf "$rated" && mkdir -p "$rated"
	note "writing the streets and junctions our raters have rated, for the rating model"
	$SUDO rm -rf "$data_root/rebuild/rated"
	if ! compose exec -T rebuild ./manage.py rating_export --rated --schema live --areas "$areas" \
		--pbf /data/extracts/source.osm.pbf --out /data/rebuild/rated </dev/null ||
		! $SUDO cat "$data_root/rebuild/rated/rated-roads.jsonl.gz" >"$rated/rated-roads.jsonl.gz"; then
		rm -rf "$rated" && mkdir -p "$rated"
		after_warn "rated streets" "rating_export --rated failed (its message is above); the rating model can't be improved from this map"
	fi
	if ! compose exec -T rebuild ./manage.py junction_export --rated --area "$areas" \
		--pbf /data/extracts/source.osm.pbf --out /data/rebuild/rated </dev/null ||
		! $SUDO cat "$data_root/rebuild/rated/rated-junctions.jsonl.gz" >"$rated/rated-junctions.jsonl.gz"; then
		rm -f "$rated/rated-junctions.jsonl.gz"
		after_warn "rated junctions" "junction_export --rated failed (its message is above); the junction model can't be improved from this map"
	fi
	$SUDO rm -rf "$data_root/rebuild/rated"
}
# What there is to rate in the new areas (--rate-areas), made here so that no other machine has to
# hold the map for it. Sent in out/, like the noteless list.
to_rate="$work/to-rate"
after_to_rate() {
	local f
	rm -rf "$to_rate" && mkdir -p "$to_rate"
	[ -n "$rate_areas" ] || return 0
	note "writing the roads and junctions to rate in $rate_areas"
	$SUDO rm -rf "$data_root/rebuild/to-rate"
	compose exec -T rebuild ./manage.py rating_export --schema live --areas "$rate_areas" \
		--pbf /data/extracts/source.osm.pbf --out /data/rebuild/to-rate </dev/null ||
		after_warn "roads to rate" "rating_export failed (its message is above). Until another run uses this box it can be run there by hand, with --schema staging"
	compose exec -T rebuild ./manage.py junction_export --unrated --area "$rate_areas" \
		--pbf /data/extracts/source.osm.pbf --out /data/rebuild/to-rate/junctions </dev/null ||
		{ $SUDO rm -rf "$data_root/rebuild/to-rate/junctions"; after_warn "junctions to rate" "junction_export failed (its message is above)"; }
	for f in ways-to-rate.jsonl.gz other-roads.jsonl.gz groups-to-rate.jsonl.gz to-rate-summary.json \
		junctions/items.jsonl.gz junctions/junction-nodes.tsv; do
		$SUDO test -s "$data_root/rebuild/to-rate/$f" || continue
		case "$f" in
			junctions/items*) $SUDO cat "$data_root/rebuild/to-rate/$f" >"$to_rate/junctions-to-rate.jsonl.gz" ;;
			junctions/*) $SUDO cat "$data_root/rebuild/to-rate/$f" >"$to_rate/junction-nodes.tsv" ;;
			*) $SUDO cat "$data_root/rebuild/to-rate/$f" >"$to_rate/$f" ;;
		esac
	done
	$SUDO rm -rf "$data_root/rebuild/to-rate"
}
# The places files made beside the build (places_tick), taken when they came from the extract
# there now. Else they are made here, with the build's own memory cap; not after a run stopped at
# its time limit. Both waits share one deadline, CLOUD_PLACES_LIMIT_S from here (our default, 120
# minutes; seven areas were still going at 60 on 2026-12-24), whatever box-places.sh's own timer does: then the map goes on without them.
places_wait() { # DEADLINE, in $SECONDS; 124 when it stopped them there
	while kill -0 "$places_pid" 2>/dev/null; do
		if [ "$SECONDS" -ge "$1" ]; then
			places_stop
			return 124
		fi
		sleep 1
	done
	wait "$places_pid"
}
after_places() {
	local id rc=0 why limit=${CLOUD_PLACES_LIMIT_S:-7200}
	local until=$((SECONDS + limit))
	if ! id=$(extract_id); then
		places_stop
		after_warn places "no extract under $data_root/extracts"
		return 0
	fi
	if [ -n "$places_pid" ] && [ "$places_for" = "$id" ]; then
		! kill -0 "$places_pid" 2>/dev/null || note "waiting for the places files started beside the build, $limit s at most"
		places_wait "$until" || rc=$?
	else
		places_stop
	fi
	if ! places_made "$id" && [ "$rc" != 124 ]; then
		rc=0
		places_start rebuild "$id"
		places_wait "$until" || rc=$?
	fi
	places_pid=""
	rm -rf "$after/places"
	if places_made "$id" && cp -R "$places_dir/." "$after/"; then
		rm -f "$after/made"
		note "places refreshed: $(find "$after/places" -type f 2>/dev/null | grep -c . || true) files changed; the report is places-report.txt"
		! grep -q CHECK "$after/places-report.txt" ||
			note "WARNING: the places report has CHECK lines (a file shrank); read it before committing"
	else
		rm -rf "$after/places" "$after/made"
		why="refresh_places.py failed"
		[ "$rc" != 124 ] || why="stopped at the $limit s limit, and the map goes on without them"
		{
			echo "NO PLACES FILES FROM THIS RUN: $why"
			cat "$places_dir/places-report.txt" 2>/dev/null || true
		} >"$after/places-report.txt"
		after_warn places "$why; its output is places-report.txt in after-build.tar, and $places_dir.log"
	fi
}
# --- report ------------------------------------------------------------------------------
# The change report beside after and beta (box-report.sh). Started again if a reclaim stopped it;
# finished before the export, which renames the new table. Waited for at most CLOUD_REPORT_WAIT_S
# (our default, 30 minutes), then stopped: it has CLOUD_REPORT_GRACE_S to make its page from what
# it has. In a session of its own, so that whatever it started can be killed with it.
box_report=${CLOUD_BOX_REPORT:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box-report.sh}
report_dir="$work/report" report_pid=""
report_start() {
	local old_map new_build oid bucket=${url#s3://} is_home=0 made_for=""
	new_build=$(psql_ "SELECT max(build_id) FROM valhalla_upstream") || return 1
	old_map=$(cat "$state/old-map" 2>/dev/null || true)
	oid=$(psql_ "SELECT to_regnamespace('live_old')::oid") || return 1
	[ -z "$old_map" ] || [ "${old_map%% *}" != "$oid" ] || is_home=1
	mkdir -p "$report_dir"
	# A copy an earlier run of this command started may still be at work: its folder, with its
	# lock, is never removed under it.
	if ! flock -n "$report_dir/.lock" true; then
		read -r report_pid made_for <"$report_dir/.lock" || true
		if [ "$made_for" = "$new_build" ]; then
			note "the change report an earlier copy of this command started is still being made; keeping it"
			return 0
		fi
		note "stopping an earlier change report, of ${made_for:-an unknown build}"
		report_stop
	fi
	rm -f "$report_dir"/change-report.html*
	setsid bash "$box_report" "$build_dir" "$data_root" "$report_dir" \
		"${CLOUD_REPORT_S3:-s3://${bucket%%/*}/rebuild-checkpoints/cache/test-routes}" \
		"$new_build" "${old_map#* }" "$is_home" </dev/null >"$report_dir/report.log" 2>&1 9>&- &
	report_pid=$!
	note "making the change report in the background; its log is $report_dir/report.log"
}
# Until the report has ended, or this many seconds have gone.
report_wait() {
	local until=$((SECONDS + $1))
	while kill -0 "$report_pid" 2>/dev/null && [ "$SECONDS" -lt "$until" ]; do sleep 0.2; done
}
# It ends itself on the TERM; whatever is left of its session then goes, and its commands in the
# container and its routers are cleared again, as a killed copy could not.
report_stop() {
	[ -n "$report_pid" ] || return 0
	kill -TERM "$report_pid" 2>/dev/null || true
	report_wait "${CLOUD_REPORT_GRACE_S:-60}"
	pkill -KILL -s "$report_pid" 2>/dev/null || true
	kill -KILL "$report_pid" 2>/dev/null || true
	wait "$report_pid" 2>/dev/null || true
	timeout -k 5 90 bash "$box_report" --clean "$build_dir" </dev/null 9>&- ||
		note "WARNING: could not clear what the change report left running"
	report_pid=""
}
report_finish() {
	local wait_s=${CLOUD_REPORT_WAIT_S:-1800}
	if [ -n "$report_pid" ] && kill -0 "$report_pid" 2>/dev/null; then
		note "waiting for the change report, $wait_s s at most"
		report_wait "$wait_s"
	fi
	report_stop
	if [ -s "$report_dir/change-report.html" ]; then
		note "the change report is made"
		grep WARNING "$report_dir/report.log" 2>/dev/null || true
	else
		note "WARNING: no change report from this run; the end of its log, $report_dir/report.log:"
		tail -n 20 "$report_dir/report.log" 2>/dev/null || true
	fi
}
if ! done_already report && ! done_already export; then
	report_start || note "WARNING: the change report was not started"
fi

if ! done_already after; then
	if done_already export; then
		after_warn "after-build files" "the export already renamed the table they are built from"
	else
		note "building the after-build files (climbs, intervals, the noteless ratings list, places)"
		rm -rf "$after" && mkdir -p "$after"
		after_climbs_intervals || after_warn "climbs or intervals" "the step stopped"
		after_noteless || after_warn "noteless ratings list" "the step stopped"
		after_rated || after_warn "rated streets" "the step stopped"
		after_to_rate || after_warn "roads and junctions to rate" "the step stopped"
		after_places || after_warn places "the step stopped"
	fi
	# A reclaim stops Docker first, so the warnings above may be its doing: the step is done again.
	! going_down || exit 1
	mark after
fi

step beta
# --- beta --------------------------------------------------------------------------------
# Before the export: ship-data.sh dumps the `live` schema, which the export renames. Any
# failure is a warning and the run goes on: home's result does not wait on the beta's.
beta_warn() { note "WARNING: no bundle for the beta from this run: $*"; }
if [ "$beta_bundle" = 1 ] && ! done_already beta; then
	if done_already export; then
		beta_warn "the export already renamed the new table it is made from"
	else
		# Tiles, elevation and the database, and the base map when its job is done. The topo lines
		# and Photon go by out/ (import-result.sh installs them); the beta refreshes its own timetable.
		bundle_without=(--without contours --without photon --without transit --without frontend)
		if [[ " ${on[*]-} " == *" basemap "* ]]; then
			[ "$(job_state basemap)" != failed ] || job_start basemap # one more try, 3 starts at most
			jobs_deadline=$(($(date +%s) + ${CLOUD_BASEMAP_WAIT_S:-1800}))
			while [ "$(job_state basemap)" = running ] && [ "$(date +%s)" -lt "$jobs_deadline" ]; do sleep "$POLL_S"; done
		fi
		if [[ " ${on[*]-} " != *" basemap "* ]] || [ "$(job_state basemap)" != "done" ]; then
			bundle_without+=(--without basemap)
			[[ " ${wanted[*]-} " != *" basemap "* ]] ||
				note "WARNING: the base map (--basemap) is not ready, so the bundle goes without it; the end of its log: $(tail -n1 "$extras_dir/basemap.log" 2>/dev/null)"
		fi
		note "staging the beta's data bundle (tiles, elevation and database) with scripts/beta/ship-data.sh"
		rm -rf "${work:?}/beta"
		built=$(psql_ "SELECT max(build_id) FROM valhalla_upstream")
		ship_bundle() {
			"${CLOUD_SHIP_DATA:-$build_dir/scripts/beta/ship-data.sh}" --live-dir "$build_dir" --stage "$work/beta" \
				--no-transfer "${bundle_without[@]}" "$@"
		}
		packed=0
		if [ "$pack_graphs" = 1 ]; then
			# Never at the cost of home's result: the store leaves the room the export needs, all
			# that an extra still at work may yet write, and 10 GB more for the database dumps (our
			# default).
			extras_gb=0
			for x in ${on[@]+"${on[@]}"}; do
				[ "$(job_state "$x")" != running ] || extras_gb=$((extras_gb + $(extra_gb "$x")))
			done
			export_gb=$(tiles_py export-need "$data_root/tiles" "$built" "$data_root/extracts/source.osm.pbf") &&
				ship_bundle --pack-graphs --pack-keep-free $((export_gb + extras_gb + 10)) && packed=1 ||
				note "WARNING: the bundle with packed graphs was not made (above); making it with the tiles.tar files, which needs more room on the beta"
		fi
		if [ "$packed" = 0 ] && ! ship_bundle; then
			beta_warn "ship-data.sh failed (its message is above)"
		elif ! [ -s "$work/beta/MANIFEST.txt" ] || ! [ -s "$work/beta/SHA256SUMS" ]; then
			beta_warn "ship-data.sh staged no bundle in $work/beta"
		elif [ "$(sed -n 's/^\(packed_\)\{0,1\}tiles=//p' "$work/beta/MANIFEST.txt" | tr ' ' '\n' | grep -c "=$built\$")" != 8 ]; then
			beta_warn "its graphs are not all build $built: $(sed -n 's/^\(packed_\)\{0,1\}tiles=//p' "$work/beta/MANIFEST.txt")"
		else
			mark beta
		fi
	fi
fi

step export
# --- export ------------------------------------------------------------------------------
# The extras' jobs first, for 6 hours at most (CLOUD_EXTRAS_WAIT_S), so the map is uploaded well
# before the launcher's timeout: launch.sh stops the box once out/SHA256SUMS is there (with
# --beta or --notes, once the bundle or notes/notes.done is too), so everything else goes into out/ before it. A failed
# or late one is a warning. The wait was 3 hours, too short for the topo lines (measured:
# docs/OPERATIONS.md, "Topo lines and place search on the box").
if ! done_already export && [ "${#on[@]}" -gt 0 ]; then
	jobs_deadline=$(($(date +%s) + ${CLOUD_EXTRAS_WAIT_S:-21600}))
	last_report=0
	for x in "${on[@]}"; do
		while [ "$(job_state "$x")" = running ] && [ "$(date +%s)" -lt "$jobs_deadline" ]; do
			if [ $(($(date +%s) - last_report)) -ge 600 ]; then
				note "waiting for $(extra_label "$x"): $(tail -n1 "$extras_dir/$x.log" 2>/dev/null)"
				last_report=$(date +%s)
			fi
			sleep "$POLL_S"
		done
		case "$(job_state "$x")" in
			done) note "$(extra_label "$x") is built" ;;
			running) note "WARNING: $(extra_label "$x") is still running after the export's wait; this run goes without it" ;;
			*) note "WARNING: no $(extra_label "$x") from this run; the end of its log, $extras_dir/$x.log:"
				tail -n 20 "$extras_dir/$x.log" 2>/dev/null || true ;;
		esac
	done
fi
if ! done_already report && ! done_already export; then
	report_finish || note "WARNING: the change report's step stopped"
	! going_down || exit 1 # as before "mark after"
	mark report
fi

if ! done_already export; then
	builds=$(served_build)
	[ "${builds%% *}" = 1 ] || die "the settings rows name more than one build ($builds); the swap did not finish"
	build=${builds#* }
	[[ "$build" =~ ^[0-9]{8}T[0-9]{6}Z(-[0-9]+)?$ ]] || die "the settings rows name no build id: '$build'"
	note "exporting build $build"
	rm -rf "${work:?}/out" && mkdir -p "$work/out"
	# Room for the copies below (pipeline.tiles export-room): a short disk stops here, not mid-tar.
	room_out=$(tiles_py export-room "$data_root/tiles" "$build" "$work/out" "$data_root/extracts/source.osm.pbf" 2>&1) ||
		die "$(tail -n1 <<<"$room_out")"
	# The box's copy is disposable: its new table is renamed to the name the home swap
	# promotes from. Skipped when a stopped export already renamed it.
	if [ "$(psql_ "SELECT to_regnamespace('live') IS NOT NULL")" = t ]; then
		[ "$(psql_ "SELECT to_regnamespace('staging') IS NULL")" = t ] ||
			die "both live and staging exist; the swap did not finish"
		psql_ "ALTER SCHEMA live RENAME TO staging" >/dev/null
	fi
	compose exec -T postgis pg_dump -U "$pguser" -d "$pgdb" -Fc -n staging </dev/null >"$work/out/staging.dump"
	for variant in standard no-trail ebike weekend offroad mtb paved paved-weekend; do
		[ -f "$data_root/tiles/$variant/$build/tiles.tar" ] || die "$variant has no build $build"
		# Without the loose tiles tiles.tar was packed from: nothing reads them after the build.
		$SUDO tar -C "$data_root/tiles" --numeric-owner --exclude="$variant/$build/tiles" \
			-cf "$work/out/tiles-$variant.tar" "$variant/$build"
	done
	if [ -d "$data_root/rebuild/reports" ]; then
		$SUDO tar -C "$data_root/rebuild" --numeric-owner -cf "$work/out/reports.tar" reports
	fi
	# The clipped OSM extract the build read (and its record), so home's after-build steps
	# (refresh_places, build_intervals, beaches) read the same data as the map. Skipped with a
	# note when the rebuild left none.
	if [ -f "$data_root/extracts/source.osm.pbf" ]; then
		extract_files=(source.osm.pbf)
		if [ -f "$data_root/extracts/source.made-from.json" ]; then extract_files+=(source.made-from.json); fi
		$SUDO tar -C "$data_root/extracts" --numeric-owner -cf "$work/out/extract.tar" "${extract_files[@]}"
	else
		note "no clipped extract under $data_root/extracts to send home"
	fi
	# The elevation tiles the rebuild fetched for a new area: only those in/elevation.tar
	# lacks, so the import only adds tiles. A failure is a warning.
	extras=()
	if [ -f "$work/in/elevation.tar" ] &&
		tar -tf "$work/in/elevation.tar" | LC_ALL=C sort >"$work/elevation-sent.txt" &&
		$SUDO find "$data_root/elevation" -type f -printf 'elevation/%P\n' | LC_ALL=C sort >"$work/elevation-now.txt"; then
		new_tiles=$(LC_ALL=C comm -23 "$work/elevation-now.txt" "$work/elevation-sent.txt")
		if [ -z "$new_tiles" ]; then
			note "no new elevation tiles to send home"
		elif $SUDO tar -C "$data_root" --numeric-owner -cf "$work/out/elevation-new.tar" -T - <<<"$new_tiles"; then
			note "sending home $(grep -c . <<<"$new_tiles") new elevation tiles"
			extras+=(elevation-new.tar)
		else
			rm -f "$work/out/elevation-new.tar"
			note "WARNING: could not tar the new elevation tiles"
		fi
	else
		note "WARNING: could not list the new elevation tiles"
	fi
	# The noteless ratings list and what there is to rate (step after), linked into out/ as the
	# extras' files are.
	for f in "${noteless_files[@]/#/$noteless/}" "$rated"/* "$to_rate"/*; do
		[ -s "$f" ] || continue
		if ln -f "$f" "$work/out/${f##*/}"; then
			extras+=("${f##*/}")
		else
			note "WARNING: could not put ${f##*/} in $work/out"
		fi
	done
	# The approval code (auto-release.sh ship-held --go): the first 12 characters of the sha256
	# import-result.sh takes of the beta's bundle. Added here and not when the page is made, which
	# runs beside the beta step: from here on the bundle can only be uploaded as it is (--refire
	# starts both again). $report_dir's page is left as it was, for an export that is run again.
	code=""
	if done_already beta; then
		code=$(cat "$work/beta/MANIFEST.txt" "$work/beta/SHA256SUMS" | sha256sum | cut -c1-12) || code=""
	fi
	if [ -n "$code" ]; then
		if [ -s "$report_dir/change-report.html" ]; then
			sed "/^<!--code /{s/APPROVAL-CODE/$code/g;s/^<!--code \(.*\) code-->\$/\1/}" "$report_dir/change-report.html"
		else
			echo '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
			echo "<title>Map change report</title><h1>No change report</h1><p><b>The change report failed: nothing in this map was checked.</b></p>"
			echo "<p>Approval code: <b>$code</b></p><p>To ship it anyway, add <code>--go $code --accept-later-overrides</code> to the ship-held line.</p></html>"
		fi >"$work/out/change-report.html" || true
		grep -q "$code" "$work/out/change-report.html" ||
			note "WARNING: this build's change report has no place for the approval code, which is $code"
		extras+=(change-report.html)
	elif [ -s "$report_dir/change-report.html" ]; then
		if ln -f "$report_dir/change-report.html" "$work/out/change-report.html"; then
			extras+=(change-report.html)
		else
			note "WARNING: could not put change-report.html in $work/out"
		fi
	fi
	# The extras' files, linked (not copied) into out/.
	if [ "$census_on" = 1 ]; then
		mkdir -p "$census_out"
		if ! $SUDO test -s "$census_made"; then
			census_warn "the rebuild wrote no $census_made (its log's 'census setting' lines say why)"
		elif $SUDO cat "$census_made" >"$census_out/setting.json" &&
			ln -f "$census_out/setting.json" "$work/out/setting.json"; then
			extras+=(setting.json)
		else
			note "WARNING: could not put setting.json in $work/out"
		fi
	fi
	photon_lines=()
	for x in ${on[@]+"${on[@]}"}; do
		[ "$(job_state "$x")" = "done" ] || continue
		case "$x" in
			contours) file=contours.pmtiles ;;
			photon) file=photon.tar ;;
			*) continue ;; # the base map goes in the beta's bundle, not in out/
		esac
		if ln -f "$extras_dir/$x/$file" "$work/out/$file"; then
			extras+=("$file")
		else
			note "WARNING: $(extra_label "$x") finished but left no $extras_dir/$x/$file"
			continue
		fi
		# What home checks before installing the index: the image and the boxes it was built with.
		if [ "$x" = photon ]; then
			photon_lines=("photon_image=$(sed -n 's/^image=//p' "$extras_dir/photon/photon.txt")"
				"photon_boxes=$(sed -n 's/^box=//p' "$extras_dir/photon/photon.txt" | tr '\n' ' ' | sed 's/ $//')")
		fi
	done
	if [ -n "$(ls -A "$after" 2>/dev/null)" ]; then
		if tar -C "$after" -cf "$work/out/after-build.tar" .; then
			extras+=(after-build.tar)
		else
			rm -f "$work/out/after-build.tar"
			note "WARNING: could not tar $after"
		fi
	fi
	$SUDO chown "$(id -u):$(id -g)" "$work/out"/*.tar 2>/dev/null || true
	{
		echo "run=$run"
		echo "commit=$commit"
		echo "build=$build"
		echo "backup=$backup"
		echo "read_at=$read_at"
		echo "finished=$(date -u +%Y%m%dT%H%M%SZ)"
		echo "extras=${extras[*]}"
		if [ -e "$state/failed-after-swap" ]; then
			echo "job_status=failed-after-swap"
			echo "job_reason=$(cat "$state/failed-after-swap")"
		fi
		[ "${#photon_lines[@]}" = 0 ] || printf '%s\n' "${photon_lines[@]}"
	} >"$work/out/MANIFEST.txt"
	(cd "$work/out" && find . -maxdepth 1 -type f -printf '%P\n' | sort |
		xargs sha256sum -- >"$work/SHA256SUMS.out" && mv "$work/SHA256SUMS.out" SHA256SUMS)
	mark export
fi

# --- upload ------------------------------------------------------------------------------
step upload
# Each copy tried three times. A build that still does not go up is finished and kept on the box,
# its @reboot line too: starting the box again carries the upload on. Never --refire, which
# throws the finished build away and builds it again.
upload_fail() {
	keep_boot_line=1
	fail_hint="the build is finished and kept on the box: start the box (it carries the upload on by itself) and follow it with launch.sh --attach $url; never --refire, which builds it again"
	die "could not upload $1 after 3 tries"
}
if ! done_already upload; then
	still_ours
	note "uploading to $url/out/ ($(du -sh "$work/out" | cut -f1))"
	"$AWS" s3 rm "$url/out/SHA256SUMS" >/dev/null 2>&1 || true
	# An earlier bundle's manifest goes before the result is up: launch.sh takes one for this run's.
	[ "$beta_bundle" = 0 ] || "$AWS" s3 rm "$url/beta/MANIFEST.txt" >/dev/null 2>&1 || true
	[ ! -e "$state/keep-wanted" ] || "$AWS" s3 rm "$url/kept.done" >/dev/null 2>&1 || true
	retry3 "$AWS" s3 cp "$work/out/" "$url/out/" --recursive --exclude SHA256SUMS --only-show-errors ||
		upload_fail "the build to $url/out/"
	retry3 "$AWS" s3 cp "$work/out/SHA256SUMS" "$url/out/SHA256SUMS" --only-show-errors ||
		upload_fail "$url/out/SHA256SUMS"
	mark map-sent
	if done_already beta; then
		# The stage holds links to the graphs; `aws s3 cp` follows them. Its manifest and
		# checksums go last, so a bundle that stopped part way is one receive-data.sh refuses.
		still_ours
		note "uploading the beta's bundle to $url/beta/"
		"$AWS" s3 rm "$url/beta/" --recursive --only-show-errors >/dev/null 2>&1 || true
		retry3 "$AWS" s3 cp "$work/beta/" "$url/beta/" --recursive --exclude SHA256SUMS --exclude MANIFEST.txt --only-show-errors ||
			upload_fail "the beta's bundle to $url/beta/"
		retry3 "$AWS" s3 cp "$work/beta/SHA256SUMS" "$url/beta/SHA256SUMS" --only-show-errors ||
			upload_fail "$url/beta/SHA256SUMS"
		retry3 "$AWS" s3 cp "$work/beta/MANIFEST.txt" "$url/beta/MANIFEST.txt" --only-show-errors ||
			upload_fail "$url/beta/MANIFEST.txt"
	fi
	mark upload
	progress_clear # the result is up: nothing is left to carry on
fi
step notes
# --- notes -------------------------------------------------------------------------------
# A public note for each stretch on the noteless ratings list, written by Claude through Message
# Batches (manage.py note_batch run; the owner, 2026-12-21: "Do everything you can to have it
# built on the box"), signed in as the box itself: its own federation rule, matching the
# instance role's ARN, never the beta's token. After the upload, so the map and the beta's bundle
# never wait on it; it needs no database, only the list. One process for the whole step, so each
# identity token is exchanged once (box-anthropic-token.sh). Its state is a file in the run's
# folder, which a reclaim keeps (the box is stopped, not ended). Every failure is a warning.
notes_dir="$work/notes"
notes_wait=${CLOUD_NOTES_WAIT_S:-10800}
token_dir=${CLOUD_TOKEN_DIR:-/dev/shm/routemaker-anthropic-$(id -u)}
token_script=${CLOUD_TOKEN_SCRIPT:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box-anthropic-token.sh}
notes_bucket=${url#s3://}
notes_s3=${CLOUD_NOTES_S3:-s3://${notes_bucket%%/*}/rebuild-checkpoints/cache/notes}
notes_refresher=""
notes_warn() { note "WARNING: no notes from this run: $*"; }
notes_id() { sed -n "s/^$1=//p" "$state/notes.env" 2>/dev/null | tail -n1; }
# The refresher stopped and the token deleted: on any return from notes_make (its RETURN trap)
# and from on_exit, whatever ended the script inside it.
notes_token_drop() {
	if [ -n "$notes_refresher" ]; then
		kill "$notes_refresher" 2>/dev/null || true
		wait "$notes_refresher" 2>/dev/null || true
		notes_refresher=""
	fi
	rm -f "$token_dir/token" "$token_dir/token.part"
}
# A fresh state starts from this month's larger spend: the bucket's spend.json (gone after 14
# days with the rest of rebuild-checkpoints/) or home's (--notes-spent-usd, from launch.sh).
notes_seed_spend() {
	local home_spent
	rm -f "$notes_dir/spend.s3.json" "$notes_dir/spend.home.json"
	"$AWS" s3 cp "$notes_s3/spend.json" "$notes_dir/spend.s3.json" --only-show-errors >/dev/null 2>&1 ||
		note "notes: no spend kept in $notes_s3"
	home_spent=$(notes_id NOTES_SPENT)
	[ -z "$home_spent" ] ||
		printf '{"month": "%s", "spent_usd": %s}\n' "${home_spent% *}" "${home_spent#* }" >"$notes_dir/spend.home.json"
	python3 -I -c 'import json, sys, time
month = time.strftime("%Y-%m", time.gmtime())
spent = 0.0
for path in sys.argv[2:]:
    try:
        s = json.load(open(path))
        if s.get("month") == month:
            spent = max(spent, float(s.get("spent_usd") or 0.0))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
json.dump({"month": month, "spent_usd": spent}, open(sys.argv[1], "w"))
print(f"notes: {month} starts at ${spent:.2f} spent (the larger of the bucket'"'"'s and home'"'"'s)")' \
		"$notes_dir/state.json" "$notes_dir/spend.s3.json" "$notes_dir/spend.home.json" ||
		rm -f "$notes_dir/state.json"
	rm -f "$notes_dir/spend.s3.json" "$notes_dir/spend.home.json"
}
# The month and its spend from the state, to the bucket; a failure is a warning.
notes_keep_spend() {
	[ -s "$notes_dir/state.json" ] || return 0
	if python3 -I -c 'import json, sys
s = json.load(open(sys.argv[1]))
json.dump({"month": s.get("month"), "spent_usd": s.get("spent_usd", 0.0)}, open(sys.argv[2], "w"))' \
		"$notes_dir/state.json" "$notes_dir/spend.json" &&
		"$AWS" s3 cp "$notes_dir/spend.json" "$notes_s3/spend.json" --only-show-errors >/dev/null 2>&1; then
		note "notes: the month's spend kept in $notes_s3/spend.json"
	else
		note "WARNING: notes: could not keep the month's spend in $notes_s3 (the next run's cap starts from what it finds)"
	fi
}
notes_make() {
	local rule org workspace account rc=0 envs=()
	trap 'notes_token_drop; trap - RETURN' RETURN
	if [ ! -s "$noteless/noteless-ratings.jsonl.gz" ]; then
		notes_warn "the after step left no noteless ratings list"
		return 0
	fi
	rule=$(notes_id ANTHROPIC_FEDERATION_RULE_ID) org=$(notes_id ANTHROPIC_ORGANIZATION_ID)
	workspace=$(notes_id ANTHROPIC_WORKSPACE_ID) account=$(notes_id ANTHROPIC_SERVICE_ACCOUNT_ID)
	if [ -z "$rule" ] || [ -z "$org" ]; then
		notes_warn "no federation rule or organization id in $state/notes.env"
		return 0
	fi
	mkdir -p "$notes_dir"
	cp -f "$noteless/noteless-ratings.jsonl.gz" "$notes_dir/noteless-ratings.jsonl.gz"
	[ -s "$notes_dir/state.json" ] || notes_seed_spend
	if ! "$token_script" once "$token_dir"; then
		notes_warn "the box could not mint its Claude sign-in (box-anthropic-token.sh, above; docs/OPERATIONS.md, \"Notes for the noteless ratings on the box\")"
		return 0
	fi
	# Rewritten every 10 minutes while this script runs; never holds this script's lock.
	"$token_script" loop "$token_dir" --while-pid "$$" 9>&- </dev/null >>"$notes_dir/token.log" 2>&1 &
	notes_refresher=$!
	# HOME: this user has no home in the image, and the SDK looks there for a profile.
	envs=(-e "ANTHROPIC_FEDERATION_RULE_ID=$rule" -e "ANTHROPIC_ORGANIZATION_ID=$org"
		-e ANTHROPIC_IDENTITY_TOKEN_FILE=/run/anthropic/token -e HOME=/tmp)
	[ -z "$workspace" ] || envs+=(-e "ANTHROPIC_WORKSPACE_ID=$workspace")
	[ -z "$account" ] || envs+=(-e "ANTHROPIC_SERVICE_ACCOUNT_ID=$account")
	note "writing the noteless ratings' notes with Claude (Message Batches; $((notes_wait / 60)) minutes at most)"
	compose run --rm --no-deps -T --user "$(id -u):$(id -g)" "${envs[@]}" \
		-v "$token_dir:/run/anthropic:ro" -v "$notes_dir:/notes" worker \
		./manage.py note_batch run --dir /notes --state-file /notes/state.json --own-signin \
		--wait-s "$notes_wait" </dev/null || rc=$?
	notes_token_drop
	notes_keep_spend
	if [ "$rc" != 0 ]; then
		notes_warn "note_batch run failed (its message is above); what it wrote is kept in $notes_dir"
	fi
}
# To RUN_URL/notes/: the override file, the flagged notes, the cost line and the work folder
# (its state and requests; not the list, which is in out/), SHA256SUMS after them, and
# notes.done last whatever the step made, so launch.sh knows the step has ended.
notes_send() {
	local sent="$work/notes-sent" export_file pair
	rm -rf "$sent" && mkdir -p "$sent"
	if [ -d "$notes_dir" ]; then
		export_file=$(find "$notes_dir/export" -maxdepth 1 -name '*-noteless-notes.json' 2>/dev/null | sort | tail -n1) || true
		for pair in "$export_file:noteless-notes.json" "$notes_dir/flagged.jsonl:notes-flagged.jsonl" \
			"$notes_dir/cost.txt:notes-cost.txt"; do
			[ -n "${pair%%:*}" ] && [ -s "${pair%%:*}" ] || continue
			ln -f "${pair%%:*}" "$sent/${pair#*:}" || note "WARNING: could not put ${pair#*:} in $sent"
		done
		tar -C "$notes_dir" --exclude ./noteless-ratings.jsonl.gz -cf "$sent/notes-work.tar" . ||
			{ rm -f "$sent/notes-work.tar"; note "WARNING: could not tar $notes_dir"; }
	fi
	"$AWS" s3 rm "$url/notes/" --recursive --only-show-errors >/dev/null 2>&1 || true
	if [ -n "$(ls -A "$sent")" ]; then
		if (cd "$sent" && find . -maxdepth 1 -type f -printf '%P\n' | sort | xargs sha256sum -- >"$work/SHA256SUMS.notes") &&
			mv "$work/SHA256SUMS.notes" "$sent/SHA256SUMS" &&
			"$AWS" s3 cp "$sent/" "$url/notes/" --recursive --exclude SHA256SUMS --only-show-errors &&
			"$AWS" s3 cp "$sent/SHA256SUMS" "$url/notes/SHA256SUMS" --only-show-errors; then
			note "notes: sent to $url/notes/"
		else
			note "WARNING: notes: could not send them to $url/notes/; they are in $sent on the box"
		fi
	fi
	{ date -u +%Y%m%dT%H%M%SZ; cat "$notes_dir/cost.txt" 2>/dev/null || echo "no notes from this run"; } >"$work/notes.done"
	"$AWS" s3 cp "$work/notes.done" "$url/notes/notes.done" --only-show-errors ||
		note "WARNING: notes: could not send notes.done; launch.sh waits for the box to power off instead"
}
if [ -e "$state/notes-wanted" ]; then
	if ! done_already notes; then
		notes_make || notes_warn "the step stopped"
		mark notes
	fi
	if ! done_already notes-sent; then
		notes_send || note "WARNING: notes: sending them stopped"
		mark notes-sent
	fi
fi

step keep
# --- keep --------------------------------------------------------------------------------
# After the notes, so they are kept too. Inside S3: nothing comes through the box. Whatever
# happens the map is at RUN_URL for 14 days, so a failure is a warning and the copy is made from
# home. kept.done says the step has ended, so launch.sh may stop the box.
if [ -e "$state/keep-wanted" ] && ! done_already keep; then
	kept="kept"
	if ! CLOUD_AWS=$AWS timeout "${CLOUD_KEEP_LIMIT_S:-7200}" python3 -I "$keep_map" "$url" </dev/null 2>&1; then
		! going_down || exit 1 # as before "mark after"
		kept="not kept"
		note "WARNING: the map was not kept past the bucket's 14 days (above). At home, before then: python3 scripts/cloud/keep_map.py $url"
	fi
	echo "$kept $(date -u +%Y%m%dT%H%M%SZ)" >"$work/kept.done"
	"$AWS" s3 cp "$work/kept.done" "$url/kept.done" --only-show-errors ||
		note "WARNING: could not send kept.done; launch.sh waits for the box to power off instead"
	mark keep
fi

step prune
# --- prune -------------------------------------------------------------------------------
# Only after a run that finished: the dumps of the other runs, this run's kept. Their names:
# db.tar (send-inputs.sh's own) and routemaker-<utc>.dump (what runs before v0.7.0 sent: the
# whole nightly backup). On the box, such a run's other bulk goes too (below). Only a run OLDER than this
# one (read_at, from its MANIFEST.txt on the box or in S3) that has finished loses its dump: a
# newer run's dump is the newest, and a run not yet built still needs its inputs. A run whose
# read_at cannot be read is kept.
if ! done_already prune; then
	for other in "${work%/*}"/*/; do
		other=${other%/}
		[ "$other" != "$work" ] && [ -d "$other/in" ] || continue
		prunable "${other##*/}" || continue
		for f in "$other/in/db.tar" "$other/in/db" "$other/in"/routemaker-*.dump; do
			[ -e "$f" ] || continue
			note "deleting an older run's dump: $f"
			rm -rf "$f" || prune_warn "could not delete $f"
		done
		# On the box, the rest of a finished older run's bulk goes too (prune_box_bulk); most of
		# it went already, before this run's build (step prune-early).
		prune_box_bulk "$other"
	done
	runs=$("$AWS" s3 ls "$parent/" 2>/dev/null | sed -n 's|^ *PRE \([a-z0-9][a-z0-9-]*\)/$|\1|p') ||
		prune_warn "could not list $parent/ to find older runs' dumps"
	for other in $runs; do
		[ "$other" != "$run" ] || continue
		prunable "$other" || continue
		for f in $("$AWS" s3 ls "$parent/$other/in/" 2>/dev/null | awk '{print $NF}' |
			grep -E '^(db\.tar|routemaker-[0-9]{8}T[0-9]{6}Z\.dump)$'); do
			note "deleting an older run's dump: $parent/$other/in/$f"
			"$AWS" s3 rm "$parent/$other/in/$f" --only-show-errors || prune_warn "could not delete $parent/$other/in/$f"
		done
	done
	mark prune
fi

# What the build went on without: the Census counts (pipeline.census_setting's one line on why)
# and its checkpoints (run.py's bookkeeping, in the newest saved rebuild log).
census_failed=$($SUDO cat "$data_root/rebuild/reports/census-failed.txt" 2>/dev/null | head -n1) || true
[ -z "$census_failed" ] || note "FAIL: no Census setting file from this run (--census): $census_failed; the map was built without it"
newest_log=$(ls -t "$work"/rebuild-*.log.gz 2>/dev/null | head -n1) || true
ckpt_off=""
[ -z "$newest_log" ] || ckpt_off=$(zcat "$newest_log" 2>/dev/null | grep -o 'checkpoint bookkeeping failed while [^;]*' | tail -n1) || true
[ -z "$ckpt_off" ] || note "WARNING: checkpoints off (${ckpt_off#checkpoint bookkeeping }): a retry of this build would have started over"
note "done: build $(sed -n 's/^build=//p' "$work/out/MANIFEST.txt") is at $url/out/"
[ ! -s "$work/out/change-report.html" ] || note "what it changed, to read on a phone: $url/out/change-report.html"
note "next, at home: scripts/cloud/import-result.sh $url"
[ ! -e "$state/notes-wanted" ] || note "the notes (--notes): $url/notes/ (import-result.sh fetches them)"
if done_already beta; then
	note "and on the beta server: scripts/cloud/import-result.sh --beta $url"
elif [ "$beta_bundle" = 1 ]; then
	note "WARNING: there is no bundle for the beta from this run (see above)"
fi
step finished
finish 0
